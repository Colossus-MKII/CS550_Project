"""Read saved masks, native association logs and GT. Write descriptive, per-branch checks."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))
from tracking_lab.common import load_predictions
from tracking_lab.dataset import load_ground_truth, read_manifest
from tracking_lab.natural_events import failure_label, fixed_id_curve
from tracking_lab.recovery_cohort_report import branch_diagnostics

def read(file):
    return json.loads(file.read_text(encoding="utf-8"))

def write(name, rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with (root/"comparison"/(name+".csv")).open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, fieldnames=columns, restval=0)
        out.writeheader()
        out.writerows(rows)

def diagnose(stage, idx, entry, old_base, branch_rows, prefix_rows, prompt_rows):
    event = entry["event"]
    video = event["video_id"]
    start = event["frame"]
    source = Path(entry["baseline"])
    context = dict(stage=stage, cohort=entry["cohort"], video=video, gt_id=event["gt_id"], t0=start)
    data = Path(entry["data_root"])
    _, records, _ = read_manifest(data, [video])
    truth = load_ground_truth(data, records[0])
    for model in ("A0", "B0"):
        old = load_predictions(old_base/str(video)/model)
        curve, pid, anchor = fixed_id_curve(truth[:start+1], old, event["gt_id"], event["category"])
        old_prefix = failure_label(curve, start)
        stored = (event.get("old_labels") or {}).get(model)
        new_iou = event["recent_three_iou"][model][-1]
        prefix_rows.append(dict(**context, model=model, old_stored_label=stored,
            old_reconstructed_label=old_prefix, old_t0_mask_iou=curve[-1], new_t0_mask_iou=new_iou,
            new_t0_label=event["new_labels"][model], new_prefix_through_t0_minus1=event["labels_through_pre_correction"][model],
            old_anchor_id=pid, new_anchor_id=event["anchors"][model]["prediction_id"]))
    if not event["eligible_common_state"]:
        return
    run = root/"hr"/f"{stage}-{idx:02}"
    info = read(run/"summary.json")
    detections = load_predictions(source/str(video)/"YOLO")
    for branch in info["branches"]:
        group = branch["group"]
        condition = branch["condition"]
        target_id = branch["prediction_id"]
        folder = run/branch["folder"]
        trace = read(folder/"state-trace.json")
        prediction = load_predictions(folder)
        diagnostic = branch_diagnostics(truth, prediction, trace, detections, event, branch)
        counts = Counter(diagnostic["counts"])
        assert sum(counts.values()) == 30
        for step in diagnostic["frames"]:
            t = start + step["offset"]
            if not step["visible"] or (step["mask_iou"] or 0) >= 0.5:
                continue
            counts["visible_error_steps"] += 1
            if step["other_qualifying_id"] is not None:
                counts["other_id_mask_correct"] += 1
            if group.startswith("A"):
                if step["best_detector_mask_iou"] < 0.5:
                    counts["no_qualifying_detector_mask"] += 1
                else:
                    best = step["best_detector_index"]
                    costs = [(candidate["assignment_costs"][j], candidate["threshold"])
                             for candidate in step["target_assignments"]
                             for j,det in enumerate(candidate["detections"]) if det["detector_index"]==best]
                    if costs and all(cost>threshold for cost,threshold in costs):
                        counts["best_correct_mask_over_every_seen_cost_gate"] += 1
                    if costs and any(cost<=threshold for cost,threshold in costs):
                        counts["best_correct_mask_within_a_seen_cost_gate"] += 1
                    if not costs:
                        counts["best_correct_mask_not_considered_for_target"] += 1
        for row in trace[start+1:start+31]:
            for ex in row.get("exits", []):
                if ex["id"]==target_id:
                    counts["target_exit_"+ex["reason"]] += 1
            for action in row.get("actions", []):
                if action.get("id")==target_id and action["action"]=="retire":
                    counts["target_exit_timeout"] += 1
            for category in row.get("assignments", []):
                for test in category["stages"]:
                    if test["stage"] != "low_confidence":
                        continue
                    for i,j in test["matches"]:
                        if test["tracks"][i]["external_id"]==target_id:
                            counts["target_matched_native_low_confidence"] += 1
        branch_rows.append(dict(**context, box=condition, group=group, anchor_id=target_id, **counts))
    for box, ok in event["condition_eligibility"].items():
        if not ok:
            continue
        chk=read(run/"visuals"/f'{event["name"]}-{box}-checkpoints.json')
        first=chk["first_different_target_prompt_offset"]
        curves = {h:read(run/event["name"]/box/("B-"+h)/"recovery.json")["curve"] for h in "HR"}
        delta=[int(r["correct"])-int(h["correct"]) for h,r in zip(curves["H"],curves["R"])]
        assert len(delta)==30 and sum(delta)==(chk["checkpoints"]["B-R"]["30"]["correct_visible_steps"]-chk["checkpoints"]["B-H"]["30"]["correct_visible_steps"])
        cut=30 if first is None else first-1
        prompt_rows.append(dict(**context, box=box, scheduled=event["next_scheduled_refresh_offset"],
            first_actual_H=chk["first_actual_target_prompt_offset"]["B-H"],
            first_actual_R=chk["first_actual_target_prompt_offset"]["B-R"],
            first_different_target_prompt_offset=first, steps_before_first_difference=cut,
            R_minus_H_correct_before_first_difference=sum(delta[:cut]),
            R_minus_H_correct_from_first_difference=sum(delta[cut:])))

def main():
    stage=sys.argv[1]
    info=read(root/"eligibility"/stage/"review.json")
    old_by_id={v:Path(r["old"]) for r in read(root/"baseline-plan.json") for v in r["ids"]}
    b,p,s=[],[],[]
    for idx,entry in enumerate(info["events"],1):
        diagnose(stage, idx, entry, old_by_id[entry["event"]["video_id"]], b,p,s)
    for name,rows in (("branch-diagnostics",b),("prefix-comparison",p),("sam-prompt-pairs",s)):
        write(stage+"-"+name,rows)
    print(stage,len(b),len(p),len(s))
if __name__=="__main__":
    main()

