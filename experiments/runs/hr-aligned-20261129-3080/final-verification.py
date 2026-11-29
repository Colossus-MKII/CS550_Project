"""Cross-check the complete frozen scope against the saved artifacts without inference."""
import csv
import json
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

root = Path(__file__).resolve().parent
dest = root/"comparison"

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def table(name):
    with (dest/(name+".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def main():
    plan=read(root/"baseline-plan.json")
    gt=read(root/"original-gt-verification.json")
    assert gt["status"]=="passed"
    total=Counter()
    videos=set()
    scores=table("baseline-scores")
    assert len(scores)==10
    peaks=[]
    by_stage={}
    device="NVIDIA GeForce RTX 3080"
    config=read(Path("tracking_lab/defaults/hr_lifecycle_30.json"))
    for row in plan:
        run=Path(row["new"])
        b,proof=read(run/"summary.json"), read(run/"verification.json")
        assert b["environment"]["device"]==device and b["configuration"]==config
        assert b["status"]=="completed" and proof["status"]=="passed"
        assert proof["videos"]==len(row["ids"]) and proof["visualized_frames"]==proof["RGB_steps"]
        assert b["selection"]["video_ids"]==row["ids"]
        assert not videos.intersection(row["ids"])
        videos.update(row["ids"])
        total["baseline_videos"]+=len(row["ids"])
        total["baseline_scored_trajectories"]+=2*len(row["ids"])
        total["baseline_verified_RGB_steps"]+=proof["RGB_steps"]
        total["verified_input_files_summed_per_job"]+=proof["verified_input_files"]
        total["baseline_inference_scoring_seconds"]+=b["wall_seconds_inference_scoring"]
        total["detector_cache_steps_recomputed"]+=sum(v["detector"]["actual_detector_calls"] for v in b["videos"].values())
        peaks.extend([b["yolo_peak_allocated_mib"],b["sam_peak_allocated_mib"]])
    assert set(map(int,gt["verified_per_video"]))==videos and len(videos)==123
    assert total["baseline_verified_RGB_steps"]==gt["totals"]["steps"]
    pairs=table("hr-pairs")
    events=table("events")
    repeats=table("repeats")
    assert len(repeats)==3
    seen_events=set()
    for stage in ("development","validation","evaluation"):
        review=read(root/"eligibility"/stage/"review.json")
        positions=[(r["event"]["video_id"],r["event"]["gt_id"],r["event"]["frame"]) for r in review["events"]]
        assert len(set(positions))==len(positions) and not seen_events.intersection(positions)
        seen_events.update(positions)
        summary=Counter()
        summary["original_coordinates"]=len(positions)
        summary["distinct_videos"]=len(set(v for v,g,t in positions))
        found_repeats=[]
        for idx,row in enumerate(review["events"],1):
            e=row["event"]
            tag=f"{stage}-{idx:02}"
            if not e["eligible_common_state"]:
                assert e["eligibility_reasons"] and not (root/"hr"/tag).exists()
                continue
            summary["eligible"]+=1
            conditions=[k for k,v in e["condition_eligibility"].items() if v]
            summary["box_conditions"]+=len(conditions)
            for kind in ("hr","repeat"):
                folder=root/kind/tag
                if kind=="repeat":
                    if row["config_path"]!=review["repeat_config"]:
                        assert not folder.exists()
                        continue
                    found_repeats.append(tag)
                    rp=read(folder/"repeat-verification.json")
                    assert rp["status"]=="passed" and rp["branches"]==8
                    summary["repeat_branches"]+=8
                    summary["repeated_branch_steps"]+=rp["saved_branch_frames"]
                    summary["repeated_instance_masks"]+=rp["masks_compared"]
                info, proof=read(folder/"summary.json"),read(folder/"verification.json")
                assert info["status"]=="completed" and proof["status"]=="passed"
                assert info["environment"]["device"]==device and info["baseline_configuration"]==config
                assert all(not steps for steps in info["synchronized_reference"]["historical_B0_different_frames"].values())
                assert all(proof[k] for k in ("one_correction_per_branch","independent_rescoring","fixed_ids","reset_audits"))
                assert proof["branches"]==len(conditions)*4
                assert proof["videos_rendered"]==len(conditions)==len(list((folder/"visuals").glob("*.mp4")))
                assert len(list((folder/"visuals").glob("*-checkpoints.json")))==len(conditions)
                for branch in info["branches"]:
                    assert (folder/branch["folder"]/"predictions.json").is_file()
                total[kind+"_job_seconds"]+=info["wall_seconds"]
                peaks.append(info["peak_process_allocated_mib"])
                if kind=="hr":
                    summary["main_branches"]+=proof["branches"]
                    summary["main_videos_rendered"]+=proof["videos_rendered"]
        assert len(found_repeats)==1
        st_pairs=[r for r in pairs if r["stage"]==stage]
        assert len(st_pairs)==summary["main_branches"]//2*3
        assert len(table(stage+"-branch-diagnostics"))==summary["main_branches"]
        assert len(table(stage+"-sam-prompt-pairs"))==summary["box_conditions"]
        assert len(table(stage+"-prefix-comparison"))==2*len(positions)
        assert len([e for e in events if e["stage"]==stage])==len(positions)
        by_stage[stage]=dict(summary)
    assert len(seen_events)==37
    total["peak_torch_allocated_mib_among_jobs"]=max(peaks)
    total["distinct_event_videos"]=len(set(v for v,g,t in seen_events))
    details=dict(status="passed", verified_at_utc=datetime.now(timezone.utc).isoformat(),device=device,
                 totals=dict(total), stages=by_stage)
    (dest/"final-verification.json").write_text(json.dumps(details,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(details,indent=2))
if __name__=="__main__":
    main()

