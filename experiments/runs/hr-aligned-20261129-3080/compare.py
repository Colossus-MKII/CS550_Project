"""Compare verified, matching rerun outputs to the unmodified historical records."""
import csv, json, sys
from collections import defaultdict
from pathlib import Path
import numpy as np

ROOT=Path.cwd()
sys.path.insert(0,str(ROOT))
from tracking_lab.evaluate import metric_objects, compact
from tracking_lab.common import CLASSES
OUT=Path(__file__).resolve().parent
DEST=OUT/"comparison"
DEST.mkdir(exist_ok=True)

def read(p):
    return json.loads(p.read_text(encoding="utf-8"))
def write(name, rows):
    if rows:
        fields=list(dict.fromkeys(k for row in rows for k in row))
        with (DEST/(name+".csv")).open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def scores(old,new):
    row={}
    for key,value in old.items():
        scale=100 if key in {"HOTA","DetA","AssA","IDF1"} else 1
        row.update({f"old_{key}":value*scale,f"new_{key}":new[key]*scale,
                    f"delta_{key}":(new[key]-value)*scale})
    return row
def aggregate(videos,metrics):
    combined={method:{} for method in metrics}
    for cat in CLASSES:
        samples={k:v[cat] for k,v in videos.items()}
        if not any(s["gt_detections"] or s["predicted_detections"] for s in samples.values()): continue
        for name,metric in metrics.items():
            raw={k:{f:np.array(a) if isinstance(a,list) else a for f,a in s["raw"][name].items()} for k,s in samples.items()}
            combined[name][cat]=metric.combine_sequences(raw)
    macro=compact({n:m.combine_classes_class_averaged(combined[n]) for n,m in metrics.items()})
    by_class={c:compact({n:combined[n][c] for n in metrics}) for c in CLASSES if c in next(iter(combined.values()))}
    return macro,by_class

def baseline():
    plan=read(OUT/"baseline-plan.json")
    coverage=[]; splits=[]; per_video=[]; per_class=[]; pooled=defaultdict(dict)
    metrics=metric_objects()
    for row in plan:
        new=Path(row["new"]); old=Path(row["old"]); ids=row["ids"]
        status=read(new/"summary.json").get("status") if (new/"summary.json").exists() else "pending"
        scope=row["label"].split("-")[0]
        proof=read(new/"verification.json") if (new/"verification.json").exists() else {}
        coverage.append({"stage":row["stage"],"batch":row["label"],"videos":len(ids),"status":status,
                         "verified":proof.get("status"),"RGB_steps":proof.get("RGB_steps"),
                         "verified_input_files":proof.get("verified_input_files"),"old":str(old),"new":str(new)})
        if proof.get("status")!="passed":continue
        pair=[read(p/"metrics.json") for p in (old,new)]
        for method in ("A0","B0"):
            for version,data in zip(("old","new"),pair):
                values=data[method]["per_video"]
                assert set(values)==set(map(str,ids))
                group=pooled[(scope,method,version)]
                assert not (set(group)&set(values))
                group.update(values)
            for vid in ids:
                for cat in CLASSES:
                    a,b=[d[method]["per_video"][str(vid)][cat] for d in pair]
                    assert a["gt_detections"]==b["gt_detections"]
                    per_video.append({"scope":scope,"video_id":vid,"model":method,"category":cat,
                        "GT_detections":a["gt_detections"],**scores(a["scores"],b["scores"])})
    for scope,method,ver in list(pooled):
        if ver!="new":continue
        a,b=[pooled[(scope,method,k)] for k in ("old","new")]
        (o,oc),(n,nc)=aggregate(a,metrics),aggregate(b,metrics)
        assert set(oc)==set(nc)
        for c in oc:
            per_class.append({"scope":scope,"model":method,"category":c,**scores(oc[c],nc[c])})
        row=next((r for r in plan if r["label"]==scope),None)
        if row:
            for k,actual in (("old",o),("new",n)):
                expected=read(Path(row[k])/"metrics.json")[method]["macro"]
                assert all(np.isclose(expected[f],actual[f]) for f in expected)
        splits.append({"scope":scope,"videos":len(b),"model":method,**scores(o,n)})
    write("baseline-coverage",coverage);write("baseline-scores",splits);write("baseline-by-video-class",per_video);write("baseline-by-class",per_class)
    print("verified baseline videos =",sum(x["videos"] for x in coverage if x["verified"]=="passed"))
    return splits

def old_long_scores():
    from tracking_lab.recovery_long_report import checkpoint_score
    from tracking_lab.common import load_predictions
    from tracking_lab.dataset import read_manifest,load_ground_truth
    p=ROOT/"runs/recovery-long-20261020-3080"; r=read(p/"summary.json")
    base=Path(r["baseline_source"]); data=Path(read(base/"summary.json")["samples_root"])
    result={}
    for event in r["events"]:
        vid=event["video_id"]; _,records,_=read_manifest(data,[vid]); gt=load_ground_truth(data,records[0])
        for letter in "AB":
            native=load_predictions((base if letter=="A" else p/"baseline_replay")/str(vid)/(letter+"0"))
            for cond in r["configuration"]["conditions"]:
                for suffix in "NHR":
                    group=letter+"-"+("H" if suffix=="N" else suffix)
                    branch=next(b for b in r["branches"] if (b["event"],b["condition"],b["group"])==(event["name"],cond,group))
                    pred=native if suffix=="N" else load_predictions(p/branch["folder"])
                    for win in (8,20,30):
                        key=("rider_cat",vid,letter,cond,win)
                        result.setdefault(key,{})[suffix]=checkpoint_score(gt,pred,None,event,branch,win,r["configuration"])["summary"]
    return result

def hr():
    mapping={"independent":"independent-20261020","natural":"natural-20261021","reserve":"natural-reserves-20261021",
             "reference":"natural-reference-20261021","validation":"validation-20261121","evaluation":"evaluation-20261122"}
    old=old_long_scores()
    for cohort,slug in mapping.items():
        for row in read(ROOT/"runs"/f"recovery-{slug}-analysis"/"results.json")["pair_results"]:
            key=(cohort,row["video_id"],row["model"],row["condition"],row["window"])
            assert key not in old
            old[key]={"H":row["H"],"R":row["R"],"N":row["uncorrected"]}
    pairs=[]; events=[]; repeat=[]
    for stage in ("development","validation","evaluation"):
        path=OUT/"eligibility"/stage/"review.json"
        if not path.exists():continue
        review=read(path)
        for i,row in enumerate(review["events"],1):
            e=row["event"];cohort=row["cohort"];tag=f"{stage}-{i:02}";p=OUT/"hr"/tag
            context={"stage":stage,"cohort":cohort,"event":e["name"],"video":e["video_id"],"gt_id":e["gt_id"],"t0":e["frame"]}
            event={**context,"eligible":e["eligible_common_state"],"reasons":" | ".join(e["eligibility_reasons"]),
                   "visible_followup":e["visible_followup"],"scheduled_wait":e["next_scheduled_refresh_offset"]}
            for source in ("yolo","reference"):
                event[source+"_eligible"]=e["condition_eligibility"].get(source,False)
            for m in ("A0","B0"):
                event.update({m+"_"+k:v for k,v in e["pre_correction_history"][m].items()})
                event[m+"_old_label"]=(e.get("old_labels") or {}).get(m)
                event[m+"_new_t0_label"]=e["new_labels"][m]
                event[m+"_pre_fork_label"]=e["labels_through_pre_correction"][m]
            proof=p/"verification.json"
            event["verified_branches"]=read(proof)["branches"] if proof.exists() else 0
            if proof.exists():
                assert read(proof)["status"]=="passed"
            events.append(event)
            rp=OUT/"repeat"/tag/"repeat-verification.json"
            if rp.exists():repeat.append({**context,**read(rp)})
            if not proof.exists():continue
            for cond in e["condition_eligibility"]:
                if not e["condition_eligibility"][cond]:continue
                chk=read(p/"visuals"/(e["name"]+"-"+cond+"-checkpoints.json"))
                for model in "AB":
                    for window in (8,20,30):
                        k=(cohort,e["video_id"],model,cond,window)
                        old_scores=old[k];new_scores={s:chk["checkpoints"][model+"-"+s][str(window)] for s in "NHR"}
                        row2={**context,"model":model,"box":cond,"window":window,
                              "new_t0_label":e["new_labels"][model+"0"],"visible_steps":new_scores["N"]["visible_steps"],
                              "scheduled_wait":e["next_scheduled_refresh_offset"] if model=="B" else None}
                        for h in "HR":
                            row2[h+"_actual_wait_30"]=chk["first_actual_target_prompt_offset"]["B-"+h] if model=="B" else None
                        for version,values in (("old",old_scores),("new",new_scores)):
                            for suffix,s in values.items():
                                assert s["visible_steps"]==row2["visible_steps"]
                                for name in ("correct_visible_steps","correct_visible_fraction","mean_visible_mask_iou","recovered","recovery_onset_offset","recovery_confirmed_offset","longest_correct_streak","relapses","invisible_false_outputs"):
                                    row2[f"{version}_{suffix}_{name}"]=s[name]
                            for name in ("correct_visible_steps","correct_visible_fraction","mean_visible_mask_iou"):
                                for branch in "HR":
                                    row2[f"{version}_{branch}_minus_N_{name}"]=values[branch][name]-values["N"][name]
                                row2[f"{version}_R_minus_H_{name}"]=values["R"][name]-values["H"][name]
                        for name in ("correct_visible_steps","correct_visible_fraction","mean_visible_mask_iou"):
                            for branch in "HR":
                                column=f"{branch}_minus_N_{name}"
                                row2["delta_"+column]=row2["new_"+column]-row2["old_"+column]
                            row2["delta_R_minus_H_"+name]=row2["new_R_minus_H_"+name]-row2["old_R_minus_H_"+name]
                        pairs.append(row2)
    write("events",events);write("hr-pairs",pairs);write("repeats",repeat)
    print("reviewed, eligible, verified branches, repeat branches =",len(events),sum(e["eligible"] for e in events),
          sum(e["verified_branches"] for e in events),sum(r["branches"] for r in repeat))
if __name__=="__main__":
    baseline()
    if len(sys.argv)>1 and sys.argv[1]=="hr":hr()
