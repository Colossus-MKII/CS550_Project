"""Online detector+tracker timing on lossless PNGs, gated by exact full-split replay."""
import contextlib
import csv
import gc
import hashlib
import os
import statistics
import subprocess
import time
import xml.etree.ElementTree as ET

import cv2
import torch

from tracking_lab.bytetrack import run_bytetrack
from tracking_lab.common import load_predictions, write_json
from tracking_lab.recovery import assert_same_predictions
from tracking_lab.sam_baseline import run_sam
from .shared import BASE, OUT, context, detect_frame, gpu_snapshot, make_sam, make_yolo, read, record_env

DEST = OUT/"system-cost"
MIB = 2**20

class Observations:
    def __init__(self, model, video, config, capture):
        self.model,self.video,self.config = model,video,config
        self.calls=[]
        self.capture={} if capture else None

    def __iter__(self):
        for t in range(len(self.video.rgb_paths)):
            yield self[t]

    def __getitem__(self,t):
        self.calls.append(t)
        result=detect_frame(self.model,self.video,t,self.config,self.config["detector_conf"])
        if self.capture is not None:
            self.capture[t]=result
        return result

def memory():
    return dict(allocated=torch.cuda.memory_allocated()/MIB,reserved=torch.cuda.memory_reserved()/MIB)

def place_sam(sam, device):
    # SAM's positional encodings and RoPE tensors are outside nn.Module buffers.
    sam.to(device)
    for module in sam.modules():
        if hasattr(module, "freqs_cis"):
            module.freqs_cis = module.freqs_cis.to(device)
        if isinstance(getattr(module, "cache", None), dict):
            for key,tensor in list(module.cache.items()):
                if torch.is_tensor(tensor):
                    module.cache[key] = tensor.to(device)

def processes():
    xml=subprocess.check_output(["nvidia-smi","-q","-x"])
    gpu=ET.fromstring(xml).find("gpu")
    rows=[{c.tag:c.text for c in p} for p in gpu.findall("processes/process_info")]
    competing=[r for r in rows if int(r["pid"])!=os.getpid() and
               (r.get("type")=="C" or "python" in r.get("process_name","").lower())]
    if competing:
        raise RuntimeError(f"External compute workload present: {competing}")
    return dict(device=gpu_snapshot(),processes=rows)

def signature(frames):
    h=hashlib.sha256()
    for t,objs in enumerate(frames):
        h.update(str((t,len(objs))).encode())
        for obj in sorted(objs,key=lambda o:o.identity):
            h.update(str((obj.identity,obj.category,float(obj.score))).encode())
            h.update(obj.box.tobytes())
            h.update(obj.mask.tobytes())
    return h.hexdigest()

def one_video(system, video, detector, sam, config, warmup):
    obs=Observations(detector,video,config,warmup)
    torch.cuda.synchronize()
    start=time.perf_counter()
    if system=="A0":
        result,trace=run_bytetrack(obs,(video.height,video.width),config)
        idle=[]
    else:
        result,trace,stats=run_sam(sam,video,obs,config,target_budget=64 if video.video_id==2981 else 32)
        # PNG ingestion is charged once even when neither model needed pixels on an idle step.
        used=set(stats["frame_accesses"]).union(obs.calls)
        idle=[t for t in range(len(video.rgb_paths)) if t not in used]
        for t in idle:
            img=cv2.imread(str(video.rgb_paths[t]))
            assert img is not None and img.shape[:2]==(video.height,video.width)
    torch.cuda.synchronize()
    elapsed=time.perf_counter()-start
    step=1 if system=="A0" else config["discovery_interval"]
    assert obs.calls==list(range(0,len(video.rgb_paths),step))
    assert len(result)==len(video.rgb_paths)==len(trace)
    if warmup:
        folder=BASE/str(video.video_id)
        ref_det=load_predictions(folder/"YOLO")
        for t,objects in obs.capture.items():
            assert_same_predictions(ref_det[t],objects)
        for expected,actual in zip(load_predictions(folder/system),result,strict=True):
            assert_same_predictions(expected,actual)
        name="state-trace.json" if system=="A0" else "event-log.json"
        assert read(folder/system/name)==trace, (system,video.video_id,name)
    return dict(video=video.video_id,system=system,seconds=elapsed,steps=len(result),detector_calls=len(obs.calls),
                output_instances=sum(map(len,result)),peak_outputs=max(map(len,result)),idle_decode_steps=len(idle),
                max_state_count=max(len(r["states"] if system=="A0" else r["active_ids"]) for r in trace),
                output_sha256=signature(result))

def main():
    assert read(OUT/"ap/results.json")["status"]=="passed"
    env,config,_,videos,_=context()
    DEST.mkdir(exist_ok=False)
    record_env(DEST,env)
    background=processes()
    write_json(DEST/"preflight.json",background)
    detector=make_yolo()
    sam=None
    rows=[]
    passes=[]
    reference={}
    with torch.inference_mode(),open(os.devnull,"w") as quiet:
        for rep,system in [(0,"A0"),(0,"B0"),(1,"A0"),(1,"B0"),(2,"B0"),(2,"A0"),(3,"A0"),(3,"B0")]:
            if system=="B0":
                if sam is None:
                    sam=make_sam()
                else:
                    place_sam(sam,"cuda:0")
            elif sam is not None:
                place_sam(sam,"cpu")
            gc.collect()
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
            bg=processes()
            resident=memory()
            torch.cuda.reset_peak_memory_stats()
            batch=[]
            with torch.autocast("cuda",dtype=torch.bfloat16,enabled=(system=="B0")):
                for vid in videos:
                    with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                        row=one_video(system,vid,detector,sam,config,rep==0)
                    if rep==0:
                        reference[(system,vid.video_id)]=row["output_sha256"]
                    else:
                        assert reference[(system,vid.video_id)]==row["output_sha256"], (system,rep,vid.video_id)
                    batch.append(dict(rep=rep,**row))
                    if len(batch)%10==0:
                        print(f"{system} pass {rep}: {len(batch)}/40",flush=True)
            torch.cuda.synchronize()
            seconds=sum(v["seconds"] for v in batch)
            calls=sum(v["detector_calls"] for v in batch)
            assert calls==(1425 if system=="A0" else 296)
            item=dict(system=system,rep=rep,detector_calls=calls,steps=1425,video_count=40,seconds=seconds,
                      fps=1425/seconds,peak_allocated_mib=torch.cuda.max_memory_allocated()/MIB,
                      peak_reserved_mib=torch.cuda.max_memory_reserved()/MIB,resident_mib=resident,
                      device_before=bg["device"],device_after=processes()["device"])
            rows.extend(batch)
            passes.append(item)
            write_json(DEST/f"{system}-pass-{rep}.json",dict(summary=item,videos=batch))
            if rep==0 and system=="B0":
                write_json(DEST/"equivalence.json",dict(status="passed",videos=40,model_trajectories=80,
                    A0_observation_steps=1425,B0_observation_steps=296,tests="all used detector outputs, IDs, scores, boxes, binary masks, native traces exactly equal aligned baseline"))
    with (DEST/"per-video.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    metrics={}
    for system in ("A0","B0"):
        formal=[p for p in passes if p["rep"] and p["system"]==system]
        assert len(formal)==3
        metrics[system]=dict(median_fps=statistics.median(p["fps"] for p in formal),
            min_fps=min(p["fps"] for p in formal),max_fps=max(p["fps"] for p in formal),
            max_peak_allocated_mib=max(p["peak_allocated_mib"] for p in formal),
            max_peak_reserved_mib=max(p["peak_reserved_mib"] for p in formal),
            calls_per_pass=formal[0]["detector_calls"])
    write_json(DEST/"results.json",dict(status="passed",metrics=metrics,passes=passes,unit="exported PNG steps / second",
        input="Original PNG decoding for YOLO and native SAM input adapter; idle steps decoded once",
        timer="sum of synchronized per-video elapsed time including native initialization, online detections, postprocessing, IDs and masks",
        excludes="model loading, GT, scoring, verification, rendering and serialization",
        memory="PyTorch allocated and reserved, inactive cache cleared before each pass; SAM off GPU during A0",
        scope="Local RTX 3080, Windows WDDM with desktop graphics clients; not a dedicated headless GPU"))
    print("System cost verified",metrics,flush=True)

if __name__=="__main__":
    main()

