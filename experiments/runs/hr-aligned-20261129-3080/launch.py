"""Execution record for the reviewed 30-step rerun. Invoke from experiments."""
import json, os, sys, subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path.cwd()
OUT=Path(__file__).resolve().parent
RUN=ROOT/"runs"
def read(path):
    return json.loads(path.read_text(encoding="utf-8"))
def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
def launch(module, args, label):
    print(datetime.now(timezone.utc).isoformat(),label,flush=True)
    with (OUT/(label+".log")).open("x",encoding="utf-8") as stream:
        subprocess.run([sys.executable,"-u","-m","tracking_lab."+module,*map(str,args)],stdout=stream,stderr=subprocess.STDOUT,check=True)
def baseline_plan():
    rows=[]
    def add(stage, label, old, selection):
        info=read(old/"summary.json")
        assert read(selection)["video_ids"]==info["selection"]["video_ids"]
        assert info["environment"]["device"]=="NVIDIA GeForce RTX 3080"
        rows.append(dict(stage=stage,label=label,old=str(old),selection=str(selection),
                         data=info["samples_root"],new=str(OUT/"baseline"/label),ids=info["selection"]["video_ids"]))
    add("development","dev5",RUN/"stage1-20261017-sync-verified",ROOT/"tracking_lab/defaults/stage1_selection.json")
    for batch,q,archive in [
        ("candidate","independent-candidates-20261020-v2","independent-baselines-20261020-3080"),
        ("reserve","natural-reserves-20261021-v1","natural-reserve-baselines-20261021-3080")]:
        for vid in read(ROOT/"manifests"/(q+".json"))["video_ids"]:
            old=RUN/archive
            add("development",f"{batch}-{vid}",old/str(vid),old/"selections"/f"{vid}.json")
    for stage,old in [("validation","validation-baselines-20261121-3080"),("evaluation","evaluation-baselines-20261122-3080-completed")]:
        add(stage,stage,RUN/old,ROOT/"manifests"/f"{stage}-baselines-lifecycle30.json")
    ids=[vid for row in rows for vid in row["ids"]]
    assert len(ids)==len(set(ids))==123
    return rows
def main():
    rows=baseline_plan()
    save(OUT/"baseline-plan.json",rows)
    for row in rows:
        lab=row["label"]
        args=["--config",ROOT/"tracking_lab/defaults/hr_lifecycle_30.json","--selection",row["selection"],"--data-root",row["data"],"--yolo-cache-run",row["old"],"--output",row["new"]]
        launch("run",args,lab+"-baseline")
        launch("report",["--output",row["new"],"--data-root",row["data"]],lab+"-render")
        launch("verify",["--output",row["new"],"--data-root",row["data"],"--write-record"],lab+"-verify")
    for stage in ("development","validation","evaluation"):
        review=OUT/"eligibility"/stage
        launch("aligned_events",[stage,"--baselines",*[r["new"] for r in rows if r["stage"]==stage],"--output",review],stage+"-review")
        record=read(review/"review.json")
        repeat=None
        for idx,row in enumerate(record["events"],1):
            if not row["event"]["eligible_common_state"]:
                continue
            tag=f"{stage}-{idx:02}"
            dest=OUT/"hr"/tag
            args=["--baseline",row["baseline"],"--config",row["config_path"],"--data-root",row["data_root"]]
            launch("recovery",args+["--output",dest],tag+"-hr")
            launch("recovery_report",["--output",dest,"--data-root",row["data_root"]],tag+"-render")
            if row["config_path"]==record["repeat_config"]:
                repeat=(tag,args,dest,row["data_root"])
        if repeat:
            tag,args,first,data=repeat
            dest=OUT/"repeat"/tag
            launch("recovery",args+["--output",dest],tag+"-repeat")
            launch("recovery_report",["--output",dest,"--data-root",data],tag+"-repeat-render")
            launch("recovery_repeat",["--first",first,"--second",dest,"--write-record"],tag+"-compare")
    print("All scheduled work completed",flush=True)
if __name__=="__main__":
    main()
