"""Verify all three finished supplements from their saved data and export current website values."""
import csv
import json
import statistics
from pathlib import Path

import numpy as np
from pycocotools import mask as mask_api

from tracking_lab.common import digest, write_json
from .ap import CATS, evaluate, load_zip
from .shared import ALIGNED, BASE, OUT, read

def csv_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def check_ap():
    folder=OUT/"ap"
    ap=read(folder/"results.json")
    assert ap["status"]=="passed" and digest(folder/"ground-truth.json.gz")==ap["gt_sha256"]
    gt=load_zip(folder/"ground-truth.json.gz")
    baseline=read(BASE/"summary.json")
    ids=baseline["selection"]["video_ids"]
    assert gt["categories"]==CATS and len(ids)==40
    seen={im["id"]:im for im in gt["images"]}
    assert len(seen)==len(gt["images"])==1425
    gt_classes={a["category_id"] for a in gt["annotations"]}
    assert gt_classes==set(range(1,6))
    gt_per_image={i:[] for i in seen}
    for a in gt["annotations"]:
        gt_per_image[a["image_id"]].append(a)
        obj=mask_api.decode(a["segmentation"])
        im=seen[a["image_id"]]
        assert obj.shape==(im["height"],im["width"]) and int(obj.sum())==a["area"]
        assert np.array_equal(mask_api.toBbox(a["segmentation"]),a["bbox"])
    assert sum(not v for v in gt_per_image.values())==ap["negative_images"]
    inputs=read(BASE/"input-manifest.json")["videos"]
    actual=sorted((i["video_id"],i["step"],a["category_id"],a["area"])
        for i in seen.values() for a in gt_per_image[i["id"]])
    cat={c["name"]:c["id"] for c in CATS}
    expected=sorted((r["id"],i,cat[ch["category"]],area) for r in inputs for ch in r["channels"] if ch["category"] in cat
        for i,area in enumerate(ch["areas"]) if area>0)
    assert actual==expected
    det=[]
    for vid in ids:
        file=folder/"predictions"/f"{vid}.json.gz"
        assert digest(file)==ap["prediction_sha256"][file.name]
        part=load_zip(file)
        assert part["video"]==vid
        for t in range(part["frames"]):
            im=seen[t+part["first_image"]]
            assert (im["video_id"],im["step"])==(vid,t)
        for a in part["detections"]:
            im=seen[a["image_id"]]
            assert im["video_id"]==vid and a["category_id"] in gt_classes
            assert a["segmentation"]["size"]==[im["height"],im["width"]]
        det.extend(part["detections"])
    assert len(det)==ap["detections"] and len(gt["annotations"])==ap["ground_truth_instances"]
    for kind in ("bbox","segm"):
        res=evaluate(gt,det,kind)
        assert np.array_equal(res.stats,ap["metrics"][kind]["raw_COCO_stats"])
        with np.load(folder/(kind+"-accumulated.npz"),allow_pickle=False) as arr:
            for k in ("precision","recall","scores"):
                assert np.array_equal(res.eval[k],arr[k])
    pr=csv_rows(folder/"pr-curves.csv")
    assert len(pr)==2*5*10*101
    return ap

def check_system():
    folder=OUT/"system-cost"
    sysdata=read(folder/"results.json")
    assert sysdata["status"]==read(folder/"equivalence.json")["status"]=="passed"
    rr=csv_rows(folder/"per-video.csv")
    assert len(rr)==320 and sum(int(r["steps"]) for r in rr)==11400
    assert sum(int(r["detector_calls"]) for r in rr)==6884
    assert sum(int(r["detector_calls"]) for r in rr if int(r["rep"])>0)==5163
    assert [(p["system"],p["rep"]) for p in sysdata["passes"]]==[
        ("A0",0),("B0",0),("A0",1),("B0",1),("B0",2),("A0",2),("A0",3),("B0",3)]
    for system in ("A0","B0"):
        digests={}
        fps=[]
        for rep in range(4):
            p=read(folder/f"{system}-pass-{rep}.json")
            b=p["summary"]
            rows=p["videos"]
            assert [r["video"] for r in rows]==read(BASE/"summary.json")["selection"]["video_ids"]
            assert sum(r["steps"] for r in rows)==1425
            assert b["detector_calls"]==sum(r["detector_calls"] for r in rows)==(1425 if system=="A0" else 296)
            assert b["seconds"]==sum(r["seconds"] for r in rows) and b["fps"]==1425/b["seconds"]
            assert 0<b["peak_allocated_mib"]<=b["peak_reserved_mib"]
            for r in rows:
                if rep:
                    assert r["output_sha256"]==digests[r["video"]]
                else:
                    digests[r["video"]]=r["output_sha256"]
            if rep:fps.append(b["fps"])
        assert sysdata["metrics"][system]["median_fps"]==statistics.median(fps)
    return sysdata

def check_corrections():
    folder=OUT/"correction-cost"
    costs=read(folder/"results.json")
    rr=csv_rows(folder/"raw.csv")
    assert costs["status"]=="passed" and len(rr)==192
    assert sum(int(r["rep"])>0 for r in rr)==144
    ref={(r["event"]["name"],r["event"]["video_id"],r["event"]["frame"]) for r in read(ALIGNED/"eligibility/evaluation/review.json")["events"]}
    assert {(r["event"],int(r["video"]),int(r["t0"])) for r in rr}==ref and len(ref)==6
    indexed={}
    for r in costs["condition_medians"]:
        key=(r["event"],r["box"],r["group"])
        assert key not in indexed
        group=sorted((p for p in rr if (p["event"],p["box"],p["group"])==key),key=lambda p:int(p["rep"]))
        assert [int(p["rep"]) for p in group]==[0,1,2,3]
        assert len({p["original_id"] for p in group})==1
        assert all(0<float(p["correction_ms"])<=float(p["t0_step_ms"]) and float(p["next_step_ms"])>0 for p in group)
        for metric in ("correction_ms","t0_step_ms","next_step_ms"):
            assert statistics.median(float(p[metric]) for p in group[1:])==r[metric]
        indexed[key]=r
    assert len(indexed)==48 and len(costs["paired"])==24
    for p in costs["paired"]:
        h,r=[indexed[(p["event"],p["box"],p["model"]+"-"+s)] for s in "HR"]
        for k in ("correction_ms","t0_step_ms","next_step_ms"):
            assert p["R_minus_H_"+k]==r[k]-h[k]
    return costs

def plot_pr():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(1,2,figsize=(10,4.3),sharex=True,sharey=True,constrained_layout=True)
    for a,kind in zip(ax,("bbox","segm")):
        with np.load(OUT/"ap"/(kind+"-accumulated.npz")) as saved:
            pr=saved["precision"][:,:,:,0,-1]
            for i in (0,5,9):
                a.plot(saved["recall_thresholds"],pr[i].mean(axis=1),label=f'IoU {saved["iou"][i]:.2f}',linewidth=2)
        a.set(title="Boxes" if kind=="bbox" else "Masks",xlabel="Recall",ylim=(0,1.025),xlim=(0,1))
        a.grid(alpha=.2)
        a.legend(loc="lower left")
    ax[0].set_ylabel("Interpolated precision (class mean)")
    fig.suptitle("YOLO11s-seg precision–recall on the 40 evaluation videos")
    fig.savefig(OUT/"ap/pr-curves.png",dpi=165)
    plt.close(fig)

def main():
    ap=check_ap()
    sysdata=check_system()
    cost=check_corrections()
    plot_pr()
    ag={}
    for group in ("A-H","A-R","B-H","B-R"):
        vals=[r for r in cost["condition_medians"] if r["group"]==group]
        assert len(vals)==12
        ag[group]={k:statistics.median(r[k] for r in vals) for k in ("correction_ms","t0_step_ms","next_step_ms")}
    payload=dict(protocol="aligned retention, 30 exported steps",device="NVIDIA GeForce RTX 3080",
        split="existing 40 evaluation videos, 1425 exported PNG frames; previously inspected",
        AP_unit="fraction (multiply by 100 for display)",ap={k:ap[k] for k in
            ("confidence","images","ground_truth_instances","negative_images","detections","metrics")},
        performance=sysdata["metrics"],formal_passes=[p for p in sysdata["passes"] if p["rep"]],
        correction_milliseconds=ag,correction_aggregation="12 condition medians per group (6 events x 2 box sources), 3 timed repetitions per condition",
        correction_boundary=cost["timer"],correction_conditions=cost["condition_medians"],paired_costs=cost["paired"])
    write_json(OUT/"website-data.json",payload)
    entries=["ap/results.json","ap/pr-curves.csv","ap/pr-curves.png","system-cost/equivalence.json",
        "system-cost/results.json","system-cost/per-video.csv","correction-cost/results.json",
        "correction-cost/raw.csv","correction-cost/condition-medians.csv","correction-cost/paired-costs.csv","website-data.json"]
    code=OUT/"code"
    code.mkdir(exist_ok=True)
    for original in Path(__file__).parent.glob("*.py"):
        snapshot=code/(original.name+".txt")
        if snapshot.exists():
            assert digest(snapshot)==digest(original)
        else:
            snapshot.write_bytes(original.read_bytes())
    verification=dict(status="passed",checks=["GT area, classes and visibility agree with frozen manifest",
        "COCO bbox/segm recomputed from archived detections and RLE GT, all stats and precision/recall/score arrays exact",
        "80 warmup native trajectories and observations replayed exactly, all 240 formal video-model trajectories match warmup",
        "40 videos, 1425 exported steps per pass; GPU memory, calls and three-pass median recalculated",
        "6 fixed events, 48 conditions, 48 warmups, 144 formal operations, original IDs and paired medians checked"],
        source_sha256={p.name:digest(p) for p in Path(__file__).parent.glob("*.py")},
        artifact_sha256={s:digest(OUT/s) for s in entries})
    write_json(OUT/"verification.json",verification)
    print("All three supplements verified",flush=True)

if __name__=="__main__":
    main()

