"""Time the native H/R operation and its next step from identical verified forks."""
import contextlib
import csv
import inspect
import os
import statistics
import sys
import time
from unittest.mock import patch

import numpy as np
import torch

from tracking_lab.common import load_predictions, write_json
from tracking_lab.recovery import assert_same_predictions
from tracking_lab.recovery_engines import ByteEngine, SamEngine, Correction
from tracking_lab import recovery_state
from tracking_lab.recovery_state import sam_history_summary, state_digest, synchronized_sam_offload
from .shared import ALIGNED, BASE, OUT, context, gpu_snapshot, make_sam, read, record_env
from .system_cost import processes

DEST=OUT/"correction-cost"

def sync(gpu):
    if gpu:
        torch.cuda.synchronize()

class OperationTimer:
    """Time just the native correction block, without reimplementing either intervention."""
    def __init__(self):
        self.active=False
        self.start=None
        self.elapsed=None
        self.bounds={}
        for method,start,end in [(ByteEngine.step,"box = correction.box","audit.update("),
                                  (SamEngine.step,"if correction.reset:","objects = [")]:
            lines,first=inspect.getsourcelines(method)
            def locate(text):
                matches=[first+i for i,line in enumerate(lines) if line.strip()==text]
                assert len(matches)==1, (method.__qualname__,text)
                return matches[0]
            self.bounds[method.__code__]=(locate(start),locate(end),method==SamEngine.step)

    def callback(self,code,lineno):
        left,right,gpu=self.bounds[code]
        if lineno not in (left,right):
            return sys.monitoring.DISABLE
        if self.active:
            if lineno==left:
                assert self.start is None
                sync(gpu)
                self.start=time.perf_counter_ns()
            elif self.start is not None and self.elapsed is None:
                sync(gpu)
                self.elapsed=(time.perf_counter_ns()-self.start)/1e6

    def __enter__(self):
        m=sys.monitoring
        self.tool=next(i for i in range(5,-1,-1) if m.get_tool(i) is None)
        m.use_tool_id(self.tool,"native correction boundaries")
        m.register_callback(self.tool,m.events.LINE,self.callback)
        for code in self.bounds:
            m.set_local_events(self.tool,code,m.events.LINE)
        return self

    def __exit__(self,*exc):
        m=sys.monitoring
        for code in self.bounds:
            m.set_local_events(self.tool,code,0)
        m.register_callback(self.tool,m.events.LINE,None)
        m.free_tool_id(self.tool)

def fingerprint(engine,pid):
    if isinstance(engine,ByteEngine):
        return state_digest(engine.snapshot(engine.find(pid)[1]))
    return sam_history_summary(engine.state,pid)["sha256"]

def trace_for_compare(trace, drop_hash):
    # Assignment probes and byte hashing are read-only diagnostics.
    if isinstance(trace,dict):
        return {k:trace_for_compare(v,drop_hash) for k,v in trace.items()
                if k!="assignments" and not (drop_hash and k=="sha256")}
    if isinstance(trace,list):
        return [trace_for_compare(x,drop_hash) for x in trace]
    return trace

def measure(timer,engine,observations,t,correction,formal):
    gpu=isinstance(engine,SamEngine)
    # Hashing memory tensors copies them to CPU. Exclude evidence hashing from latency,
    # then independently verify the designated history hash AFTER the timing interval.
    scope=patch.object(recovery_state,"state_digest",lambda value: None) if gpu and formal else contextlib.nullcontext()
    with scope:
        sync(gpu)
        timer.active=True
        timer.elapsed=timer.start=None
        start=time.perf_counter_ns()
        first,tr0=engine.step(t,observations[t],correction)
        sync(gpu)
        whole=(time.perf_counter_ns()-start)/1e6
        timer.active=False
    assert timer.elapsed is not None and 0 < timer.elapsed <= whole
    return first,tr0,whole,timer.elapsed

def main():
    assert read(OUT/"system-cost/results.json")["status"]=="passed"
    env,cfg,_,videos,_=context()
    review=read(ALIGNED/"eligibility/evaluation/review.json")
    assert len(review["events"])==6
    DEST.mkdir(exist_ok=False)
    record_env(DEST,env)
    write_json(DEST/"preflight.json",processes())
    predictor=make_sam()
    rows=[]
    with torch.inference_mode(),torch.autocast("cuda",dtype=torch.bfloat16),synchronized_sam_offload(predictor),OperationTimer() as timer,open(os.devnull,"w") as quiet:
        for idx,entry in enumerate(review["events"],1):
            event=entry["event"]
            t=event["frame"]
            assert event["eligible_common_state"] and all(event["condition_eligibility"].values())
            path=ALIGNED/"hr"/f"evaluation-{idx:02}"
            assert read(path/"verification.json")["status"]=="passed"
            records=read(path/"summary.json")["branches"]
            assert len(records)==8
            video=next(v for v in videos if v.video_id==event["video_id"])
            base=BASE/str(video.video_id)
            det=load_predictions(base/"YOLO")
            with contextlib.redirect_stdout(quiet),contextlib.redirect_stderr(quiet):
                engines={"A":ByteEngine(cfg,False),"B":SamEngine(predictor,video,cfg)}
                for model,engine in engines.items():
                    native=load_predictions(base/(model+"0"))
                    for step in range(t):
                        output,_=engine.step(step,det[step])
                        assert_same_predictions(native[step],output)
                refs={}
                for r in records:
                    folder=path/r["folder"]
                    arr=load_predictions(folder)
                    trace=read(folder/"state-trace.json")
                    refs[r["folder"]]=(arr[t:t+2],trace[t:t+2])
                next_hashes={}
                for rep in range(4):
                    order=records if rep!=2 else list(reversed(records))
                    for r in order:
                        group=r["group"]
                        gpu=group.startswith("B")
                        parent=engines[group[0]]
                        pid=r["prediction_id"]
                        assert parent.eligible(pid)
                        branch=parent.fork()
                        assert fingerprint(branch,pid)==r["prefix_target_sha256"]
                        c=r["correction"]
                        assert c==event["corrections"][r["condition"]]
                        corr=Correction(pid,event["category"],np.asarray(c["box"],np.float32),c["score"],
                                        c["detector_index"],group.endswith("R"))
                        expected,traces=refs[r["folder"]]
                        out0,tr0,whole,operation=measure(timer,branch,det,t,corr,rep>0)
                        # Save immediately to avoid inserting IO or verification into the +1 timing.
                        sync(gpu)
                        start=time.perf_counter_ns()
                        out1,tr1=branch.step(t+1,det[t+1])
                        sync(gpu)
                        next_ms=(time.perf_counter_ns()-start)/1e6
                        assert_same_predictions(expected[0],out0)
                        assert_same_predictions(expected[1],out1)
                        for actual,wanted in zip((tr0,tr1),traces):
                            assert trace_for_compare(actual,gpu and rep>0)==trace_for_compare(wanted,gpu and rep>0), (r["folder"],rep,actual["frame"])
                        if gpu:
                            next_hash=fingerprint(branch,pid)
                            if rep==0:
                                next_hashes[r["folder"]]=next_hash
                            else:
                                assert next_hash==next_hashes[r["folder"]]
                        assert fingerprint(parent,pid)==r["prefix_target_sha256"]
                        rows.append(dict(event=event["name"],video=video.video_id,t0=t,box=r["condition"],
                            group=group,rep=rep,original_id=pid,correction_ms=operation,t0_step_ms=whole,
                            next_step_ms=next_ms,other_prompts_at_t0=sum(p["id"]!=pid for p in tr0.get("prompt_inputs",[]))))
                        del branch
            write_json(DEST/f"event-{idx:02}.json",rows[-32:])
            print(f"Correction costs: {idx}/6 events, {len(rows)} operations checked",flush=True)
    assert len(rows)==192
    keys=sorted({(r["event"],r["box"],r["group"]) for r in rows})
    assert len(keys)==48
    med=[]
    for ev,box,group in keys:
        obs=sorted((r for r in rows if (r["event"],r["box"],r["group"])==(ev,box,group)),key=lambda r:r["rep"])
        assert [r["rep"] for r in obs]==[0,1,2,3]
        med.append(dict(event=ev,video=obs[0]["video"],box=box,group=group,
            **{k:statistics.median(r[k] for r in obs[1:]) for k in ("correction_ms","t0_step_ms","next_step_ms")}))
    paired=[]
    for h in med:
        if h["group"].endswith("H"):
            r=next(r for r in med if (r["event"],r["box"],r["group"])==(h["event"],h["box"],h["group"][0]+"-R"))
            paired.append(dict(event=h["event"],video=h["video"],box=h["box"],model=h["group"][0],
                **{f"R_minus_H_{k}":r[k]-h[k] for k in ("correction_ms","t0_step_ms","next_step_ms")}))
    for filename,table in (("raw.csv",rows),("condition-medians.csv",med),("paired-costs.csv",paired)):
        with (DEST/filename).open("w",encoding="utf-8",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
    write_json(DEST/"results.json",dict(status="passed",events=6,conditions=48,warmup_operations=48,
        timed_operations=144,condition_medians=med,paired=paired,device_snapshot=gpu_snapshot(),
        timer="ByteTrack CPU wall clock: correction box conversion through KF update/init and reattachment. SAM synchronized wall clock: correction/reset starts through all prompted state preflight on the correction frame; co-scheduled native prompts included.",
        next_step="whole native t0+1 with cached detections; untimed prefix, clone, GT, construction and verification; evidence digests excluded from measured SAM correction",
        verification="All cloned prefix hashes, corrections, original IDs, two-step outputs and non-hash traces match the verified branches. Warmup also compares full intervention hashes."))
if __name__=="__main__":
    main()

