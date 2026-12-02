"""Import the saved November 30 replication into the local results website."""
from collections import Counter
from html import escape
from pathlib import Path
import re
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

from .current_release import MARKER, digest, load_condition, public, read, rows, write_json

REPLICATION = "hr-replication-20261130-3080"
PREFIX = "current-results/" + REPLICATION + "/"
INDEX = PREFIX + "index.json"
RECORDS = (
    "README.md", "aggregate.json", "event-pairs.csv", "event-selection.json",
    "failure-audit-check.json", "failure-funnel.json", "ineligible-details.json",
    "input-verification.json", "replication-plan.json", "verification.json", "2782-exception.json",
)


def portable_bundle(path, root, names):
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name in sorted(names):
            source = (root / name).resolve()
            if not source.is_relative_to(root.resolve()):
                raise ValueError(f"Invalid bundle path {name}")
            if source.suffix not in {".npz", ".png"}:
                if re.search(r"[A-Za-z]:[\\/]|file://|/Users/|/home/", source.read_text(encoding="utf-8-sig")):
                    raise ValueError(f"Host path in {name}")
            archive.write(source, name)


def import_replication(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    manifest = read(output / MARKER)
    root = source.parents[1] / "results"
    portable, main = root / "2026-11-30-replication", root / "2026-11-29"
    verified = read(portable / "verification.json")
    if source.name != REPLICATION or verified["status"] != "passed":
        raise ValueError("A verified November 30 replication is required")
    target = output / PREFIX
    files, videos, events, metrics = {}, [], [], {}

    def copy(src, relative):
        dest = target / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix == ".json":
            write_json(dest, public(read(src)))
        elif not dest.exists() or digest(dest) != digest(src):
            shutil.copy2(src, dest)
        key = PREFIX + relative
        files[key] = digest(dest)
        if src.suffix != ".json" and files[key] != digest(src):
            raise ValueError(f"Copy mismatch for {relative}")
        return key

    for name in RECORDS:
        copy(portable / name, "records/" + name + (".txt" if name.endswith((".md", ".csv")) else ""))
    for relative, expected in verified["receipts"].items():
        receipt = source / relative
        if not receipt.resolve().is_relative_to(source) or digest(receipt) != expected:
            raise ValueError(f"Receipt mismatch for {relative}")
        run = receipt.parent
        parts = Path(relative).parts
        if parts[0] == "resource-stops":
            copy(receipt, relative)
            continue
        if read(receipt)["status"] != "passed" or read(run / "summary.json")["status"] != "completed":
            raise ValueError(f"Incomplete job {relative}")
        job = run.name
        if parts[0] in ("baseline", "baseline64"):
            video, = read(run / "viewer-data.json")["videos"]
            frames = video["frames"]
            if str(video["id"]) != job or any(len(video[key]) != frames for key in ("A0", "B0", "events")):
                raise ValueError(f"Incomplete baseline diagnostics for {job}")
            for frame in range(frames):
                name = f"{job}/visuals/{frame:05d}.jpg"
                copy(run / name, name)
            for name in ("comparison.mp4", "iou-curve.png"):
                copy(run / job / name, job + "/" + name)
            for name in ("metrics.json", "verification.json", "summary.json", "config.json"):
                copy(run / name, job + "/" + name)
            videos.append(public(video))
            metrics[job] = read(run / "metrics.json")
        elif parts[0] == "hr":
            event, = read(run / "events.json")
            if str(event["video_id"]) != job or not all(event["condition_eligibility"][c] for c in ("yolo", "reference")):
                raise ValueError(f"Unexpected event for {job}")
            conditions = {c: load_condition(run, event, c, copy) for c in ("yolo", "reference")}
            for name in ("scores.csv", "frame-curves.csv", "paired-differences.csv", "verification.json", "config.json", "association-audit.json"):
                copy(run / name, f"hr/{job}/" + name + (".txt" if name.endswith(".csv") else ""))
            events.append({"job": job, "event": public(event), "conditions": conditions})
        else:
            raise ValueError(f"Unexpected receipt {relative}")

    audit = sorted((source / "audit46").glob("[0-9]*.json"))
    for path in audit:
        copy(path, "audit46/" + path.name)
    proof = read(portable / "failure-audit-check.json")
    if proof["status"] != "passed" or len(audit) != proof["videos"] or sum(read(p)["tracks"] for p in audit) != proof["target_tracks"]:
        raise ValueError("Failure audit coverage mismatch")
    windows = rows(portable / "event-pairs.csv")
    lookup = {e["job"]: e for e in events}
    seen = set()
    for row in windows:
        key = tuple(row[k] for k in ("video", "box", "model", "window"))
        event = lookup[row["video"]]
        if key in seen or row["event"] != event["event"]["name"]:
            raise ValueError(f"Invalid paired row {key}")
        seen.add(key)
        for group in "NHR":
            score = event["conditions"][row["box"]]["checkpoints"][row["model"] + "-" + group][row["window"]]
            if int(row[group]) != score["correct_visible_steps"]:
                raise ValueError(f"Checkpoint mismatch {key} {group}")
    if (len(videos), len(events), len(seen)) != (20, 16, 192) or len({e["event"]["name"] for e in events}) != 16:
        raise ValueError("Replication coverage mismatch")
    expected = read(main / "SHA256.json")
    for name, sha in expected.items():
        if digest(main / name) != sha:
            raise ValueError(f"Main results package mismatch for {name}")
    for name, folder, names in (("2026-11-29.zip", main, [*expected, "README.md", "SHA256.json"]),
                                ("2026-11-30.zip", portable, RECORDS)):
        portable_bundle(target / name, folder, names)
        files[PREFIX + name] = digest(target / name)
    data = {"videos": videos, "metrics": metrics, "events": events, "verification": verified,
            "aggregate": read(portable / "aggregate.json"), "funnel": read(portable / "failure-funnel.json"),
            "audit_ids": [p.stem for p in audit], "ineligible": read(portable / "ineligible-details.json")}
    write_json(output / INDEX, data)
    files[INDEX] = digest(output / INDEX)
    manifest["replication"] = {"run": REPLICATION, "index": INDEX, "files": files}
    write_json(output / MARKER, manifest)


def direction_rows(main, replication, box):
    """Pair the two models only at the same event, window and correction source."""
    paired = []
    for record in [*main["events"], *replication["events"]]:
        if box not in record["conditions"]:
            continue
        scores = record["conditions"][box]["checkpoints"]
        triplets = [[scores[f"{model}-{group}"]["30"]["correct_visible_steps"] for group in "NHR"] for model in "AB"]
        signs = tuple(1 if h > r else -1 if h < r else 0 for _, h, r in triplets)
        paired.append((record, triplets, signs))
    return paired


def table(headers, body):
    return ('<div class="table-wrap"><table><thead><tr>' +
            ''.join(f'<th scope="col">{h}</th>' for h in headers) +
            '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{v}</td>' for v in row) + '</tr>' for row in body) +
            '</tbody></table></div>')


def review_route(language):
    from .current_site import href, tr
    from .study import link
    t = tr(language)
    groups = [
        [('results#viewer', t('用六格视频、曲线与逐帧错误复核基线', 'Check baseline scores against six-panel video, curves and frame errors'))],
        [('recovery#events', t('在同一选择器查看全部 53 个事件的 N/H/R', 'Inspect all 53 N/H/R events in one explorer')), ('replication#paired', t('查看同一事件的跨模型对照', 'Compare models at the same event'))],
        [('costs', t('检测 AP、系统速度与纠正成本', 'Detector AP, system speed and correction cost'))],
        [('replication#eligibility', t('查证选样资格', 'Check event eligibility')), ('replication#records', t('下载全部来源批次的结果包与验收记录', 'Download all source batches and verification'))],
    ]
    def destination(key):
        page, sep, anchor = key.partition('#')
        return href(page, language, sep + anchor)
    return '<ol>' + ''.join('<li>' + ' · '.join(link(destination(k), v) for k, v in group) + '</li>' for group in groups) + '</ol>'


def render_replication(output, manifest, language):
    from .current_site import baseline, block, href, hr_explorer, render, score_table, tr
    from .study import WEB, link
    t = tr(language)
    data = read(output / manifest['replication']['index'])
    events, videos = data['events'], data['videos']
    funnel = data['funnel']['models']
    def rec(name, label):
        return link(PREFIX + 'records/' + name, label)
    def loc(page, target, label):
        return link(href(page, language, target), label)
    def label(state):
        return {'maintenance': t('稳定', 'Stable'), 'persistent_failure': t('持续失败', 'Persistent failure')}.get(state, escape(state))
    groups = {e['job']: e for e in events}
    dispositions = []
    details = []
    for v in videos:
        vid = str(v['id'])
        clip = loc('development', '?video=' + vid + '#viewer', vid)
        if vid in groups:
            info = loc('recovery', '?hrEvent=' + vid + '#events', groups[vid]['event']['name'])
        else:
            info = t('无合格事件', 'No eligible event')
        if vid == '2782':
            info += ' · ' + rec('2782-exception.json', t('上限 64，实际峰值 35', '64-slot exception, peak 35'))
        dispositions.append([clip, v['frames'], info, link(PREFIX + vid + '/verification.json', t('基线核验', 'Verification'))])
        details.append('<details><summary>' + vid + ' · ' + t('完整系统评分', 'Whole-system scores') + '</summary>' +
                       score_table(data['metrics'][vid], language) + link(PREFIX + vid + '/metrics.json', t('评分原表', 'Saved metrics')) + '</details>')
    for vid in data['verification']['resource_stops']:
        dispositions.append([str(vid), '—', t('SAM 达到 32 个活跃目标上限，双模型基线未完成', 'SAM reached the 32-slot limit, paired baseline incomplete'),
                             link(PREFIX + f'resource-stops/{vid}.json', t('退出记录', 'Stop receipt'))])
    render(output, language, 'replication-baselines', t('开发视频的选样与资源记录', 'Development selection and resource records'),
           '<p>' + t('21 组中，20 组完成双模型基线。16 组进入 H/R，4 组未找到合格坐标。原始输入核验覆盖 21 组的 764 个 RGB 步。', 'Of 21 groups, 20 completed both baselines. Sixteen had an eligible coordinate and four had none. Input verification covers 764 RGB steps across the 21 groups.') + '</p>',
           [block('coverage', t('21 组视频的去向', 'Disposition of the 21 groups'), table([t('视频', 'Clip'), t('已评分步数', 'Scored clip length'), t('事件资格与资源状态', 'Eligibility and resource status'), t('记录', 'Receipt')], dispositions)),
            block('viewer', t('新增样本来源核对（全部开发视频见开发集）', 'Additional sample source check; all clips are in Development'), baseline({'prefix': PREFIX, 'id_boxes': manifest.get('id_boxes')}, language, videos, 'replication-baselines')),
            block('scores', t('按段核对基线得分', 'Whole-system scores by clip'), ''.join(details)),
            block('follow-up', t('事件资格与跟踪结果', 'Eligibility and tracking outcomes'), loc('replication', '#events', t('统一查看全部事件的 N/H/R', 'Inspect all N/H/R events together')))],
           extra_js=(WEB / 'results.js').read_text(encoding='utf-8'))

    funnel_headers = [t('模型', 'Model'), t('持续失败', 'Persistent failure'), t('合格框', 'Eligible box'), t('剩余 30 步', '30 steps left'), t('连续可见', 'Visible throughout'), t('共同前史', 'Shared prefix'), t('可操作状态', 'Retained state')]
    funnel_table = table(funnel_headers, [[name] + [funnel[m][k]['videos'] for k in ('trigger', 'box', 'window', 'visible', 'strong_prefix', 'retained')] for m, name in [('A0', 'ByteTrack'), ('B0', 'SAM')]])
    audit_links = ' · '.join(link(PREFIX + f'audit46/{vid}.json', vid) for vid in data['audit_ids'])
    funnel_body = '<p>' + t('在 46 段已跑基线、136 条目标轨迹中逐层筛选。表内每格按视频去重，后一列继续筛选前一列。最终两模型均为 0 个合格视频。', 'The audit covers 46 completed clips and 136 target tracks. Each cell counts distinct videos passing all gates through that column. Neither model had a video passing every gate.') + '</p>' + funnel_table
    funnel_body += '<p>' + rec('failure-funnel.json', t('逐目标与逐步计数', 'Target and step counts')) + ' · ' + rec('failure-audit-check.json', t('独立核验', 'Independent verification')) + '</p><details><summary>' + t('46 段逐视频资格记录', 'Per-clip records for all 46 videos') + '</summary><p>' + audit_links + '</p></details>'
    aggregates = []
    for row in data['aggregate']:
        d = row['H-R']
        aggregates.append(['ByteTrack' if row['model'] == 'A' else 'SAM', row['box']] +
                          [f'{row[k]:.2f}%' for k in 'NHR'] + [f'{value:+.2f}' for value in (row['H-N']['pp'], row['R-N']['pp'], -row['H-R']['pp'])] +
                          [' / '.join(str(d[k]) for k in ('losses', 'ties', 'wins'))])
    outcome = '<p>' + t('每个视频一个事件，按视频等权汇总纠正后 30 个可见步的原 ID 正确率。N 沿用自动跟踪，H 在纠正时保留历史，R 在同一纠正时重置历史。差值单位为百分点。', 'One event per video. Rates average fixed-ID correctness over the 30 visible steps following correction, weighting videos equally. N continues automatically. H retains history at correction and R resets it. Differences are in percentage points.') + '</p>'
    outcome += table([t('模型', 'Model'), t('纠正框', 'Box'), 'N', 'H', 'R', 'H−N', 'R−N', 'R−H', t('R 对 H 胜／平／负', 'R vs H wins/ties/losses')], aggregates)
    outcome += '<p>' + t('ByteTrack 的 14 个稳定事件中，2717 和 2736 用 YOLO 框时 R 领先。两个持续失败事件 2734、2913 的 YOLO 框均使 H 和 R 恢复同样多的正确步。SAM 的 16 个事件纠正时均稳定，30 步正确数在三个条件下相同。这批复验对 SAM 持续失败后的恢复没有新增观测。', 'Of the 14 initially stable ByteTrack events, R led with a YOLO box on 2717 and 2736. On the two persistent failures, 2734 and 2913, H and R regained equal numbers of correct steps with YOLO. All 16 SAM events were stable at correction, with equal 30-step counts across N/H/R. This replication adds no observations of recovery from persistent SAM failure.') + '</p>'
    weighted_path = manifest['prefix'] + 'records/hr-video-weighted.csv'
    weighted = []
    for r in rows(output / weighted_path):
        if r['window'] != '30':
            continue
        n, h, reset = [100 * float(r[f'new_{g}_correct_visible_fraction']) for g in 'NHR']
        weighted.append([r['stage'], 'ByteTrack' if r['model'] == 'A' else 'SAM', r['box'], r['stratum_by_new_native_label'],
                         r['distinct_videos'], r['event_count'], *[f'{v:.2f}%' for v in (n, h, reset)], *[f'{v:+.2f}' for v in (h - n, reset - n, reset - h)]])
    outcome += '<details><summary>' + t('主实验的同类读数 · 按阶段和纠正时状态展开', 'Corresponding main-study readouts by split and state at correction') + '</summary><p>' + t('沿用主实验的按视频等权汇总。all_eligible 包含该阶段和框来源的全部合格事件，其余行按各模型在纠正时的状态分层。', 'The main study weights videos equally. Each all_eligible row includes all eligible events in that split and box condition. Other rows group events by each model’s state at correction.') + '</p>'
    outcome += table([t('阶段', 'Split'), t('模型', 'Model'), t('框', 'Box'), t('状态', 'State'), t('视频', 'Clips'), t('事件', 'Events'), 'N', 'H', 'R', 'H−N', 'R−N', 'R−H'], weighted) + link(weighted_path + '.txt', t('分层汇总原表', 'Saved stratified results')) + '</details>'
    paired = '<p>' + t('同一目标、同一纠正步、同一框来源，各自比较纠正后 30 步内 H 与 R 的原 ID 正确步数。行是 ByteTrack，列是 SAM。主实验与新开发复验并列计数，分母随框来源而变。', 'Within the same target, correction step and box source, compare each model’s fixed-ID correct step counts over the next 30 steps. Rows are ByteTrack and columns are SAM. Counts include the main study and the development replication. The denominator depends on box availability.') + '</p>'
    directions = {1: 'H > R', 0: 'H = R', -1: 'H < R'}
    for box in ('yolo', 'reference'):
        pairs = direction_rows(manifest, data, box)
        counts = Counter(signs for _, _, signs in pairs)
        paired += '<h3>' + ('YOLO' if box == 'yolo' else t('GT 参考框', 'GT reference box')) + ' · ' + str(len(pairs)) + t(' 对', ' pairs') + '</h3>'
        paired += table(['ByteTrack ↓ / SAM →', *directions.values()], [[directions[a], *[counts[a, b] for b in directions]] for a in directions])
        detail = []
        for record, trips, _ in pairs:
            event = record['event']
            page = 'recovery'
            anchor = f'?hrEvent={record["job"]}&hrBox={box}&hrWindow=30#events'
            detail.append([loc(page, anchor, event['name']), f'{event["video_id"]} / {event["gt_id"]} / {event["frame"]}',
                           label(event['new_labels']['A0']), ' / '.join(map(str, trips[0])), label(event['new_labels']['B0']), ' / '.join(map(str, trips[1]))])
        paired += '<details><summary>' + t('逐事件核对两模型的读数', 'Inspect both models at each event') + '</summary>' + table([t('事件视频', 'Event video'), 'Video / GT / t0', 'ByteTrack · t0', 'ByteTrack N/H/R', 'SAM · t0', 'SAM N/H/R'], detail) + '</details>'
    paired += '<p>' + t('两模型在同一事件上的胜负方向有时一致，有时只有一方拉开差距，也有方向相反的例子。这里统计已选事件的配对结果；这些读数不足以判定两个模型的效果在总体上独立。验证集与保留集坐标此前已经看过，新开发视频的短片长又使纠正集中在前几步。', 'At a given event both models can favor the same choice, only one can show a difference, or the directions can oppose. These selected pairs do not establish statistical independence. Validation and evaluation coordinates were previously seen, and short replication clips favor early corrections.') + '</p>'
    examples = []
    for record, trips, signs in direction_rows(manifest, data, 'yolo'):
        e = record['event']
        if (e['video_id'], e['gt_id'], e['frame']) not in {(2895, 2, 11), (2717, 1, 5), (2694, 4, 14), (2718, 1, 14), (2822, 3, 18)}:
            continue
        target = loc('recovery', f'?hrEvent={record["job"]}&hrBox=yolo&hrWindow=30#events',
                     f'{e["video_id"]} / {e["gt_id"]} / {e["frame"]}')
        examples.append([target, label(e['new_labels']['A0']), ' / '.join(map(str, trips[0])), directions[signs[0]],
                         label(e['new_labels']['B0']), ' / '.join(map(str, trips[1])), directions[signs[1]]])
    paired += '<h3>' + t('从五个 YOLO 事件看同向、单方变化和反向', 'Five YOLO cases with matching, one-sided and opposite effects') + '</h3>' + table(
        ['Video / GT / t0', 'ByteTrack · t0', 'ByteTrack N/H/R', 'ByteTrack H/R', 'SAM · t0', 'SAM N/H/R', 'SAM H/R'], examples)
    records = '<p>' + link(PREFIX + '2026-11-29.zip', t('主实验与三项补测 · 完整结果包', 'Main study and three supplements · complete result package')) + ' · ' + link(PREFIX + '2026-11-30.zip', t('开发复验 · 完整结果包', 'Development replication · complete result package')) + '</p><ul>'
    records += ''.join('<li>' + rec(name + ('.txt' if name.endswith(('.csv', '.md')) else ''), name) + '</li>' for name in RECORDS) + '</ul>'
    records += '<details><summary>' + t('16 个新事件的 ByteTrack 关联诊断', 'ByteTrack detection provenance for the 16 new events') + '</summary><p>' + ' · '.join(link(PREFIX + f'hr/{e["job"]}/association-audit.json', e['job']) for e in events) + '</p></details>'
    render(output, language, 'replication', t('事件资格与跨模型对照', 'Event eligibility and cross-model comparison'),
           '<p>' + t('全部基线和纠正事件已统一纳入开发集与全事件查看器。本页解释自然失败的资格筛选，并比较所有事件中两模型的 H/R 胜负方向；下方按来源展开诊断细节。', 'All baselines and correction events are included in the development and all-event explorers. This page explains natural-failure eligibility and compares H/R directions across models for all events, with source-specific diagnostic details below.') + ' ' + loc('replication-baselines', '#coverage', t('查看每组视频的去向', 'Inspect every group')) + '</p>',
           [block('eligibility', t('既有视频中有多少合格的自然失败', 'How many natural failures qualified in existing clips'), funnel_body),
            block('results', t('新开发事件的纠正与历史效应', 'Correction and history effects on new development events'), outcome),
            block('events', t('16 个事件的视频与 8、20、30 步读数', '16 event videos and 8-, 20- and 30-step readouts'), hr_explorer(events, language, 'replication', PREFIX)),
            block('paired', t('同一事件上，两模型是否同向', 'Do the two models favor the same choice at each event?'), paired),
            block('records', t('完整结果与核验记录', 'Result packages and verification records'), records)],
           extra_js=(WEB / 'current-hr.js').read_text(encoding='utf-8'))
