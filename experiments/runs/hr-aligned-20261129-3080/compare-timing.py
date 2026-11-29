"""Compare designated target history and post-correction SAM actions without running inference."""
import csv,json
from pathlib import Path
root=Path(__file__).resolve().parent
runs=Path("runs")
def read(p):return json.loads(p.read_text(encoding="utf-8"))
old_dirs={"rider_cat":"recovery-long-20261020-3080","independent":"recovery-independent-20261020-3080",
          "natural":"recovery-natural-20261021-3080","reserve":"recovery-natural-reserves-20261021-3080",
          "reference":"recovery-natural-reference-20261021-3080","validation":"recovery-validation-20261121-3080",
          "evaluation":"recovery-evaluation-20261122-3080"}
def old_index():
    index={}
    for cohort,name in old_dirs.items():
        p=runs/name
        dirs=[p] if cohort=="rider_cat" else [d for d in (p/"events").iterdir() if (d/"summary.json").is_file()]
        for path in dirs:
            for e in read(path/"events.json"):
                key=(cohort,e["video_id"],e["gt_id"],e["frame"])
                assert key not in index
                index[key]=(path,e)
    assert len(index)==37
    return index
def timings(path,rec,e,window):
    pid=rec["prediction_id"]; t=e["frame"]; trace=read(path/rec["folder"]/"state-trace.json")
    first_refresh=expiry=first_missing=None
    post=trace[t+1:t+window+1]
    inputs={} if all("prompt_inputs" in row for row in post) else None
    for step in post:
        off=step["frame"]-t
        if inputs is not None:
            boxes=[p["box_xyxy"] for p in step["prompt_inputs"] if p["id"]==pid]
            if boxes:inputs[off]=boxes
        for a in step["actions"]:
            if a.get("id")!=pid:continue
            if a["action"]=="refresh" and first_refresh is None:first_refresh=off
            if a["action"]=="retire" and expiry is None:expiry=off
        if pid not in step["active_ids"] and first_missing is None:first_missing=off
    assert first_missing==expiry
    return {"first_accepted_refresh_offset":first_refresh,"timeout_offset":expiry}, inputs
def main():
    old=old_index(); rows=[]
    for stage in ("development","validation","evaluation"):
        file=root/"eligibility"/stage/"review.json"
        if not file.exists():continue
        for idx,r in enumerate(read(file)["events"],1):
            e=r["event"]; t=e["frame"]; dest=root/"hr"/f"{stage}-{idx:02}"
            if not (dest/"verification.json").exists():continue
            src,oe=old[(r["cohort"],e["video_id"],e["gt_id"],t)]
            rr,nr=[read(p/"summary.json")["branches"] for p in (src,dest)]
            for cond,ok in e["condition_eligibility"].items():
                if not ok:continue
                q=read(dest/"visuals"/f'{e["name"]}-{cond}-checkpoints.json')
                assert oe["corrections"][cond]==e["corrections"][cond]
                schedules={"old":{},"new":{}}
                for kind in ("H","R"):
                    o,n=[next(b for b in records if b["event"]==ev["name"] and b["condition"]==cond and b["group"]=="B-"+kind) for records,ev in ((rr,oe),(nr,e))]
                    data={"stage":stage,"cohort":r["cohort"],"video":e["video_id"],"gt":e["gt_id"],"t0":t,"box":cond,"branch":"B-"+kind,
                          "next_scheduled_offset":e["next_scheduled_refresh_offset"],"old_anchor_id":o["prediction_id"],"new_anchor_id":n["prediction_id"]}
                    for label,p,b,ev in (("old",src,o,oe),("new",dest,n,e)):
                        times,inputs=timings(p,b,ev,30)
                        schedules[label][kind]=inputs
                        data.update({label+"_"+k:v for k,v in times.items()})
                    assert data["new_first_accepted_refresh_offset"]==q["first_actual_target_prompt_offset"]["B-"+kind]
                    rows.append(data)
                for label,sched in schedules.items():
                    available=all(s is not None for s in sched.values())
                    first=next((i for i in range(1,31) if sched["H"].get(i)!=sched["R"].get(i)),None) if available else None
                    if label=="new":
                        assert available and first==q["first_different_target_prompt_offset"]
                    for branch_row in rows[-2:]:
                        branch_row[label+"_prompt_box_schedule_available"]=available
                        branch_row[label+"_first_different_H_R_prompt_offset"]=first
    if rows:
        with (root/"comparison/sam-prompt-retirement.csv").open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    print("paired SAM branch records",len(rows),"target timeouts, old/new",*[sum(r[k+"_timeout_offset"] is not None for r in rows) for k in ("old","new")])
if __name__=="__main__":main()
