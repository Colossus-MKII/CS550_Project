"""First approval only: freeze held-out rules, then review SAVED A0/B0 results.

No inference, H/R runner, training or server is imported here. Read in order:
freeze_protocol -> inspect_target -> choose_review_events -> build_review.
The future GT is used only to check the approved 30-step visibility rule.
Future native predictions are never used to choose a correction opportunity.
The resulting event list is a REVIEW, not an executable H/R manifest.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path

from . import PACKAGE_ROOT
from .common import CLASSES, box_iou, digest, load_predictions, mask_iou, write_json
from .dataset import load_ground_truth, read_manifest
from .natural_events import failure_label, fixed_id_curve, has_correct_run
from .selection_preflight import inspect_event


RULES = {
    "window": 30,
    "report_windows": [8, 20, 30],
    "mask_iou_threshold": 0.5,
    "streak_required": 3,
    "earlier_correct_streak_both_models": 3,
    "current_YOLO_conf_min": 0.25,
    "current_YOLO_box_iou_min": 0.3,
    "future_GT": "designated target visible at every step t+1 through t+30",
    "future_native_predictions_for_selection": False,
    "failure": "either model has three visible failing steps through t, with earlier three correct steps",
    "failure_order": "per video: B0 persistent failure first; else A0; within that sort frame then gt_id",
    "max_failure_events_per_video": 1,
    "controls": "both models last three visible steps correct, plus earlier correct streak; exclude all selected failure videos",
    "control_order": "CLASSES order; each category earliest (video_id, frame, gt_id) in unused video",
    "max_controls_per_class": 1,
    "conditions": ["yolo", "reference"],
    "groups": ["A-H", "A-R", "B-H", "B-R"],
    "repeat": "first selected B0 persistent failure; else first failure; else first control; eight branches only after second approval",
    "short_window_events": False,
    "artificial_errors": False,
    "training": False,
    "automatic_reset_policy": False,
    "resource": "local RTX 3080; serial; shared GPU elapsed time is not formal FPS",
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def freeze_protocol(split_path, config_path, output, data_root):
    """Record the human-approved rules BEFORE exporting/inferencing held-out RGB."""
    output = Path(output)
    if output.exists():
        raise FileExistsError("Preserve the first frozen protocol")
    split_path, config_path = Path(split_path).resolve(), Path(config_path).resolve()
    split, config = read_json(split_path), read_json(config_path)
    ids = [r["video_id"] for r in split["splits"]["evaluation"]]
    if len(ids) != 40 or len(set(ids)) != 40:
        raise ValueError("Require the complete forty-video evaluation partition")
    for name in ("development", "validation"):
        other = split["splits"][name]
        if set(ids) & {r["video_id"] for r in other}:
            raise ValueError("Partition ID overlap")
        if {r["group_id"] for r in split["splits"]["evaluation"]} & {
            r["group_id"] for r in other
        }:
            raise ValueError("Frozen visual duplicate group crosses partitions")
    if config["sam_prompt_conf"] != 0.25 or config["seed"] != 550:
        raise ValueError("Reviewed baseline settings differ")
    validation_path = output.parent / "validation-baselines-20261121-v1.json"
    if digest(config_path) != read_json(validation_path)["configuration_sha256"]:
        raise ValueError("Keep the validated baseline configuration")
    protocol = {
        "schema": 1,
        "version": output.stem,
        "status": "first_stage_confirmed_rules_frozen_before_evaluation_inference",
        "confirmed_request": "可以，先按第一次确认内容做",
        "authorized_now": "40 complete A0/B0 baselines, deterministic event review and exclusion audit only",
        "H_R_execution_permitted": False,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_split": "evaluation",
        "video_ids": ids,
        "split_manifest": str(split_path),
        "split_sha256": digest(split_path),
        "configuration_path": str(config_path),
        "configuration_sha256": digest(config_path),
        "configuration": config,
        "data_root": str(Path(data_root).resolve()),
        "rules": RULES,
        "selection_code_sha256_at_freeze": digest(Path(__file__)),
        "weights": read_json(PACKAGE_ROOT / "defaults/checkpoints.json"),
    }
    write_json(output, protocol)
    snapshot = output.with_suffix(".source.txt")
    snapshot.write_bytes(Path(__file__).read_bytes())
    return protocol


def validate_protocol(path):
    protocol = read_json(path)
    if protocol["dataset_split"] != "evaluation" or protocol["rules"] != RULES:
        raise ValueError("Frozen approved evaluation scope changed")
    if protocol["H_R_execution_permitted"] is not False:
        raise ValueError("First-stage review cannot authorize interventions")
    if digest(protocol["split_manifest"]) != protocol["split_sha256"]:
        raise ValueError("Frozen split changed")
    ids = [
        r["video_id"]
        for r in read_json(protocol["split_manifest"])["splits"]["evaluation"]
    ]
    if protocol["video_ids"] != ids or len(ids) != 40:
        raise ValueError("Only the complete frozen evaluation partition is allowed")
    if digest(protocol["configuration_path"]) != protocol["configuration_sha256"]:
        raise ValueError("Frozen baseline configuration changed")
    if (
        digest(Path(path).with_suffix(".source.txt"))
        != protocol["selection_code_sha256_at_freeze"]
    ):
        raise ValueError("Frozen selector source snapshot changed")
    return protocol


def baseline_selection(protocol_path, output):
    """Create ONLY the approved forty-video native-baseline selection."""
    output = Path(output)
    if output.exists():
        raise FileExistsError("Preserve existing selections")
    protocol = validate_protocol(protocol_path)
    selection = {
        k: protocol[k]
        for k in (
            "dataset_split",
            "video_ids",
            "split_manifest",
            "split_sha256",
            "configuration_sha256",
            "data_root",
        )
    }
    selection.update(
        schema=1,
        purpose="complete_frozen_evaluation_A0_B0_baselines",
        protocol_path=str(Path(protocol_path).resolve()),
        protocol_sha256=digest(protocol_path),
        H_R_runs=0,
        training_runs=0,
        resource=RULES["resource"],
    )
    write_json(output, selection)
    return selection


def annotate_prompt(row, truth, detections, gt_frame):
    """Continuous diagnostics only: never filter/rank by these measurements."""
    correction = row["yolo_correction"]
    if correction is None:
        return
    observation = next(
        o for o in detections if o.identity == correction["detector_index"]
    )
    others = [
        o
        for o in gt_frame
        if o.category == truth.category and o.identity != truth.identity
    ]
    row["prompt_diagnostics"] = {
        "YOLO_box_target_iou": box_iou(observation.box, truth.box),
        "YOLO_mask_target_iou": mask_iou(observation.mask, truth.mask),
        "YOLO_mask_max_other_same_class_iou": max(
            (mask_iou(observation.mask, o.mask) for o in others), default=0.0
        ),
        "YOLO_box_overlapping_same_class_GT_count": sum(
            box_iou(observation.box, o.box) > 0 for o in others
        ),
        "reference_box_is_guaranteed_better": False,
    }


def inspect_target(gt, predictions, trace, log, config, video_id, gt_id, category):
    """Scan one target's native PREFIXES. Save overlapping and sequential exclusions.

    All persistent-failure trigger steps enter the audit, including late steps
    and already-deleted IDs. GT invisibility never becomes a failure trigger.
    inspect_event is deliberately given prefix-only arrays: its optional future
    diagnostics cannot expose any native post-event outcome to this selector.
    """
    curves = {
        m: fixed_id_curve(gt, predictions[m], gt_id, category)[0] for m in ("A0", "B0")
    }
    audits = {
        m: {
            "trigger_steps": 0,
            "sequential_rejections": Counter(),
            "overlapping_rejections": Counter(),
            "state_detail_rejections": Counter(),
            "eligible_steps": 0,
        }
        for m in curves
    }
    failures, controls = [], []
    for t in range(2, len(gt)):
        labels = {m: failure_label(curve, t) for m, curve in curves.items()}
        triggered = [m for m, label in labels.items() if label == "persistent_failure"]
        stable = all(label == "maintenance" for label in labels.values())
        if not triggered and not stable:
            continue
        truth = next((o for o in gt[t] if o.identity == gt_id), None)
        if truth is None:
            continue
        strong_prefix = all(
            has_correct_run(curve[: t - 2]) for curve in curves.values()
        )
        row = inspect_event(
            gt[: t + 1],
            {m: p[: t + 1] for m, p in predictions.items()},
            trace[: t + 1],
            log[: t + 1],
            config,
            {"video_id": video_id, "gt_id": gt_id, "category": category, "frame": t},
        )
        row.pop("B0_future_target_actions", None)
        row.update(
            labels=labels,
            recent_three_iou={m: c[t - 2 : t + 1] for m, c in curves.items()},
            strong_prefix_both_ge3=strong_prefix,
        )
        enough = t + 30 < len(gt)
        visible = enough and all(
            any(o.identity == gt_id for o in gt[s]) for s in range(t + 1, t + 31)
        )
        reasons = []
        if not strong_prefix:
            reasons.append("either_model_missing_earlier_three_correct_steps")
        if not row["eligible_common_state"]:
            reasons.append("either_model_state_or_prefix_anchor_unavailable")
        if row["yolo_correction"] is None:
            reasons.append("no_eligible_current_YOLO_box")
        if not enough:
            reasons.append("fewer_than_30_post_steps")
        elif not visible:
            reasons.append("GT_not_visible_through_all_30_post_steps")
        for model in triggered:
            audit = audits[model]
            audit["trigger_steps"] += 1
            audit["state_detail_rejections"].update(row.get("eligibility_reasons", []))
            if reasons:
                audit["sequential_rejections"][reasons[0]] += 1
                audit["overlapping_rejections"].update(reasons)
            else:
                audit["eligible_steps"] += 1
        if reasons:
            continue
        row["visible_followup"] = 30
        if triggered:
            failures.append(row)
        if stable:
            controls.append(row)
    return failures, controls, audits


def choose_review_events(failures, controls):
    """One failure per video; B-priority, earliest time/GT. No outcome quotas."""
    selected = []
    for vid in sorted({r["video_id"] for r in failures}):
        choices = [r for r in failures if r["video_id"] == vid]
        row = min(
            choices,
            key=lambda r: (
                r["labels"]["B0"] != "persistent_failure",
                r["frame"],
                r["gt_id"],
            ),
        )
        selected.append({**row, "kind": "failure"})
    used = {r["video_id"] for r in selected}
    for category in CLASSES:
        choices = sorted(
            (
                r
                for r in controls
                if r["category"] == category and r["video_id"] not in used
            ),
            key=lambda r: (r["video_id"], r["frame"], r["gt_id"]),
        )
        if choices:
            selected.append({**choices[0], "kind": "stable_control"})
            used.add(choices[0]["video_id"])
    for i, row in enumerate(selected, 1):
        row["event_id"] = f"EF{i:02d}" if row["kind"] == "failure" else f"EC{i:02d}"
        row["name"] = (
            f'{row["event_id"]}-evaluation-{row["video_id"]}-GT{row["gt_id"]}-t{row["frame"]}'
        )
    repeat = next(
        (
            r
            for r in selected
            if r["kind"] == "failure" and r["labels"]["B0"] == "persistent_failure"
        ),
        selected[0] if selected else None,
    )
    return selected, repeat["event_id"] if repeat else None


def build_review(protocol_path, baseline, output):
    """Saved-output analysis only. Never prepare H/R configs or branch folders."""
    baseline, output = Path(baseline).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError("Review output must be new")
    protocol = validate_protocol(protocol_path)
    summary = read_json(baseline / "summary.json")
    if (
        summary["status"] != "completed"
        or read_json(baseline / "verification.json")["status"] != "passed"
    ):
        raise ValueError("Require independently verified complete baselines")
    selection = summary["selection"]
    if (
        selection["dataset_split"] != "evaluation"
        or selection["video_ids"] != protocol["video_ids"]
        or selection["protocol_sha256"] != digest(protocol_path)
        or summary["configuration"] != protocol["configuration"]
    ):
        raise ValueError("Baselines must match the first-stage approved protocol")
    if (
        not summary.get("sam_cpu_offload_guard")
        or "3080" not in summary["environment"]["device"]
    ):
        raise ValueError("Require corrected local RTX3080 baselines")
    data_root = Path(protocol["data_root"])
    if digest(data_root / "manifest.json") != summary["sample_manifest_sha256"]:
        raise ValueError("Baseline input manifest changed")
    videos, records, _ = read_manifest(data_root, protocol["video_ids"])
    output.mkdir(parents=True)
    failures, controls, audits = [], [], []
    for video, record in zip(videos, records):
        gt = load_ground_truth(data_root, record)
        folder = baseline / str(video.video_id)
        predictions = {m: load_predictions(folder / m) for m in ("YOLO", "A0", "B0")}
        trace, log = read_json(folder / "A0/state-trace.json"), read_json(
            folder / "B0/event-log.json"
        )
        tracks = sorted({(o.identity, o.category) for frame in gt for o in frame})
        for gid, category in tracks:
            f, c, audit = inspect_target(
                gt,
                predictions,
                trace,
                log,
                summary["configuration"],
                video.video_id,
                gid,
                category,
            )
            for row in f + c:
                row.update(
                    baseline_folder=str(baseline),
                    baseline_summary_sha256=digest(baseline / "summary.json"),
                )
                truth = next(o for o in gt[row["frame"]] if o.identity == gid)
                annotate_prompt(
                    row, truth, predictions["YOLO"][row["frame"]], gt[row["frame"]]
                )
            failures.extend(f)
            controls.extend(c)
            audits.append(
                {
                    "video_id": video.video_id,
                    "gt_id": gid,
                    "category": category,
                    "models": audit,
                }
            )
        write_json(
            output / "scan-progress.json",
            {"completed_video_id": video.video_id, "targets": len(audits)},
        )
        print(
            "Evaluation prefix scan",
            video.video_id,
            "target count",
            len(tracks),
            flush=True,
        )
    selected, repeat = choose_review_events(failures, controls)
    coverage = {}
    reason_keys = sorted(
        {
            k
            for row in audits
            for a in row["models"].values()
            for k in a["overlapping_rejections"]
        }
    )
    for model in ("A0", "B0"):
        triggered = [row for row in audits if row["models"][model]["trigger_steps"]]
        eligible = [row for row in triggered if row["models"][model]["eligible_steps"]]

        def counts(rows):
            return {
                "targets": len(rows),
                "videos": len({row["video_id"] for row in rows}),
            }

        coverage[model] = {
            "persistent_failure": counts(triggered),
            "full_eligibility": counts(eligible),
            "nonexclusive_reason_seen_at_any_trigger": {
                key: counts(
                    [
                        row
                        for row in triggered
                        if row["models"][model]["overlapping_rejections"].get(key, 0)
                    ]
                )
                for key in reason_keys
            },
            "never_eligible_after_any_trigger": counts(
                [row for row in triggered if not row["models"][model]["eligible_steps"]]
            ),
            "state_detail_seen_at_any_trigger": {
                key: counts(
                    [
                        row
                        for row in triggered
                        if row["models"][model]["state_detail_rejections"].get(key, 0)
                    ]
                )
                for key in sorted(
                    {
                        key
                        for row in triggered
                        for key in row["models"][model]["state_detail_rejections"]
                    }
                )
            },
            "note": "A target can have an excluded trigger and a later eligible trigger; nonexclusive reason counts are NOT disjoint losses.",
        }
    review = {
        "schema": 1,
        "status": "pending_second_human_confirmation_NO_HR_execution",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "protocol_path": str(Path(protocol_path).resolve()),
        "protocol_sha256": digest(protocol_path),
        "baseline_path": str(baseline),
        "baseline_summary_sha256": digest(baseline / "summary.json"),
        "baseline_verification_sha256": digest(baseline / "verification.json"),
        "data_manifest_sha256": summary["sample_manifest_sha256"],
        "dataset_split": "evaluation",
        "selection_information": "native prefix through t plus future GT visibility ONLY; no H/R or future native scores",
        "H_R_runs": 0,
        "training_runs": 0,
        "all_eligible_failure_steps": len(failures),
        "all_eligible_stable_steps": len(controls),
        "events": selected,
        "repeat_event_id": repeat,
        "proposed_main_branches": 8 * len(selected),
        "proposed_repeat_branches": 8 if repeat else 0,
        "coverage": coverage,
        "selection_source_sha256": digest(Path(__file__)),
    }
    write_json(output / "event-review.json", review)
    write_json(
        output / "screening-audit.json",
        {
            "coverage": coverage,
            "targets": audits,
            "eligible_failures": failures,
            "eligible_controls": controls,
        },
    )
    (output / "evaluation_review.py.txt").write_bytes(Path(__file__).read_bytes())
    write_review_text(output, review, summary)
    return review


def write_review_text(output, review, summary):
    metrics = read_json(Path(review["baseline_path"]) / "metrics.json")
    lines = [
        "最终40段保留集：第一阶段结果与H/R待审阅清单",
        "",
        "本轮只运行原生YOLO/A0/B0；H/R运行0次，训练0次。以下分支只是建议规模，须第二次人工确认。",
        "事件按模型分别标注失败/维持；纠正后30步完整GT可见是入选条件，不看之后原生或H/R好坏。",
        "同视频最多一个失败事件，优先B持续失败，再按t0/GT排序；对照按类别从未用视频确定性选取。",
        "",
    ]
    for model, data in metrics.items():
        m = data["macro"]
        lines.append(
            f'{model}: HOTA={100*m["HOTA"]:.3f}, IDF1={100*m["IDF1"]:.3f}, FP={m["FP"]}, FN={m["FN"]}, IDSW={m["IDSW"]}'
        )
    lines += [
        "",
        f'建议事件{len(review["events"])}个，主分支{review["proposed_main_branches"]}个；复跑{review["repeat_event_id"]}的{review["proposed_repeat_branches"]}个分支。',
        "",
    ]
    for e in review["events"]:
        lines.append(
            f'{e["event_id"]}: {e["kind"]}, video={e["video_id"]}, {e["category"]}, GT={e["gt_id"]}, t0={e["frame"]}; A={e["labels"]["A0"]}, B={e["labels"]["B0"]}'
        )
        lines.append(
            f'  固定ID A={e["anchors"]["A0"]["prediction_id"]}, B={e["anchors"]["B0"]["prediction_id"]}; 最近3步IoU={e["recent_three_iou"]}'
        )
        lines.append(f'  纠正框诊断={e["prompt_diagnostics"]}')
    lines += [
        "",
        "覆盖统计（目标和视频分别计数；排除原因可重叠，且某个目标可能先不合格后合格）：",
        json.dumps(review["coverage"], ensure_ascii=False, indent=2),
        "",
        "不因样本少而缩短窗口、改变门槛、补视频或更换失败定义。缺失类别/没有合格事件均如实报告。",
        "原生40段系统成绩与事件子集恢复成绩分开报告；控制研究用GT路由/参考框，不是自动再识别方案。",
        "H/R若获第二次确认，将每来源分别运行A-H/A-R/B-H/B-R；保留原ID、同一时刻一次纠正，正常后续闭环规则不变。",
        "先看N→H的纠正收益，再看H→R的重置增量；固定ID mask IoU≥0.5，连续3步确认，排除纠正当步，读取8/20/30步。",
        "记录平均IoU、正确步数、确认延迟、复发、最长正确段、末段结果、实际提示分歧与TTL删除。",
        "YOLO/参考不是预设好/坏提示等级；先前质量是观察代理量，不声称人为操纵了历史可靠性。",
        "硬件共享状态下耗时不能用于正式FPS；本轮没有独立AP sweep、训练或自动策略。",
    ]
    text = "\n".join(lines) + "\n"
    (output / "REVIEW_ZH.txt").write_text(text, encoding="utf-8")
    rows = []
    for e in review["events"]:
        link = Path(review["baseline_path"]) / "index.html"
        rows.append(
            f'<tr><td>{e["event_id"]}</td><td><a href="{link.as_uri()}#video-{e["video_id"]}">{e["video_id"]}</a></td><td>{escape(e["category"])}</td><td>{e["gt_id"]}</td><td>{e["frame"]}</td><td>{e["labels"]["A0"]}</td><td>{e["labels"]["B0"]}</td></tr>'
        )
    page = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>保留集第一阶段审阅</title>'
        "<style>body{max-width:1150px;margin:32px auto;padding:0 20px;background:#111a20;color:#eaf1f4;font:16px/1.7 system-ui}a{color:#a6dfcf}td,th{padding:10px;text-align:left;border-bottom:1px solid #456}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>"
        "<h1>保留集第一阶段：基线完成，H/R待确认</h1><p>H/R运行0次。按冻结规则生成，尚未准备干预执行配置。</p>"
        "<table><tr><th>事件</th><th>视频</th><th>类别</th><th>GT</th><th>t0</th><th>A前史</th><th>B前史</th></tr>"
        + "".join(rows)
        + "</table><h2>规则、数值与排除统计</h2><pre>"
        + escape(text)
        + "</pre></html>"
    )
    (output / "index.html").write_text(page, encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    p = subs.add_parser("freeze")
    for name in ("split", "config", "output", "data-root"):
        p.add_argument("--" + name, required=True, type=Path)
    p = subs.add_parser("baseline-selection")
    p.add_argument("--protocol", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p = subs.add_parser("review")
    for name in ("protocol", "baseline", "output"):
        p.add_argument("--" + name, required=True, type=Path)
    a = parser.parse_args(argv)
    if a.command == "freeze":
        result = freeze_protocol(a.split, a.config, a.output, a.data_root)
    elif a.command == "baseline-selection":
        result = baseline_selection(a.protocol, a.output)
    else:
        result = build_review(a.protocol, a.baseline, a.output)
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "status",
                    "dataset_split",
                    "H_R_runs",
                    "proposed_main_branches",
                    "repeat_event_id",
                )
                if k in result
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
