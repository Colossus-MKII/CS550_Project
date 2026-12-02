"""Compare the published M4 cohort and saved RTX checkpoints at identical coordinates."""
import re
from collections import defaultdict
from math import ceil
from statistics import mean

from .current_release import read
from .study import pick


def coordinates(record):
    event = record["event"]
    return event["video_id"], event["gt_id"], event["frame"]


def clip_weighted_accuracy(events, model, box, arm):
    """Average visible-step accuracy over events within each clip, then over clips."""
    by_clip = defaultdict(list)
    for event in events:
        score = event["conditions"][box]["checkpoints"][f"{model}-{arm}"]["30"]
        by_clip[coordinates(event)[0]].append(score["correct_visible_steps"] / score["visible_steps"])
    return 100 * mean(mean(rates) for rates in by_clip.values())


def reset_difference(events, model, box):
    by_video = defaultdict(list)
    for item in events:
        if box in item["conditions"]:
            scores = item["conditions"][box]["checkpoints"]
            h, r = (scores[f"{model}-{g}"]["30"] for g in "HR")
            by_video[coordinates(item)[0]].append(
                r["correct_visible_steps"] / r["visible_steps"]
                - h["correct_visible_steps"] / h["visible_steps"]
            )
    return 100 * mean(mean(deltas) for deltas in by_video.values())


def matched_measurements(output, manifest):
    team = output / "current-results/team/jingdi"
    report = (team / "report.en.html.txt").read_text(encoding="utf-8")
    shared_keys = {tuple(map(int, values)) for values in re.findall(
        r'/recovery/development/(\d+)/[^/"]+/\d+-GT(\d+)-t(\d+)/reference/curves\.png', report
    )}
    shared = [e for e in manifest["events"] if e["stage"] == "development" and coordinates(e) in shared_keys]
    table = read(team / "tables.json")["tables"][7]
    rows = []
    for model in ("A", "B"):
        for box in ("yolo", "reference"):
            row, = [r for r in table[1:] if r[0] == "reviewed development anchor" and r[2:4] == [box, model+"0"]]
            if len(shared) != int(row[4]) or len({coordinates(e)[0] for e in shared}) != len(shared):
                raise ValueError("Matched cohort no longer corresponds to the published development table")
            rtx_rates = tuple(clip_weighted_accuracy(shared, model, box, arm) for arm in "HR")
            rows.append((model, box, (float(row[6].removesuffix("%")), float(row[7].removesuffix("%"))),
                         rtx_rates, float(row[8].split()[0])))
    return len(shared), rows


def matched_results(output, manifest):
    """Keep the published M4 difference at its original precision for the project table."""
    count, measurements = matched_measurements(output, manifest)
    return count, [(model, box, jd_gap, yp[1] - yp[0]) for model, box, jd, yp, jd_gap in measurements]


def paired_accuracy_chart(language, measurements, columns):
    t = lambda zh, en: pick(language, zh, en)
    # Points encode positions on a shared scale (rather than lengths from zero).
    lowest = min(min(pair) for _, _, runs in measurements for pair in runs)
    start = min(90, int(lowest // 10) * 10)
    ticks = (start, (start + 100) / 2, 100)
    axis = '<div class="pair-axis" aria-hidden="true">' + ''.join(
        f'<span>{v:g}%</span>' for v in ticks
    ) + '</div>'
    keep_label, reset_label = t("保留历史", "Keep history"), t("重置历史", "Reset history")
    rows = []
    for model, box, runs in measurements:
        tracker = "ByteTrack" if model == "A" else "SAM 2.1"
        source = t("YOLO 检测框", "YOLO box") if box == "yolo" else t("数据集标注框", "GT box")
        cells = []
        for keep, reset in runs:
            points = []
            for arm, rate, label in (("reset", reset, reset_label), ("keep", keep, keep_label)):
                position = 100 * (rate - start) / (100 - start)
                side = "left" if (arm == "reset") == (reset <= keep) else "right"
                points.append(
                    f'<span class="pair-point {arm} {side}" style="left:{position:.4f}%">'
                    f'<span class="sr-only">{label} </span><b>{rate:.1f}%</b></span>'
                )
            lower = 100 * (min(keep, reset) - start) / (100 - start)
            width = 100 * abs(keep - reset) / (100 - start)
            cells.append(f'<td><div class="pair-track"><i aria-hidden="true" style="left:{lower:.4f}%;width:{width:.4f}%"></i>'
                         + ''.join(points) + '</div></td>')
        rows.append(f'<tr><th scope="row">{tracker}<small>{source}</small></th>{"".join(cells)}</tr>')
    return ('<div class="pair-legend" aria-hidden="true">'
            f'<span class="reset">{reset_label}</span><span class="keep">{keep_label}</span></div>'
            f'<table class="paired-accuracy"><thead><tr><th scope="col">{t("跟踪器 / 纠正框", "Tracker / box")}</th>'
            + ''.join(f'<th scope="col">{heading}{axis}</th>' for heading in columns)
            + '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table>')


def accuracy_lead(language, reset_minus_retain):
    """Name the higher accuracy, using the published R−H difference in percentage points."""
    margin = f"{abs(reset_minus_retain):.1f}"
    if margin == "0.0":
        return pick(language, "持平（按显示精度）", "Tied at displayed precision")
    if reset_minus_retain < 0:
        return pick(language, f"保留领先 {margin} 个百分点", f"Retention leads by {margin} pp")
    return pick(language, f"重置领先 {margin} 个百分点", f"Reset leads by {margin} pp")


def matched_table(language, result, *, show_bars=False):
    t = lambda zh, en: pick(language, zh, en)
    n, rows = result
    heads = (t("跟踪器", "Tracker"), t("纠正框", "Correction box"), "Jingdi · M4", "Yupu · RTX 3080")
    if show_bars:
        largest_gap = max(max(abs(jd), abs(yp)) for _, _, jd, yp in rows)
        limit = max(1, ceil(largest_gap / 5)) * 5
    body = ""
    for model, box, jd, yp in rows:
        source = "YOLO" if box == "yolo" else t("人工参考框", "GT reference")
        method = "ByteTrack" if model == "A" else "SAM"
        body += f'<tr><th scope="row">{method}</th><td>{source}</td>'
        for delta in (jd, yp):
            bar = ''
            if show_bars:
                width = 100 * abs(delta) / limit
                bar = f'<span class="lead-track" aria-hidden="true"><i style="width:{width:.4f}%"></i></span>'
            body += f'<td>{accuracy_lead(language, delta)}{bar}</td>'
        body += '</tr>'
    caption = t(f"同一批 {n} 个开发事件 · 纠正后 30 步内的平均正确率差距",
                f"Same {n} development events · mean accuracy gap over the next 30 steps (pp = percentage points)")
    if show_bars:
        caption += t(f'。每段视频等权，两列条形均从 0 到 {limit} 个百分点。',
                     f'. Each clip counts equally. Both columns use a scale of 0 to {limit} percentage points.')
    return (f'<div class="table-wrap"><table class="matched-table"><caption>{caption}</caption><thead><tr>'
            + "".join(f'<th scope="col">{h}</th>' for h in heads)
            + '</tr></thead><tbody>' + body + '</tbody></table></div>')
