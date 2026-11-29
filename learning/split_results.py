"""Import verified validation/held-out archives and render bilingual evidence.

Presentation only: standard-library file reads/copies, no tracking_lab import,
model, inference, new experiment, server change or scientific-result rewrite.
Public manifests contain selected measurements and hashes, never machine paths.
"""

import argparse
import csv
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import shutil

from .study import WEB, link, pick, section
from .navigation import decorate_page
from .video_player import player
from . import protocol

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ("person", "dog", "cat", "horse", "car")
BATCHES = {
    "validation": (
        "validation-baselines-20261121-3080",
        "recovery-validation-20261121-3080",
        "recovery-validation-20261121-analysis",
    ),
    "evaluation": (
        "evaluation-baselines-20261122-3080-completed",
        "recovery-evaluation-20261122-3080",
        "recovery-evaluation-20261122-analysis",
    ),
}
PAGES = tuple(key + suffix + ".html" for key in BATCHES for suffix in ("", ".en"))


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fingerprint(path):
    value = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def write_public(path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if re.search(r"[A-Za-z]:[\\/]|file://|/Users/|/home/", text):
        raise ValueError("Machine paths must not enter the website manifest")
    Path(path).write_text(text, encoding="utf-8")


def draw_curve(path, scores, title):
    """Replot saved numbers with correct split labels; never edit raw figures."""
    from PIL import Image, ImageDraw, ImageFont

    canvas = Image.new("RGB", (1100, 430), "white")
    d = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=16)
    d.text(
        (25, 10),
        title + " | original ID | N gray, H green, R orange",
        fill="black",
        font=font,
    )
    for panel, m in enumerate(("A", "B")):
        x, y, w, h = 55 + panel * 545, 60, 440, 270
        d.text((x, y - 25), m, fill="black", font=font)
        for value in (0, 0.5, 1):
            yy = y + h * (1 - value)
            d.line((x, yy, x + w, yy), fill="#ccc")
            d.text((x - 35, yy - 8), str(value), fill="black", font=font)
        d.rectangle((x, y, x + w, y + h), outline="black")
        for group, color in (("N", "#777"), ("H", "#148050"), ("R", "#cb6300")):
            previous = None
            for r in scores[m][group]["curve"]:
                if r["mask_iou"] is None:
                    previous = None
                    continue
                point = (x + (r["offset"] - 1) * w / 29, y + h * (1 - r["mask_iou"]))
                if previous:
                    d.line((*previous, *point), fill=color, width=3)
                d.ellipse(
                    (point[0] - 2, point[1] - 2, point[0] + 2, point[1] + 2), fill=color
                )
                previous = point
        for tick in (1, 5, 10, 15, 20, 25, 30):
            d.text(
                (x + (tick - 1) * w / 29 - 4, y + h + 8),
                str(tick),
                fill="black",
                font=font,
            )
    d.text(
        (25, 375),
        "Mask IoU. Fixed threshold 0.5. Correction step excluded.",
        fill="black",
        font=font,
    )
    d.text(
        (25, 400),
        "30 exported steps, not seconds. Stable controls are not recovery trials.",
        fill="black",
        font=font,
    )
    canvas.save(path)


def import_split(output, split):
    """Validate lineage, then copy an explicit media/source allowlist."""
    baseline_name, cohort_name, analysis_name = BATCHES[split]
    baseline, cohort, analysis = (
        ROOT / "experiments/runs" / name
        for name in (baseline_name, cohort_name, analysis_name)
    )
    b, bv = read(baseline / "summary.json"), read(baseline / "verification.json")
    c, a, av, f = (
        read(cohort / "cohort.json"),
        read(analysis / "results.json"),
        read(analysis / "verification.json"),
        read(cohort / "frozen-events.json"),
    )
    if not (
        b["status"] == c["status"] == a["status"] == "completed"
        and bv["status"] == av["status"] == "passed"
    ):
        raise ValueError("Only verified complete scientific archives may be imported")
    if (
        b["selection"]["dataset_split"] != split
        or c["dataset_split"] != split
        or len(b["videos"]) != 40
    ):
        raise ValueError("Keep complete forty-video partitions separate")
    if (
        a["cohort_sha256"] != fingerprint(cohort / "cohort.json")
        or c["frozen_selection_sha256"] != fingerprint(cohort / "frozen-events.json")
        or c["actual_branches"] != 48
        or c["repeat_branches"] != 8
        or c["repeat_verification"]["status"] != "passed"
        or any(
            e["independent_Byte_branch_replay"]["status"] != "passed"
            for e in av["events"]
        )
    ):
        raise ValueError("H/R provenance or branch verification differs")
    prefix = split + "-results/"
    target = Path(output) / prefix
    target.mkdir(parents=True, exist_ok=True)
    files = {}

    def asset(source, relative):
        source, dest = Path(source), target / relative
        if not source.is_file():
            raise FileNotFoundError(source)
        dest.parent.mkdir(parents=True, exist_ok=True)
        digest = fingerprint(source)
        if not dest.is_file() or fingerprint(dest) != digest:
            shutil.copy2(source, dest)
        if fingerprint(dest) != digest:
            raise ValueError("Media copy failed integrity check")
        files[Path(relative).as_posix()] = digest
        return prefix + Path(relative).as_posix()

    metrics = read(baseline / "metrics.json")
    source_data = read(Path(b["samples_root"]) / "manifest.json")
    samples = {str(v["id"]): v for v in source_data["samples"]}
    videos = []
    for vid in b["selection"]["video_ids"]:
        key = str(vid)
        videos.append(
            {
                "video_id": vid,
                "frames": b["videos"][key]["frames"],
                "categories": sorted(
                    {
                        ch["category"]
                        for ch in samples[key]["channels"]
                        if ch["category"] in CLASSES
                    }
                ),
                "video": asset(
                    baseline / key / "comparison.mp4", f"baseline/{key}.mp4"
                ),
                "poster": asset(
                    baseline / key / "visuals/00000.jpg", f"baseline/{key}-poster.jpg"
                ),
                "curve": asset(
                    baseline / key / "iou-curve.png", f"baseline/{key}-curve.png"
                ),
            }
        )
    cases = []
    derived_curves = {}
    for row in c["events"]:
        if row["baseline_summary_sha256"] != fingerprint(baseline / "summary.json"):
            raise ValueError("H/R event uses a different native baseline")
        folder = Path(row["folder"]).resolve()
        if (
            not folder.is_relative_to(cohort.resolve())
            or fingerprint(folder / "summary.json") != row["summary_sha256"]
        ):
            raise ValueError("Event archive changed")
        e = next(e for e in f["events"] if e["event_id"] == row["event_id"])
        case = {
            k: e[k]
            for k in (
                "event_id",
                "video_id",
                "gt_id",
                "frame",
                "category",
                "labels",
                "recent_three_iou",
                "anchors",
            )
        }
        case["media"], case["pairs"] = {}, []
        for condition in c["conditions"]:
            stem = row["name"] + "-" + condition
            curve_relative = f"hr/{stem}-curve.png"
            curve_path = target / curve_relative
            curve_path.parent.mkdir(parents=True, exist_ok=True)
            native = read(folder / "visuals" / (stem + "-baseline.json"))
            scores = {m: {"N": native[m]} for m in ("A", "B")}
            event_summary = read(folder / "summary.json")
            for branch in event_summary["branches"]:
                if branch["condition"] == condition:
                    scores[branch["group"][0]][branch["group"][-1]] = read(
                        folder / branch["folder"] / "recovery.json"
                    )
            draw_curve(
                curve_path, scores, split + " / " + e["event_id"] + " / " + condition
            )
            files[curve_relative] = fingerprint(curve_path)
            derived_curves[curve_relative] = {
                "original_curve_sha256": fingerprint(
                    folder / "visuals" / (stem + "-curves.png")
                ),
                "note": "Same saved values; corrected partition label.",
            }
            media = {
                "video": asset(
                    folder / "visuals" / (stem + "-four-groups.mp4"), f"hr/{stem}.mp4"
                ),
                "curve": prefix + curve_relative,
            }
            for offset in (8, 20):
                name = f"{e['event_id']}-{condition}-zoom-plus{offset}.png"
                if (analysis / name).is_file():
                    media["zoom" + str(offset)] = asset(analysis / name, "hr/" + name)
            case["media"][condition] = media
        for p in a["pair_results"]:
            if p["event_id"] != e["event_id"]:
                continue
            compact = {
                k: p[k]
                for k in (
                    "model",
                    "condition",
                    "window",
                    "pre_event_label",
                    "uncorrected",
                    "H",
                    "R",
                    "R_minus_H_correct_steps",
                    "R_minus_H_mean_mask_iou",
                    "actual_target_future_prompts_identical",
                )
            }
            if p["window"] == 30:
                compact["diagnostics"] = {
                    g: {
                        k: p[g + "_diagnostics"][k]
                        for k in ("counts", "first_state_deletion_offset")
                    }
                    for g in ("H", "R")
                }
            case["pairs"].append(compact)
        cases.append(case)
    provenance = {
        "split": split,
        "baseline_run": baseline_name,
        "cohort_run": cohort_name,
        "baseline_summary_sha256": fingerprint(baseline / "summary.json"),
        "baseline_verification_sha256": fingerprint(baseline / "verification.json"),
        "cohort_sha256": fingerprint(cohort / "cohort.json"),
        "analysis_sha256": fingerprint(analysis / "results.json"),
        "analysis_verification_sha256": fingerprint(analysis / "verification.json"),
        "frozen_events_sha256": fingerprint(cohort / "frozen-events.json"),
        "models": b["weights"],
        "versions": b["environment"]["versions"],
        "configuration": b["configuration"],
        "repeat": c["repeat_verification"],
        "independent_CPU_Byte_replays": 24,
        "resource_exception": (
            {
                "video_id": 2981,
                "method": "B0",
                "active_target_guard": 64,
                "observed_peak_active": 37,
                "preserved_native_files": 4476,
                "whole_batch_SAM_peak_unrecorded": True,
            }
            if split == "evaluation"
            else None
        ),
    }
    codes = []
    first = Path(c["events"][0]["folder"])
    for name in (
        "recovery_engines.py",
        "recovery_metrics.py",
        "natural_report.py",
        split + "_recovery.py",
    ):
        source = first / "code" / (name + ".txt")
        if source.is_file():
            codes.append(
                {
                    "name": name,
                    "url": asset(source, "code/" + name + ".txt"),
                    "kind": "inference-time source snapshot",
                }
            )
    write_public(target / "provenance.json", provenance)
    write_public(target / "metrics.json", metrics)
    rows = []
    for case in cases:
        for p in case["pairs"]:
            rows.append(
                {
                    "event_id": case["event_id"],
                    "video_id": case["video_id"],
                    "gt_id": case["gt_id"],
                    **{
                        k: p[k]
                        for k in ("model", "condition", "window", "pre_event_label")
                    },
                    **{
                        g + "_" + k: v
                        for g in ("uncorrected", "H", "R")
                        for k, v in p[g].items()
                    },
                }
            )
    with (target / "paired-scores.csv.txt").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(dict.fromkeys(k for r in rows for k in r))
        )
        writer.writeheader()
        writer.writerows(rows)
    funnel = None
    if split == "evaluation":
        funnel = read(
            ROOT / "experiments/reviews/evaluation-20261122/coverage-funnel.json"
        )
    manifest = {
        "status": "completed",
        "split": split,
        "baseline_videos": 40,
        "steps": sum(v["frames"] for v in videos),
        "events": 6,
        "main_branches": 48,
        "repeat_branches": 8,
        "videos": videos,
        "cases": cases,
        "macro": {m: v["macro"] for m, v in metrics.items()},
        "per_class": {
            m: {k: r["scores"] for k, r in v["per_class"].items()}
            for m, v in metrics.items()
        },
        "provenance": provenance,
        "coverage_funnel": funnel,
        "code": codes,
        "files": files,
        "derived_curves": derived_curves,
    }
    write_public(target / "manifest.json", manifest)
    return manifest


def table(headers, rows):
    return (
        '<div class="table-wrap"><table><thead><tr>'
        + "".join("<th>" + escape(str(x)) + "</th>" for x in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join("<td>" + escape(str(x)) + "</td>" for x in row) + "</tr>"
            for row in rows
        )
        + "</tbody></table></div>"
    )


def paragraph(t, zh, en):
    return "<p>" + t(zh, en) + "</p>"


def findings(split, t):
    entries = (
        [
            (
                "狗VH03：SAM重置改善恢复",
                "Dog VH03: SAM reset improves recovery",
                "SAM的N/H/R=27/27/30；YOLO框下平均IoU约0.543→0.740，参考框R约0.835。重置多3个正确步骤、复发2次→0次；不能把全部30步当作新增恢复。",
                "SAM N/H/R = 27/27/30. Mean IoU rises from about 0.543 to 0.740 with YOLO boxes; reference-box R reaches about 0.835. Reset adds three correct steps and removes two relapses—not 30 newly recovered steps.",
            ),
            (
                "重叠人物VH04：历史保护身份，框来源改变结局",
                "Overlapping people VH04: history protects identity; box source changes the outcome",
                "YOLO框下，SAM的N/H/R=30/30/0；参考框下均30。该YOLO框置信度0.837、框IoU0.526，但检测mask对应另一人。R先24步跟错/低IoU，第25步才被TTL删除，最后6步无输出。ByteTrack原生29步，YOLO纠正后H/R均0，参考框下均29。",
                "With YOLO boxes, SAM N/H/R = 30/30/0; all reach 30 with reference boxes. The YOLO box has confidence 0.837 and box IoU 0.526, but its mask belongs to another person. R is wrong/low-IoU for 24 steps, then TTL deletes it at +25, leaving six missing outputs. ByteTrack scores 29 natively, zero after either YOLO correction, and 29 with reference boxes.",
            ),
            (
                "猫VH01：纠正收益不等于重置收益",
                "Cat VH01: correction benefit is not reset benefit",
                "SAM由原生4步升至H/R的30步。两组都更新最后观测时间并活到正常刷新，主要收益包括补充观测和生命周期维持。ByteTrack仍0步；不少步骤有准确检测，原ID却未关联成功。",
                "SAM rises from four native correct steps to 30 under both H and R. Both update the last observation and survive until normal refreshes; benefits include the added observation and lifecycle support. ByteTrack remains at zero: accurate detections often exist but the original ID does not associate.",
            ),
        ]
        if split == "validation"
        else [
            (
                "冲浪人物EF01：保留帮助ByteTrack延迟恢复",
                "Surfer EF01: retention supports delayed ByteTrack recovery",
                "两来源均N/H/R=0/19/1。H在+10开始连续19步正确，+12确认恢复，末两步再次失联；R仅+7正确一次，未确认恢复。失败时仍有准确检测，原状态没有删除。保留有收益，但不是永久修复。",
                "Both sources give N/H/R = 0/19/1. H begins 19 consecutive correct steps at +10, confirms at +12, and loses the target in the final two steps. R is correct only at +7 and never confirms recovery. Accurate detections exist during failures and the state is not deleted. Retention helps without permanently repairing tracking.",
            ),
            (
                "攀岩人物EC02：框来源使ByteTrack的H/R优劣反转",
                "Climber EC02: box source reverses ByteTrack's H/R ordering",
                "YOLO框N/H/R=28/28/5；参考框=28/29/30。第+6步同一准确检测，H原ID2代价0.5673、竞争ID3为0.5890，原ID获配；R原ID代价变为0.5991，检测被ID3接走。两者都没超过0.8门限，这是竞争性一对一关联，不是TTL删除。参考框下R仅比H多1步。",
                "YOLO-box N/H/R = 28/28/5; reference-box = 28/29/30. At +6, the same accurate detection costs 0.5673 for retained ID2 versus 0.5890 for competing ID3. Reset changes ID2's cost to 0.5991, so ID3 receives it. Both are below the 0.8 threshold: this is competitive one-to-one association, not TTL deletion. Reference-box R exceeds H by just one step.",
            ),
            (
                "SAM：成功步数持平，mask质量仍有差异",
                "SAM: equal success counts can hide mask-quality differences",
                "所有B的N/H/R均30步正确。马的YOLO条件H/R平均IoU为0.622/0.783；攀岩人物YOLO条件为0.765/0.655，参考条件为0.764/0.811。12个B配对的后续实际提示全部一致。这里支持稳定维持时的质量差异，没有SAM持续失败后的恢复样本。",
                "Every B N/H/R trajectory has 30 correct steps. Horse YOLO-box H/R mean IoU is 0.622/0.783; climber YOLO-box values are 0.765/0.655, versus 0.764/0.811 with reference boxes. Actual subsequent prompts match in all 12 B pairs. This supports conditional quality effects during maintenance, not recovery after persistent SAM failure.",
            ),
        ]
    )
    targets = (
        ("VH03", "VH04", "VH01") if split == "validation" else ("EF01", "EC02", "EC05")
    )
    return "".join(
        '<article class="split-finding"><h3>'
        + t(zh, en)
        + "</h3>"
        + paragraph(t, body, english)
        + "<p>"
        + link(
            "#event-" + targets[i], t("查看对应事件与视频", "View the event and videos")
        )
        + "</p>"
        + "</article>"
        for i, (zh, en, body, english) in enumerate(entries)
    )


def content(data, split, language):
    t = lambda zh, en: pick(language, zh, en)
    suffix = ".en" if language == "en" else ""
    other = "evaluation" if split == "validation" else "validation"
    blocks = []

    def add(key, zh, en, body):
        blocks.append((key, t(zh, en), body))

    if data is None:
        add(
            "scope",
            "此副本没有导入证据",
            "Evidence is not attached",
            paragraph(
                t,
                "可阅读实验流程；未附保存评分或视频，页面不启动实验。",
                "The workflow is readable; saved scores/videos are not attached and this page never starts experiments.",
            ),
        )
        return blocks
    prefix = split + "-results/"
    add(
        "scope",
        "在实验主线中的位置",
        "Position in the experiment sequence",
        paragraph(
            t,
            "开发研究之后，先用40段验证集检查现象，再冻结规则进入40段保留集。两个划分的成绩和事件单独报告。",
            "After development, examine findings on 40 validation videos, then freeze rules before 40 held-out videos. Keep scores and events separate by split.",
        )
        + f'<p class="split-summary">40 '
        + t("段基线", "baseline videos")
        + f' · {data["steps"]} '
        + t("导出步", "exported steps")
        + " · 6 "
        + t("事件", "events")
        + " · 48 "
        + t("主分支＋8复跑", "main +8 repeat branches")
        + "</p>"
        + paragraph(
            t,
            "A0=YOLO+ByteTrack；B0=YOLO框辅助SAM2.1。N=未纠正原生轨迹，H=保留，R=重置。",
            "A0=YOLO+ByteTrack; B0=YOLO-box-assisted SAM2.1. N=native/uncorrected, H=retain, R=reset.",
        )
        + "<p>"
        + link(
            other + suffix + ".html",
            t(
                "接着看保留集" if split == "validation" else "回看验证集",
                (
                    "Continue to held-out evaluation"
                    if split == "validation"
                    else "Review validation"
                ),
            ),
        )
        + " · "
        + link(
            "recovery-natural" + suffix + ".html",
            t("早期开发案例", "Earlier development cases"),
        )
        + "</p>",
    )
    headers = [
        t("系统／类别", "System / class"),
        "HOTA",
        "DetA",
        "AssA",
        "IDF1",
        "FP",
        "FN",
        "IDSW",
    ]

    def score(label, m):
        return [
            label,
            *[f"{100*m[k]:.2f}" for k in ("HOTA", "DetA", "AssA", "IDF1")],
            *[m[k] for k in ("FP", "FN", "IDSW")],
        ]

    add(
        "baseline",
        "40段完整系统成绩",
        "Complete-system scores on 40 videos",
        paragraph(
            t,
            "HOTA/DetA/AssA/IDF1显示百分数；TrackEval先合并同类别视频，再对五类等权。计数求和。自动基线不用GT提示。不同划分的场景组成不同，不能把分数升降说成模型改进。",
            "HOTA/DetA/AssA/IDF1 are percentages: TrackEval combines videos within class, then averages five classes equally. Counts are summed. Automatic baselines use no GT prompts. Split composition differs, so score changes across splits are not model improvements.",
        )
        + paragraph(
            t,
            "FP依据当前实例标注计数。未标注背景人物可能计入FP；额外预测不一概等于幻觉或重复目标。HOTA较高也可能伴随更多FP，需同时看DetA、AssA和IDF1。",
            "FP is counted against current instance labels. An unlabeled background person may count as FP; extra outputs are not uniformly hallucinations or duplicates. Higher HOTA can coexist with more FP, so read DetA, AssA and IDF1 too.",
        )
        + table(headers, [score(m, v) for m, v in data["macro"].items()])
        + "<details><summary>"
        + t("五类成绩", "Per-class scores")
        + "</summary>"
        + table(
            headers,
            [
                score(m + " / " + k, v)
                for m, rows in data["per_class"].items()
                for k, v in rows.items()
            ],
        )
        + "</details>"
        + "<p>"
        + link(prefix + "metrics.json", t("完整数值", "Complete numeric results"))
        + " · "
        + link(
            "handbook" + suffix + ".html#chapter-6",
            t("指标解释", "Metric explanations"),
        )
        + "</p>",
    )
    native = []
    for v in data["videos"]:
        native.append(
            f'<details class="split-video" id="video-{v["video_id"]}"><summary>{v["video_id"]} · {escape(", ".join(v["categories"]))} · {v["frames"]} '
            + t("步", "steps")
            + "</summary>"
            + player(f'<video controls preload="none" poster="{v["poster"]}" src="{v["video"]}"></video>', language)
            + '<details><summary>'
            + t("逐步IoU曲线", "Per-step IoU curve")
            + f'</summary><img loading="lazy" src="{v["curve"]}" alt="IoU curve"></details></details>'
        )
    add(
        "baseline-videos",
        "全部40段基线视频",
        "All 40 baseline videos",
        paragraph(
            t,
            "上排原图／GT，中排A0／像素错误，下排B0／像素错误。预测ID与GT编号独立。像素并集图不识别同类ID互换。播放5fps不是推理速度。",
            "Top: RGB/GT; middle: A0/pixel errors; bottom: B0/pixel errors. Prediction IDs differ from GT channel IDs. Pixel-union errors do not detect same-class ID swaps. Playback at 5 fps is not inference speed.",
        )
        + '<details class="split-native-archive"><summary>'
        + t("展开全部40段视频", "Browse all 40 baseline videos")
        + "</summary>"
        + "".join(native)
        + "</details>",
    )
    add(
        "protocol", "从完整N到GT辅助的受控纠正", "From complete N to GT-assisted correction",
        protocol.overview(language)
        + protocol.eligibility(language)
        + protocol.comparisons(language)
        + '<details><summary>' + t("逐项查看GT的作用", "Inspect each use of GT") + '</summary>'
        + protocol.gt_roles(language) + '</details><p>'
        + link("experiments" + suffix + ".html#case-study", t("用EF01走完一次实验", "Follow one complete experiment with EF01")) + '</p>',
    )
    labels = {
        "persistent_failure": t("持续失败", "Persistent failure"),
        "maintenance": t("稳定维持", "Maintenance"),
        "recently_unstable": t("近期不稳定", "Recently unstable"),
    }
    roster = []
    cards = []
    for case in data["cases"]:
        eid = case["event_id"]
        roster.append(
            [
                eid,
                case["video_id"],
                case["gt_id"],
                case["frame"],
                case["category"],
                labels[case["labels"]["A0"]],
                labels[case["labels"]["B0"]],
            ]
        )
        rows = []
        all_rows = []
        for p in case["pairs"]:
            n, h, r = (p[k] for k in ("uncorrected", "H", "R"))
            row = [
                p["model"] + " / " + p["condition"],
                p["window"],
                n["correct_visible_steps"],
                h["correct_visible_steps"],
                r["correct_visible_steps"],
                h["correct_visible_steps"] - n["correct_visible_steps"],
                r["correct_visible_steps"] - h["correct_visible_steps"],
                f"{h['mean_visible_mask_iou']:.4f} / {r['mean_visible_mask_iou']:.4f}",
                str(h["recovery_confirmed_offset"])
                + " / "
                + str(r["recovery_confirmed_offset"]),
                str(h["relapses"]) + " / " + str(r["relapses"]),
            ]
            all_rows.append(row)
            if p["window"] == 30:
                rows.append(row)
        rh = [
            t("系统／框", "System / box"),
            t("窗口", "Window"),
            "N",
            "H",
            "R",
            "H−N",
            "R−H",
            t("H/R平均IoU", "H/R mean IoU"),
            t("H/R确认偏移", "H/R confirmation offset"),
            t("H/R复发", "H/R relapses"),
        ]
        media = []
        for condition, m in case["media"].items():
            caption = t(
                "YOLO纠正框" if condition == "yolo" else "GT外接参考框",
                (
                    "YOLO corrective box"
                    if condition == "yolo"
                    else "GT-derived reference box"
                ),
            )
            images = "".join(
                f"<p>+{offset} "
                + t("步局部图", "step target view")
                + f'</p><img loading="lazy" src="{m["zoom"+str(offset)]}" alt="{eid} {condition} +{offset}">'
                for offset in (8, 20)
                if "zoom" + str(offset) in m
            )
            media.append(
                "<details><summary>"
                + caption
                + '</summary>'
                + player(f'<video controls preload="none" src="{m["video"]}"></video>', language)
                + f'<img loading="lazy" src="{m["curve"]}" alt="Native and H/R curves">'
                + images
                + "</details>"
            )
        cards.append(
            f'<details class="split-event" id="event-{eid}"><summary>{eid} · {case["video_id"]}/GT{case["gt_id"]}/t{case["frame"]} · {escape(case["category"])}</summary>'
            + f'<p>A={labels[case["labels"]["A0"]]} · B={labels[case["labels"]["B0"]]} · '
            + t("固定预测 ID", "Fixed prediction IDs")
            + f' A={case["anchors"]["A0"]["prediction_id"]}, B={case["anchors"]["B0"]["prediction_id"]}. '
            + link(
                "#video-" + str(case["video_id"]),
                t("原生基线视频", "Native baseline video"),
            )
            + "</p>"
            + table(rh, rows)
            + "<details><summary>"
            + t("全部8/20/30步读数", "All 8/20/30-step readouts")
            + "</summary>"
            + table(rh, all_rows)
            + "</details>"
            + "".join(media)
            + "</details>"
        )
    add(
        "events",
        "清单、N/H/R读数与视频",
        "Roster, N/H/R readouts and videos",
        paragraph(
            t,
            "先比较N与H，再比较同框H与R。正确步数分母为窗口长度；None表示没有连续3步确认，不是零延迟。稳定对照达标不称为从失败中恢复。",
            "Compare N against H, then same-box H against R. Correct-step counts use the window length as denominator. None means no three-step confirmation, not zero delay. Stable-control confirmation is not recovery from failure.",
        )
        + table(
            ["ID", t("视频", "Video"), "GT", "t0", t("类别", "Class"), "A", "B"], roster
        )
        + "".join(cards),
    )
    add("findings", "本批主要发现", "Main findings", findings(split, t))
    cross = [
        [
            t("保留有益", "Retention can help"),
            t("VH04：SAM H30/R0，原生也30。", "VH04: SAM H30/R0; native also 30."),
            t(
                "EF01：ByteTrack N/H/R=0/19/1；H有延迟并复发。",
                "EF01: ByteTrack N/H/R=0/19/1, with delay and relapse.",
            ),
        ],
        [
            t("重置有益", "Reset can help"),
            t(
                "VH03：SAM H27/R30，分割质量也提升。",
                "VH03: SAM H27/R30, with better mask quality.",
            ),
            t(
                "无SAM失败恢复样本；马的维持质量改善；EC02参考框R仅多1步。",
                "No SAM failure-recovery sample; horse maintenance quality improves; EC02 reference R gains only one step.",
            ),
        ],
        [
            t("纠正框影响效果", "Corrective boxes affect outcomes"),
            t(
                "VH04：YOLO框下SAM R0，参考框R30。",
                "VH04: SAM R0 with YOLO box, R30 with reference.",
            ),
            t(
                "EC02：ByteTrack YOLO H28/R5，参考H29/R30。",
                "EC02: ByteTrack YOLO H28/R5 versus reference H29/R30.",
            ),
        ],
    ]
    add(
        "comparison",
        "验证集与保留集怎样相互印证",
        "How validation and held-out evidence connect",
        table(
            [t("问题", "Claim"), t("验证集", "Validation"), t("保留集", "Held-out")],
            cross,
        )
        + paragraph(
            t,
            "这些是条件性案例证据，不是“保留总好”或“重置总好”。纠正框来源不保证质量排序；输出失败也不等于内部历史毫无价值。不同模型、不同来源和复跑不能合并成独立投票。",
            "These are conditional case findings, not universal retention/reset rules. Prompt source does not guarantee a quality ordering, and failed output does not prove useless internal history. Models, sources and repeats are not independent votes.",
        )
        + "<p>"
        + link(
            other + suffix + ".html#findings",
            t("查看另一划分的具体案例", "Inspect cases from the other split"),
        )
        + "</p>",
    )
    if data["coverage_funnel"]:
        funnel = data["coverage_funnel"]
        rows = []
        names = [
            t("曾持续失败", "Persistent failure"),
            t("双方有正确前史", "Both have correct history"),
            t("双方旧状态可操作", "Both old states usable"),
            t("当前YOLO框合格", "Current YOLO box eligible"),
            t("至少30步后续", "At least 30 follow-up steps"),
            t("30步GT全部可见", "GT visible throughout 30 steps"),
        ]
        for i, name in enumerate(names):
            values = [
                (
                    funnel[m]["triggered"]
                    if i == 0
                    else funnel[m]["cumulative_passes"][i - 1]["passed"]
                )
                for m in ("A0", "B0")
            ]
            rows.append(
                [name, *[str(v["targets"]) + " / " + str(v["videos"]) for v in values]]
            )
        add(
            "coverage",
            "排除统计与覆盖缺口",
            "Exclusions and coverage gaps",
            paragraph(
                t,
                "每格为目标数／视频数，同一时刻累计满足全部先前条件。被排除的失败仍计入40段完整系统成绩。",
                "Each cell is targets/videos, with all preceding requirements satisfied at the same trigger. Excluded failures remain in the 40-video system scores.",
            )
            + table([t("累计条件", "Cumulative requirement"), "A0", "B0"], rows)
            + paragraph(
                t,
                "只有1个A失败合格，B为0；另外五事件是每类一个稳定对照。不能把六个事件当六个失败恢复样本，也不估计自然失败率。",
                "Only one A failure qualifies and no B failure does. Five other events are one stable control per class. They are not six failure-recovery trials and do not estimate natural failure prevalence.",
            ),
        )
    add(
        "limits",
        "结论边界与未完成项",
        "Limits and remaining work",
        paragraph(
            t,
            (
                "验证集只有1个SAM持续失败事件，另有3个A失败及稳定对照，主清单覆盖人、狗、猫；它支持诊断，不代替保留评估。"
                if split == "validation"
                else "保留集没有合格SAM持续失败事件，所以没有独立确认SAM失败后的重置收益。稳定维持时mask质量改变可单独报告。"
            ),
            (
                "Validation has one persistent SAM failure, three A failures and stable controls, covering person/dog/cat. It supports diagnosis, not a held-out claim."
                if split == "validation"
                else "No persistent SAM failure qualifies in held-out data; SAM reset benefits after failure were not independently confirmed here. Mask-quality effects during maintenance are a separate result."
            ),
        )
        + paragraph(
            t,
            "H/R只覆盖有合格历史、保留状态、纠正机会和完整30步窗口的目标。历史可靠性是自然观测代理量，不是人为操纵。参考框路由使用GT；还没有自动重置策略、独立YOLO AP或三次预热同步端到端FPS。",
            "H/R covers targets with qualifying history, retained state, a correction opportunity and a full 30-step window. History reliability is an observed proxy, not a manipulated variable. Reference routing uses GT. No automatic reset policy, standalone YOLO AP, or three warmed synchronized end-to-end FPS runs are completed.",
        )
        + paragraph(
            t,
            "不能看过保留结果后改窗口再称为全新确认性评估。后续若改变规则，必须单列补充研究。",
            "Changing windows after seeing held-out results does not create a new untouched confirmation set. Any changed protocol belongs in a separately labeled follow-up.",
        ),
    )
    repeat = data["provenance"]["repeat"]
    add(
        "records",
        "版本、复核与下载",
        "Versions, verification and downloads",
        paragraph(
            t,
            f'24个ByteTrack分支独立CPU精确重放。复跑{repeat["event_id"]}的{repeat["saved_branch_frames"]}分支帧、{repeat["masks_compared"]}实例mask及恢复曲线一致；复跑不增加样本量。',
            f'All 24 ByteTrack branches replay exactly on CPU. Repeat {repeat["event_id"]} matches {repeat["saved_branch_frames"]} branch frames, {repeat["masks_compared"]} instance masks and recovery curves; repeats add no samples.',
        )
        + "<p>"
        + link(
            prefix + "provenance.json",
            t("版本／权重／来源指纹", "Versions / weights / lineage hashes"),
        )
        + ' · <a href="'
        + prefix
        + 'paired-scores.csv.txt" download="'
        + split
        + '-paired-scores.csv">'
        + t("下载配对CSV", "Download paired CSV")
        + "</a></p>"
        + "<p>"
        + " · ".join(link(s["url"], s["name"]) for s in data["code"])
        + "</p>"
        + (
            paragraph(
                t,
                "2981是骑手／马视频，触发的是活跃预测轨迹资源保护。经确认仅该段B0上限32→64并补齐，峰值37条活跃预测轨迹，不是37个GT目标。原39段B0与40段YOLO/A0逐文件保留；六个H/R事件不含2981，整批SAM峰值未记录。",
                "Video 2981 shows a rider/horse. Its active predicted-track resource guard was raised from 32 to 64 for that approved B0 rerun only. The observed peak is 37 active prediction tracks, not 37 GT objects. Original 39 B0 and 40 YOLO/A0 outputs are preserved. H/R excludes 2981; full-batch SAM peak VRAM was not recorded.",
            )
            if split == "evaluation"
            else ""
        ),
    )
    order = (
        "scope",
        "baseline",
        "findings",
        "comparison",
        "protocol",
        "events",
        "baseline-videos",
        "coverage",
        "limits",
        "records",
    )
    blocks.sort(key=lambda block: order.index(block[0]))
    return blocks


CSS = """
.split-summary{border-left:3px solid var(--accent);padding:1rem;background:var(--panel);margin:1rem 0}.split-flow{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:1rem;padding:0;list-style-position:inside}.split-flow li{padding:1rem;border:1px solid var(--line)}.split-video,.split-event{padding:1rem;border:1px solid var(--line);border-radius:8px;margin:1rem 0}.split-video summary,.split-event summary{cursor:pointer;font-weight:600}.split-video video,.split-event video,.split-video img,.split-event img{display:block;width:100%;height:auto;max-width:100%;margin:1rem 0}.split-event table{min-width:720px}.split-finding{padding-left:1rem;border-left:3px solid var(--accent);margin:1.5rem 0}
"""
JS = """
function revealSplitHash(){if(!location.hash)return;const el=document.getElementById(decodeURIComponent(location.hash.slice(1)));if(!el)return;let p=el;while(p){if(p.tagName==='DETAILS')p.open=true;p=p.parentElement;}el.scrollIntoView({block:'start'});}window.addEventListener('hashchange',revealSplitHash);revealSplitHash();
"""


def write_split_pages(output, import_assets=False):
    output = Path(output)
    for split in BATCHES:
        path = output / (split + "-results/manifest.json")
        data = (
            import_split(output, split)
            if import_assets
            else read(path) if path.is_file() else None
        )
        for language in ("zh", "en"):
            t = lambda zh, en: pick(language, zh, en)
            suffix = ".en" if language == "en" else ""
            title = t(
                (
                    "验证集：完整系统与H/R"
                    if split == "validation"
                    else "保留集：系统评估与历史干预"
                ),
                (
                    "Validation: complete systems and H/R"
                    if split == "validation"
                    else "Held-out: system evaluation and history intervention"
                ),
            )
            blocks = content(data, split, language)
            values = {
                "LANG": t("zh-CN", "en"),
                "TITLE": title,
                "INTRO": paragraph(
                    t,
                    "先看完整系统，再看事件对照，最后核对结论边界。",
                    "Read system results, paired events, then the limits of the evidence.",
                ),
                "HOME": "index" + suffix + ".html",
                "OTHER": split + ("" if suffix else ".en") + ".html",
                "CSS": "".join(
                    (WEB / n).read_text(encoding="utf-8")
                    for n in ("tutorial.css", "study.css", "recovery.css")
                )
                + CSS,
                "JS": (WEB / "study.js").read_text(encoding="utf-8") + JS,
                "NAV": "".join(link("#" + k, title) for k, title, _ in blocks),
                "BODY": "".join(section(k, title, body) for k, title, body in blocks),
                "SWITCH": t("English", "中文"),
                "BACK": t("项目总览", "Project overview"),
                "MENU": t("本页目录", "On this page"),
                "THEME": t("切换主题", "Theme"),
                "SKIP": t("跳到正文", "Skip to content"),
                "TRAIL": t(
                    "真实实验 · " + ("验证" if split == "validation" else "保留评估"),
                    "Real experiments · "
                    + (
                        "validation" if split == "validation" else "held-out evaluation"
                    ),
                ),
                "FOOT": t(
                    "只读保存结果；网页不会运行模型。",
                    "Saved results only; no model runs from this page.",
                ),
            }
            text = re.sub(
                r"@@([A-Z_]+)@@",
                lambda m: values[m[1]],
                (WEB / "study.html").read_text(encoding="utf-8"),
            )
            (output / (split + suffix + ".html")).write_text(
                decorate_page(text, language, split, output), encoding="utf-8"
            )


def progress_block(output, language):
    if not (Path(output) / "evaluation-results/manifest.json").is_file():
        return None
    t = lambda zh, en: pick(language, zh, en)
    suffix = ".en" if language == "en" else ""
    return (
        "heldout-update",
        t(
            "最新：保留集基线与H/R已完成",
            "Latest: held-out baselines and H/R completed",
        ),
        paragraph(
            t,
            "40段系统评估；六事件48主分支＋8复跑。ByteTrack保留历史出现恢复收益，框来源改变H/R相对效果；SAM无合格持续失败事件，主要补充分割质量证据。",
            "40 complete-system videos; six events, 48 main branches and 8 repeats. ByteTrack retention helps recovery in EF01, and box source changes relative H/R effects in EC02. No persistent SAM failure qualifies; its evidence concerns mask quality.",
        )
        + "<p>"
        + link(
            "evaluation" + suffix + ".html",
            t("保留集结果与视频", "Held-out results and videos"),
        )
        + " · "
        + link(
            "validation" + suffix + ".html",
            t("对照此前验证集", "Compare with validation"),
        )
        + "</p>",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    write_split_pages(p.parse_args().output, import_assets=True)
