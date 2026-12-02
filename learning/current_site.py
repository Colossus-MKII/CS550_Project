"""Render the existing bilingual site from one verified current release."""
from html import escape
import csv
import json
from pathlib import Path
import re
import shutil

from .baseline_viewer import unified_viewer
from .comparison_chart import baseline_error_chart, tracker_chart
from .call_map import snapshot_catalog, call_map
from .current_release import MARKER, PREFIX, RELEASE, read, write_json
from .navigation import decorate_page
from .replication_site import INDEX as REPLICATION_INDEX, render_replication, review_route
from .pilot_page import review_frame_links
from .study import WEB, link, pick, section


def tr(language):
    return lambda zh, en: pick(language, zh, en)


def href(slug, language, target=""):
    return slug + (".en" if language == "en" else "") + ".html" + target


def script_data(identifier, data):
    return '<script id="' + identifier + '" type="application/json">' + json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c").replace("&", "\\u0026") + '</script>'


def combined_evidence(output, manifest):
    """Combine saved presentation records without rewriting scientific manifests."""
    if not manifest.get('replication'):
        return manifest
    data = read(Path(output) / manifest['replication']['index'])
    from .replication_site import PREFIX as extra_prefix
    videos = [*manifest['viewer']['videos'], *[{**v, 'stage': 'development', 'batch': 'extension', 'asset_prefix': extra_prefix} for v in data['videos']]]
    events = [*manifest['events'], *[{**e, 'stage': 'development', 'asset_prefix': extra_prefix} for e in data['events']]]
    if len({v['id'] for v in videos}) != len(videos) or len({e['job'] for e in events}) != len(events):
        raise ValueError('Overlapping result identities cannot be combined')
    return {**manifest, 'viewer': {'videos': videos}, 'events': events, 'extension': data}


def extension_scores(manifest, language):
    """Keep the saved per-video scores visible without inventing a pooled score."""
    t = tr(language)
    data = manifest.get('extension')
    if not data:
        return ''
    from .replication_site import PREFIX as extra_prefix
    records = []
    for v in data['videos']:
        for method in ('A0', 'B0'):
            s = data['metrics'][str(v['id'])][method]['macro']
            records.append('<tr><td>' + link(href('development', language, f'?video={v["id"]}#viewer'), str(v['id'])) + '</td><td>' + method + '</td>' + ''.join('<td>' + (f'{s[k]*100:.2f}' if k in ('HOTA','IDF1') else str(s[k])) + '</td>' for k in ('HOTA','IDF1','FP','FN','IDSW')) + '</tr>')
    return '<details><summary>' + t(f'开发集 · 新增覆盖样本：{len(data["videos"])} 段视频的逐段评分', f'Development · additional coverage: per-clip scores for {len(data["videos"])} videos') + '</summary><div id="additional-development-scores" class="table-wrap"><table><thead><tr>' + ''.join('<th>' + h + '</th>' for h in (t('视频','Clip'),t('系统','System'),'HOTA','IDF1','FP','FN','IDSW')) + '</tr></thead><tbody>' + ''.join(records) + '</tbody></table></div><p>' + link(href('replication-baselines', language, '#coverage'), t('查看选样、无合格事件与资源退出记录', 'Inspect selection, ineligible cases and resource stops')) + '</p></details>'


def write_display_records(output, manifest):
    """Export all displayed saved records, retaining their individual sources."""
    clips=[]; events=[]
    for v in manifest['viewer']['videos']:
        prefix=v.get('asset_prefix',manifest['prefix'])
        clips.append({'owner':'Yupu','video':v['id'],'split':v['stage'],'batch':v['batch'],'frames':v['frames'],'media':prefix+str(v['id'])+'/comparison.mp4'})
    for e in manifest['events']:
        event=e['event']; prefix=e.get('asset_prefix',manifest['prefix'])
        for box,c in e['conditions'].items():
            for method in ('A','B'):
                for window in ('8','20','30'):
                    scores=[c['checkpoints'][method+'-'+g][window] for g in 'NHR']
                    values=[s['correct_visible_steps'] for s in scores]
                    events.append({'owner':'Yupu','event':event['name'],'job':e['job'],'split':e['stage'],'video':event['video_id'],'GT':event['gt_id'],'t0':event['frame'],'box':box,'model':method,'window':window,
                                   **dict(zip('NHR',values)),**{g+'_visible':s['visible_steps'] for g,s in zip('NHR',scores)},
                                   'H_minus_N':values[1]-values[0],'R_minus_H':values[2]-values[1],'source':prefix+'hr/'+e['job']+'/scores.csv.txt'})
    paths={}
    for key, records in [('baselines',clips),('events',events)]:
        relative='current-results/yupu-'+key+'.csv.txt'; path=Path(output)/relative
        with path.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=list(records[0]));writer.writeheader();writer.writerows(records)
        paths[key]=relative
    return {**paths,'baseline_rows':len(clips),'event_rows':len(events),'box_conditions':sum(len(e['conditions']) for e in manifest['events'])}


def block(key, title, body):
    return key, title, section(key, title, body)


def notice(language, replication=False, owner='Yupu'):
    t = tr(language)
    if owner != 'Yupu':
        return '<p class="notice current-release"><strong>' + (t('三人实验与综合结论', 'Member experiments and synthesis') if owner == 'team' else owner + t(' 的实验记录', ' experiment records')) + '</strong><br>' + t('按成员保留协议、样本与来源；重复视频不累加为独立样本。', 'Protocols, samples and provenance remain member-specific; repeated videos do not add independent samples.') + '</p>'
    if replication:
        return ('<p class="notice current-release" data-release="' + RELEASE + '"><strong>' +
                t('Yupu 实验结果 · 更新至 2026-11-30', 'Yupu experiment results · updated 2026-11-30') + '</strong><br>' +
                t('自动基线、保留／重置实验及 AP 与性能测量统一展示；新增开发视频已纳入。验证与保留坐标此前已见过。', 'Automatic baselines, retain/reset experiments, AP and performance measurements are presented together, including additional development videos. Validation and evaluation coordinates were previously inspected.') +
                ' ' + link(href('index', language, '#review'), t('从头审查全部结果', 'Review all results from the start')) + '</p>')
    return '<p class="notice current-release" data-release="' + RELEASE + '"><strong>' + t('当前结果 · 2026-11-29 · 30 步对齐', 'Current release · 2026-11-29 · aligned 30-step retention') + '</strong><br>' + t('当前实验测量使用新版主实验及独立补测清单。数据审计、教学算例与历史提案另行标注；验证与保留坐标均已见过，本轮属于复分析。', 'Current experimental measurements use the aligned main release and its separate supplement. Data audits, teaching examples and historical proposals are labeled separately. Validation/evaluation coordinates were previously inspected; this release is reanalysis.') + '</p>'


def unmeasured(language,manifest=None):
    t = tr(language)
    if manifest and manifest.get('supplement'):
        return '<p><strong>' + t('三项补测已完成并通过复核。', 'All three supplementary measurements are complete and verified.') + '</strong> ' + t('YOLO 框／mask AP50:95 为 69.89%／59.84%；ByteTrack／SAM 的正式中位速度为 71.92／5.62 导出步/秒。', 'YOLO box/mask AP50:95 is 69.89%/59.84%; formal median ByteTrack/SAM speed is 71.92/5.62 exported steps/s.') + '</p><p>' + link(href('costs',language),t('查看 AP、速度／显存、纠正与重置开销及计时边界', 'Inspect AP, speed/memory, correction/reset cost and timing boundaries')) + '</p><p class="small">' + t('测量来自已见的保留 40 段与原六事件，仅描述本机 RTX 3080。正式在线系统计时、局部缓存纠正计时、旧缓存作业日志采用不同边界，分别报告。', 'Measurements use the previously seen 40 evaluation videos and original six events on this RTX 3080. Formal online system timing, cached local correction timing and cached-job logs have different boundaries and are reported separately.') + '</p>'
    return '<p>' + t('当前未测：独立 YOLO box AP50:95、mask AP50:95，正式端到端 FPS／完整峰值 GPU 显存，单次纠正与重初始化开销。这些项目需另案测量。', 'Not measured: independent YOLO box AP50:95 and mask AP50:95; formal end-to-end FPS and full peak GPU memory; single-correction and reinitialization overhead. These require separate measurements.') + '</p><p class="small">' + t('验收 JSON 的作业耗时复用了检测缓存，显存数值是 PyTorch allocated 峰值；两者仅是本轮运行记录，不能充当上述性能指标。5 fps 仅为浏览速度，导出步没有原视频时间戳。', 'Acceptance JSON records jobs that reused detector caches and peak PyTorch allocated memory. These are run records, not the performance measures above. Video 5 fps is browsing speed; exported steps have no original timestamps.') + '</p>'


def glossary(language):
    t = tr(language)
    items = [
        ('box', t('框：用四个像素坐标圈住目标的矩形，可能含背景。', 'A rectangle around an object, specified by four pixel coordinates; it can include background.')),
        ('mask', t('掩码：每个像素是否属于该实例的二值区域。', 'A binary region specifying which pixels belong to an instance.')),
        ('ID', t('视频内的身份编号；GT ID 与预测 ID 独立编号，编号不变不保证跟对。', 'An identity within a video. GT IDs and prediction IDs are separate; a constant ID need not follow the correct object.')),
        ('GT', t('Ground Truth，人工真实标注，用于离线判错、筛选和评分。', 'Ground truth: human annotations used for offline error diagnosis, selection and scoring.')),
        (t('固定权重', 'Fixed weights'), t('网络参数保持不变；更新卡尔曼状态或视频记忆不是训练。', 'Network parameters remain fixed; updating Kalman state or video memory is not training.')),
        (t('历史状态', 'History state'), t('ByteTrack 的运动估计／关联／生命周期，或 SAM 的目标提示、输出和视觉记忆。A 与 B 不共享内部状态。', 'ByteTrack motion/association/lifecycle state, or SAM target prompts, outputs and visual memory. A and B do not share internal state.')),
    ]
    return '<dl class="release-glossary">' + ''.join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k, v in items) + '</dl>'


def systems(language):
    t = tr(language)
    return '<div class="protocol-grid"><article class="protocol-card system-a"><h3>A0 · YOLO + ByteTrack</h3><p>' + t('每个导出步使用 YOLO 框、分数和 mask。ByteTrack 做运动预测、高分／低分两阶段关联并分配 ID；最终像素 mask 来自 YOLO。低分自主关联仍保留。', 'Every exported step uses YOLO boxes, scores and masks. ByteTrack predicts motion, performs high/low-score association and assigns IDs. Final pixel masks come from YOLO. Autonomous low-score matching remains enabled.') + '</p></article><article class="protocol-card system-b"><h3>B0 · YOLO + SAM 2.1 Tiny</h3><p>' + t('YOLO 在首帧及每 5 个导出步提供框与类别，SAM 从首帧起生成最终 mask，并传播视觉记忆。周期刷新、发现与目标管理均保留。两套系统使用同一份冻结 YOLO 缓存。', 'YOLO supplies boxes and classes at the first frame and every five exported steps. SAM generates final masks from the first frame and propagates visual memory. Periodic refresh, discovery and target management remain enabled. Both systems use the same frozen YOLO cache.') + '</p></article></div><p>' + t('本轮统一 30 步失联时钟，具体失效边界以冻结代码／配置为准。自主检测门槛与 t0 外部纠正门槛不同；不能把 score ≥ 0.25 解释成全程删除 ByteTrack 的低分匹配。', 'This release aligns the 30-step lost-state clock; exact expiry boundaries follow frozen code/configuration. Autonomous detection thresholds differ from the external t0 correction gate. A score ≥ 0.25 correction gate does not remove ByteTrack low-score matching throughout the run.') + '</p>'


def protocol(language):
    t = tr(language)
    steps = [
        (t('完整自动基线 N', 'Complete automatic N'), t('先完整运行 A0/B0，保存每步预测和状态来源。自动推理不读取 GT。', 'Run A0/B0 fully and save predictions and state provenance. Automatic inference does not read GT.')),
        (t('GT 离线复核原坐标', 'Offline GT review'), t('在已确认的原视频／目标／时刻坐标上，重判当前 t0 标签、旧 ID 和状态可用性。读取后续 GT 可见性筛选 30 步窗口。', 'At the confirmed original video/target/time coordinates, reassess current t0 labels, original IDs and usable state. Future GT visibility selects the 30-step window.')),
        (t('重放到纠正前', 'Replay to the fork'), t('从视频开头重放到 t0 前并核对基线前缀。A-H/A-R 复制 A 自己的相同前史；B-H/B-R 复制 B 自己的相同前史。', 'Replay from the video start to before t0 and verify the baseline prefix. A-H/A-R copy the same A history; B-H/B-R copy the same B history.')),
        (t('同框一次纠正', 'One same-box correction'), t('保留原外部 ID。H 保留目标历史，R 清除该目标旧状态并以同一框重建；两组均收到一次纠正。', 'Keep the original external ID. H retains target history; R clears that target’s old state and reinitializes with the same box. Both receive one correction.')),
        (t('后续正常运行', 'Resume normal rules'), t('恢复 ByteTrack 自主关联和 SAM 五步刷新，不追加 GT 纠正。纠正步本身不计分。', 'Resume autonomous ByteTrack association and SAM five-step refresh; add no further GT corrections. Exclude the correction step from scoring.')),
        (t('对照 N/H/R', 'Compare N/H/R'), t('固定原 ID，用 GT 给后续 30 步评分。8/20/30 是同一条预测的读数；复跑不是新增样本。', 'Score the original fixed ID against GT over the next 30 steps. 8/20/30 are readings of one trajectory; repeats add no samples.')),
    ]
    return '<ol class="protocol-flow">' + ''.join(f'<li><article class="protocol-card"><h3>{a}</h3><p>{b}</p></article></li>' for a, b in steps) + '</ol>'


def boxes(language):
    t = tr(language)
    return '<div class="table-wrap"><table><thead><tr><th>' + t('问题', 'Question') + '</th><th>' + t('YOLO 纠正框', 'YOLO corrective box') + '</th><th>' + t('参考框', 'Reference box') + '</th></tr></thead><tbody><tr><th>' + t('坐标从哪里来', 'Coordinates') + '</th><td>' + t('当前 t0 已有缓存检测框；不重新检测。', 'An existing cached detection at t0; no new detection.') + '</td><td>' + t('当前 GT 可见 mask 的外接矩形。', 'Bounding rectangle of the currently visible GT mask.') + '</td></tr><tr><th>' + t('选哪个框', 'Selection') + '</th><td>' + t('同类别、score ≥ 0.25、与 GT 外接框 box IoU ≥ 0.30；优先 box IoU，再 score。', 'Same class, score ≥ 0.25, box IoU ≥ 0.30 with the GT box; rank by box IoU, then score.') + '</td><td>' + t('由该指定 GT 目标构造，单独报告。', 'Constructed for the specified GT target; reported separately.') + '</td></tr><tr><th>' + t('交给哪个旧 ID', 'Target routing') + '</th><td colspan="2">' + t('GT 辅助离线固定目标路由；本实验模拟明确送达指定目标的外部纠正。不是自动判错或自动纠正策略。', 'GT assists offline fixed-target routing. This study simulates an external correction delivered to a specified target; it is not an automatic error-detection/correction policy.') + '</td></tr></tbody></table></div><p>' + t('框不保证无歧义。参考框也不是把 GT mask 直接作为 SAM 输出：SAM 仍从框预测像素。自动基线只在推理后用 GT 诊断／评分；受控 H/R 还在纠正前用 GT 复核事件、选框和路由，必须区分。', 'Boxes can be ambiguous. A reference box does not replace SAM output with a GT mask: SAM still predicts pixels from the box. Automatic baselines use GT only after inference for diagnosis/scoring; controlled H/R also uses GT before correction for event review, box selection and routing.') + '</p>'


def comparisons(language):
    t = tr(language)
    return '<div class="table-wrap"><table><thead><tr><th>' + t('组别', 'Group') + '</th><th>' + t('收到纠正', 'Correction') + '</th><th>' + t('历史', 'History') + '</th></tr></thead><tbody><tr><td>A-N / B-N</td><td>' + t('无，未纠正原生轨迹', 'None; uncorrected native trajectory') + '</td><td>' + t('正常运行', 'Native operation') + '</td></tr><tr><td>A-H / B-H</td><td>' + t('同框一次', 'Same box, once') + '</td><td>' + t('保留', 'Retain') + '</td></tr><tr><td>A-R / B-R</td><td>' + t('同框一次', 'Same box, once') + '</td><td>' + t('重置该目标', 'Reset this target') + '</td></tr></tbody></table></div><p><strong>H − N</strong> ' + t('观察增加纠正后的变化，包含纠正框与失联时钟续期的合计作用；', 'shows the combined change from the corrective box and lost-state-clock renewal; ') + '<strong>R − H</strong> ' + t('看同框重置的增量，正确步数／IoU 为正时重置更好。不能把全部纠正收益归给重置。', 'isolates the increment from reset under the same box. Positive correct-step/IoU differences favor reset. Do not attribute all correction benefits to reset.') + '</p><p>' + t('相同框只强制用于 t0 一次纠正。之后各分支自主关联／刷新，实际目标观测与 SAM 提示可能分叉；30 步 R−H 是包含这些后续变化的闭环效果，不是全程强制相同提示下的直接记忆效应。', 'The same box is forced only for the single t0 correction. Branches then associate/refresh autonomously, so assigned observations and SAM prompts may diverge. The 30-step R−H is a closed-loop effect including those changes, not a direct memory effect with all later prompts forced identical.') + '</p><p>' + t('固定原 ID mask IoU ≥ 0.5 连续 3 步才确认恢复／维持；纠正步排除。此前稳定的事件称维持对照；当前 persistent_failure、transient_failure、maintenance 等标签以新版原生轨迹重新判定，不沿用旧标签。恢复读数不等同于全系统 HOTA。', 'Recovery/maintenance requires mask IoU ≥ 0.5 for the original fixed ID for three consecutive steps, excluding t0. Previously stable events are maintenance controls. Current persistent_failure, transient_failure and maintenance labels are reassessed from this release’s native trajectories. These readouts are not whole-system HOTA.') + '</p>'


def scope(manifest, language):
    t = tr(language)
    total = manifest['verification']['totals']
    stats = manifest['verification']['stages']
    header = [t('范围', 'Scope'), t('基线视频', 'Baseline clips'), t('原坐标', 'Original coordinates'), t('主分支', 'Main branches'), t('重复分支', 'Repeat branches')]
    labels = [('development', t('开发：5 + 32 + 6', 'Development: 5 + 32 + 6'), 43), ('validation', t('验证', 'Validation'), 40), ('evaluation', t('保留：已见坐标复分析', 'Evaluation: seen-coordinate reanalysis'), 40)]
    body = ''.join('<tr>' + ''.join('<td>' + str(v) + '</td>' for v in (label, n, stats[s]['original_coordinates'], stats[s]['main_branches'], stats[s]['repeat_branches'])) + '</tr>' for s, label, n in labels)
    return '<div class="table-wrap"><table><thead><tr>' + ''.join('<th>' + v + '</th>' for v in header) + '</tr></thead><tbody>' + body + '</tbody></table></div><p>' + t(f'共 123 段、246 条基线，{total["baseline_verified_RGB_steps"]:,} 个导出步；37 个原坐标跨 34 段视频，292 主分支，另 24 条重复核验。开发中 1 个坐标仅参考框合格，因此为 49 个框条件而非 50。', f'123 clips, 246 baseline trajectories and {total["baseline_verified_RGB_steps"]:,} exported steps; 37 original coordinates across 34 videos, 292 main branches plus 24 repeat branches. One development coordinate qualifies only for a reference box, giving 49 box conditions rather than 50.') + '</p><p>' + t('同一坐标的两个模型、两种框、H/R 和多个窗口均非独立新样本。每阶段分别报告；不把不同批次的宏平均简单再平均。', 'Models, box sources, H/R branches and multiple windows at the same coordinate are not independent samples. Report stages separately; do not average batch macro scores again.') + '</p>'


def score_table(metrics, language):
    t = tr(language)
    fields = ('HOTA', 'DetA', 'AssA', 'IDF1', 'TP', 'FP', 'FN', 'IDSW')
    records = []
    for method in ('A0', 'B0'):
        m = metrics[method]
        for label, scores in [(t('五类等权宏平均', 'Equal-class macro'), m['macro']), *[(k, v['scores']) for k, v in m['per_class'].items()]]:
            records.append('<tr><th>' + method + '</th><td>' + label + '</td>' + ''.join('<td>' + (f'{scores[f] * 100:.2f}' if f in fields[:4] else str(scores[f])) + '</td>' for f in fields) + '</tr>')
    return '<div class="table-wrap"><table><thead><tr><th>' + t('系统', 'System') + '</th><th>' + t('统计范围', 'Aggregation') + '</th>' + ''.join('<th>' + f + '</th>' for f in fields) + '</tr></thead><tbody>' + ''.join(records) + '</tbody></table></div><p class="small">' + t('HOTA／DetA／AssA／IDF1 以百分数显示；计数沿用保存的评分口径。逐帧 ID 变化标记与正式 IDSW 不同。背景未标注目标可能计入 FP，不能把全部 FP 都叫模型幻觉。', 'HOTA/DetA/AssA/IDF1 are percentages; counts retain the saved evaluator scope. Frame-level ID-change flags differ from official IDSW. Unannotated background objects can contribute FP; FP does not always mean hallucination.') + '</p>'


def aggregate_table(manifest, language):
    t = tr(language)
    groups = {
        'dev5': (t('开发集 · 五类起步样本', 'Development · five-class starting samples'), t('最初用于覆盖人、狗、猫、马、汽车五类的入门样本。', 'The initial samples cover person, dog, cat, horse and car.'), 'results'),
        'candidate': (t('开发集 · 首批事件筛查样本', 'Development · initial event-screening samples'), t('用于寻找合格纠正目标与时刻的候选视频；视频数不等于事件数。', 'Candidate videos screened for eligible correction targets and times; clips are not events.'), 'development'),
        'reserve': (t('开发集 · 备用候选补查', 'Development · reserve-candidate screening'), t('来自事先列出的备用队列，后续用于补查自然失败候选。', 'From the prelisted reserve queue, subsequently screened for natural-failure candidates.'), 'development'),
        'extension': (t('开发集 · 新增覆盖样本', 'Development · additional coverage'), t('后续扩大开发视频覆盖；仅计已完成双模型基线的视频。', 'Broader development coverage; counts only clips with both baselines completed.'), 'development'),
        'validation': (t('验证集 · 全部视频', 'Validation · complete split'), t('冻结验证划分中的完整视频组。', 'The complete frozen validation split.'), 'validation'),
        'evaluation': (t('保留集 · 已见数据复分析', 'Evaluation · seen-data reanalysis'), t('冻结保留划分中的完整视频组；此前已检查过。', 'The complete frozen evaluation split, previously inspected.'), 'evaluation'),
    }
    members = {key: [] for key in groups}
    for video in manifest['viewer']['videos']:
        batch = video['batch']
        key = 'candidate' if batch.startswith('candidate-') else 'reserve' if batch.startswith('reserve-') else batch
        if key in members:
            members[key].append(video)
    development = [key for key in ('dev5', 'candidate', 'reserve', 'extension') if members[key]]
    counts = [len(members[key]) for key in development]
    composition = ' + '.join(str(n) for n in counts) + ' = ' + str(sum(counts))
    body = '<p>' + t('下表是 A0（YOLO + ByteTrack）与 B0（YOLO + SAM）的自动基线成绩，数字表示视频段数。', 'These are automatic baseline scores for A0 (YOLO + ByteTrack) and B0 (YOLO + SAM). Counts refer to video clips.') + '</p>'
    body += '<nav class="baseline-viewer-links" aria-label="' + t('六格视频、曲线与结论入口', 'Six-panel video, curves and interpretation') + '"><strong>' + t('看视频、曲线与对应结论：', 'Inspect video, curves and clip findings: ') + '</strong>' + ' '.join(link(href(page, language, '#viewer'), label) for page, label in [('results', t('五类起步样本', 'Five-class starting samples')), ('development', t('全部开发视频', 'All development clips')), ('validation', t('验证集视频', 'Validation clips')), ('evaluation', t('保留集视频', 'Evaluation clips'))]) + '</nav>'
    body += '<p class="notice"><strong>' + t('开发集视频构成：', 'Development clip coverage: ') + composition + t(' 段。', ' clips.') + '</strong> ' + t('起步样本、首批事件筛查样本、备用候选补查、新增覆盖样本均属于开发集；分组说明取样用途，使用同一套当前实验参数。', 'Starting, initial screening, reserve screening and additional coverage are all development subsets. The groups describe sampling roles and use the same current experimental settings.') + '</p>'
    records = []
    seen = set()
    for r in manifest['baseline_aggregates']:
        key = r['scope']
        name, description, page = groups[key]
        label = ''
        if key not in seen:
            seen.add(key)
            span = sum(row['scope'] == key for row in manifest['baseline_aggregates'])
            label = '<th rowspan="' + str(span) + '">' + link(href(page, language, '#viewer'), name) + '<small class="baseline-scope-note">' + description + '</small></th><td rowspan="' + str(span) + '">' + str(r['videos']) + '</td>'
        records.append('<tr data-score-scope="' + key + '" data-model="' + r['model'] + '">' + label + '<td>' + r['model'] + '</td>' + ''.join('<td>' + (f'{float(r[k]):.2f}' if k in ('HOTA', 'IDF1') else r[k]) + '</td>' for k in ('HOTA', 'IDF1', 'FP', 'FN', 'IDSW')) + '</tr>')
    if members['extension']:
        name, description, _ = groups['extension']
        records.insert(next((i for i, row in enumerate(records) if 'data-score-scope="validation"' in row), len(records)), '<tr data-score-scope="extension"><th>' + name + '<small class="baseline-scope-note">' + description + '</small></th><td>' + str(len(members['extension'])) + '</td><td colspan="6">' + t('已保存每段 A0/B0 评分，', 'Saved A0/B0 scores for each clip; ') + link('#additional-development-scores', t('展开下方逐段成绩', 'expand the per-clip scores below')) + t('；本组未提供与上表同口径的汇总分。', '. This group has no saved aggregate with the same scope as the rows above.') + '</td></tr>')
    body += '<div class="table-wrap"><table class="baseline-score-groups"><thead><tr>' + ''.join('<th>' + s + '</th>' for s in (t('视频组与取样用途', 'Clip group and sampling role'), t('视频段数', 'Clips'), t('系统', 'System'), 'HOTA', 'IDF1', 'FP', 'FN', 'IDSW')) + '</tr></thead><tbody>' + ''.join(records) + '</tbody></table></div>'
    body += '<p class="small">' + t('各组保留已保存的评分汇总口径，不能直接平均表中百分数得到“开发集总分”。A0/B0 每组各一行，表示两套系统使用同一组视频；不会把视频数乘二。H/R 事件数另列。', 'Each group retains its saved aggregation scope. Averaging these percentages does not produce a development-wide score. The A0/B0 rows use the same clips; they do not double the clip count. H/R events are counted separately.') + '</p>'
    body += '<details class="baseline-roster"><summary>' + t('这些开发样本具体是哪几段？查看视频名单与取样背景', 'Which development clips are these? Inspect membership and selection context') + '</summary><p>' + t('这些名称保留最初取样时的用途。备用 6 段是在首批 32 段未找到符合当时规则的 SAM 持续失败事件后，从原先列好的队列补查的；这是选样背景，当前成绩均来自新版统一参数的结果。', 'Names retain the original sampling roles. The six prelisted reserves were screened after the initial 32 clips supplied no SAM persistent-failure event meeting the then-current criteria. This explains selection history; all scores here use the current aligned settings.') + '</p>'
    for key in development:
        name, _, page = groups[key]
        body += '<p data-clip-group="' + key + '"><strong>' + name + ' · ' + str(len(members[key])) + t(' 段', ' clips') + '</strong><br>' + ' · '.join(link(href(page, language, '?video=' + str(v['id']) + '#viewer'), str(v['id'])) for v in members[key]) + '</p>'
    return body + '</details>' + extension_scores(manifest, language)


def baseline(manifest, language, videos, page):
    sub = {**manifest, 'viewer': {'videos': videos}}
    def reviews(video, lang):
        return review_frame_links(video, lang).replace('results' + ('.en' if lang == 'en' else '') + '.html?', href(page, lang) + '?')
    t = tr(language)
    guide = '<p>' + t('先区分漏检、额外预测和身份匹配，再沿冻结源码检查检测缓存、关联、SAM 提示与评分。', 'Distinguish missing/extra predictions and identity matches, then inspect detector caches, association, SAM prompts and scoring in frozen source.') + ' ' + link(href('program', language, '#calls'), t('查看调用关系', 'Inspect call relationships')) + '</p>'
    viewer = unified_viewer(sub, language, reviews, guide) + script_data('pilot-data', {**sub['viewer'], 'prefix': manifest['prefix'], 'language': language, 'fps': 5})
    if manifest.get('id_boxes'):
        selected = {str(v['id']): manifest['id_boxes'][str(v['id'])] for v in videos}
        viewer += '<style>' + (WEB / 'id-labels.css').read_text(encoding='utf-8') + '</style>'
        viewer += script_data('baseline-id-boxes', selected)
        viewer += '<script>' + (WEB / 'id-labels.js').read_text(encoding='utf-8') + '</script>'
    return viewer


def implementation_shortcuts(language):
    t=tr(language)
    entries=[('program','#calls',t('程序调用关系','Program call map')),
             ('program','#parameters',t('实验参数设置','Experiment parameters')),
             ('results','#viewer',t('六格视频、曲线与结论','Six-panel video, curves & findings')),
             ('dataset','#samples',t('数据与 GT 查看','Inspect data and GT'))]
    return '<nav class="implementation-shortcuts" aria-label="'+t('程序与实验工具','Program and experiment tools')+'"><strong>'+t('程序与实验工具 · Yupu','Program and experiment tools · Yupu')+'</strong><div>'+''.join('<a href="'+href(page,language,anchor)+'">'+label+'</a>' for page,anchor,label in entries)+'</div></nav>'


def render(output, language, slug, title, intro, blocks, extra_css='', extra_js='', owner='Yupu'):
    from .team_site import INDEX as TEAM_INDEX, next_study
    t = tr(language)
    template = (WEB / 'study.html').read_text(encoding='utf-8')
    css = ''.join((WEB / name).read_text(encoding='utf-8') for name in ('tutorial.css', 'study.css', 'experiments.css', 'results.css', 'call-map.css', 'current-release.css', 'comparison-chart.css')) + extra_css
    replication = (Path(output) / REPLICATION_INDEX).is_file()
    if owner == 'Yupu' and slug in ('index','yupu','program'):
        intro += implementation_shortcuts(language)
    on_team_route = slug in ('index','yupu','jingdi','christina','conclusions') and (Path(output) / TEAM_INDEX).is_file()
    continuation = next_study(slug, language) if on_team_route and slug != 'conclusions' else ''
    values = {'LANG': 'en' if language == 'en' else 'zh-CN', 'TITLE': title, 'INTRO': intro if on_team_route else notice(language, replication, owner) + intro,
              'HOME': href('index', language), 'CSS': css, 'JS': (WEB / 'study.js').read_text(encoding='utf-8') + extra_js,
              'NAV': link('#start', t('页面概览', 'Page overview')) + ''.join(link('#' + k, label) for k, label, _ in blocks),
              'BODY': ''.join(b for _, _, b in blocks) + continuation, 'OTHER': href(slug, 'zh' if language == 'en' else 'en'),
              'SWITCH': t('English', '中文'), 'BACK': t('项目总览', 'Project overview'), 'MENU': t('本页目录', 'On this page'),
              'THEME': t('主题', 'Theme'), 'SKIP': t('跳到正文', 'Skip to content'), 'TRAIL': t('CS550 · 当前实验', 'CS550 · Current experiment'),
              'FOOT': t('本地 RTX 3080 · 实验数据更新至 2026-11-30', 'Local RTX 3080 · experimental data updated 2026-11-30') if replication else RELEASE + ' · 2026-11-29'}
    if owner != 'Yupu':
        values['TRAIL'] = 'CS550 · ' + (t('三人实验', 'Member studies') if owner == 'team' else owner)
        values['FOOT'] = t('三人来源版本与核验记录见本页链接', 'Source versions and verification records are linked on this page')
    html = re.sub(r'@@([A-Z_]+)@@', lambda m: values[m[1]], template)
    html = decorate_page(html, language, slug, output)
    path = Path(output) / href(slug, language)
    temporary = path.with_suffix('.html.tmp')
    temporary.write_text(html, encoding='utf-8')
    temporary.replace(path)


def hr_explorer(events, language, slug, prefix=PREFIX):
    t = tr(language)
    options = ''
    for stage, label in [('development', t('开发集', 'Development')), ('validation', t('验证集', 'Validation')), ('evaluation', t('保留集复分析', 'Evaluation reanalysis'))]:
        selected = [e for e in events if e.get('stage', 'development') == stage]
        if selected:
            options += '<optgroup label="' + label + ' · ' + str(len(selected)) + '">' + ''.join(f'<option value="{e["job"]}">{escape(e["event"]["name"])} · {e["event"]["video_id"]}/GT{e["event"]["gt_id"]} · t0={e["event"]["frame"]}</option>' for e in selected) + '</optgroup>'
    curves = ''.join('<div><h3>' + method + ' · ' + ('ByteTrack' if method == 'A' else 'SAM') + '</h3><svg class="hr-curve" data-hr-method="' + method + '" viewBox="0 0 640 220" role="img" aria-label="' + t('固定原 ID 的 mask IoU 曲线', 'Original-ID mask IoU curves') + '"><line x1="48" x2="618" y1="103" y2="103" stroke="currentColor" stroke-dasharray="4 4"></line><text x="6" y="108">0.5</text><text x="6" y="33">1.0</text><text x="6" y="183">0.0</text>' + ''.join(f'<path data-hr-group="{method}-{g}" class="hr-line hr-line-{g}" fill="none"></path>' for g in ('N', 'H', 'R')) + '<line class="hr-cursor" x1="48" x2="48" y1="28" y2="178"></line><text x="48" y="210">+1</text><text x="295" y="210">+15</text><text x="590" y="210">+30</text></svg></div>' for method in ('A', 'B'))
    index_rows = []
    for e in events:
        event = e['event']
        for c, data in e['conditions'].items():
            for m in ('A', 'B'):
                values = [data['checkpoints'][m + '-' + g]['30']['correct_visible_steps'] for g in ('N', 'H', 'R')]
                query = f'?hrEvent={e["job"]}&hrBox={c}&hrWindow=30#events'
                index_rows.append('<tr><td>' + link(href(slug, language, query), event['name']) + '</td><td>' + str(event['video_id']) + '/GT' + str(event['gt_id']) + '</td><td>' + m + '</td><td>' + escape(event['new_labels'][m + '0']) + '</td><td>' + c + '</td><td>' + '/'.join(map(str, values)) + '</td><td>' + str(values[1] - values[0]) + '</td><td>' + str(values[2] - values[1]) + '</td></tr>')
    return f'''<p>{t('选择事件和框来源，视频、曲线和读数一起切换。表中的 N 是未纠正基线；视频的四个预测组是 A-H/A-R/B-H/B-R，另含 RGB／GT。', 'Choose an event and box source to switch video, curves and readouts together. N is the uncorrected baseline in the table; video prediction panels are A-H/A-R/B-H/B-R, alongside RGB/GT.')}</p>
<div id="hr-explorer" aria-busy="true"><div class="release-toolbar"><label>{t('事件', 'Event')}<select id="hr-event">{options}</select></label><label>{t('纠正框', 'Corrective box')}<select id="hr-box"><option value="yolo">YOLO</option><option value="reference">{t('GT 参考框', 'GT reference box')}</option></select></label><label>{t('读数窗口（同一轨迹）', 'Readout window (one trajectory)')}<select id="hr-window"><option>8</option><option>20</option><option selected>30</option></select></label></div>
<h3 id="hr-title"></h3><p id="hr-description" class="small"></p><p id="hr-box-description" class="small"></p>
<div class="release-hr-layout"><div class="release-hr-media"><div class="baseline-view-modes"><button type="button" data-hr-mode="playback" aria-pressed="true">{t('整段播放', 'Full video')}</button><button type="button" data-hr-mode="frames" aria-pressed="false">{t('逐帧查看', 'Frame by frame')}</button></div><div class="hr-stage"><video id="hr-video" controls playsinline preload="none"></video><div id="hr-loading" class="hr-loading">{t('正在载入所选事件…', 'Loading the selected event…')}</div></div><div class="baseline-frame-actions"><button id="hr-prev" type="button">{t('上一帧', 'Previous')}</button><button id="hr-next" type="button">{t('下一帧', 'Next')}</button><output id="hr-position" aria-live="polite"></output></div><input id="hr-frame-range" type="range" min="0" max="32" value="0" aria-label="{t('当前事件视频帧', 'Current event video frame')}"><p id="hr-status" class="small" role="status"></p><p class="small">{t('视频从 t0 前最多 2 步开始；视频帧与原导出步编号不同，纠正步 t0 不计分。5 fps 是浏览速度。', 'Video starts up to two steps before t0. Video frame indices differ from exported steps; t0 is not scored. 5 fps is browsing speed.')}</p><a id="hr-source">{t('打开当前事件视频', 'Open selected event video')}</a></div>
<div><p class="hr-legend"><span class="hr-label-N">N</span><span class="hr-label-H">H</span><span class="hr-label-R">R</span> · {t('点击曲线暂停定位', 'Click a curve to pause and seek')}</p>{curves}<div class="table-wrap"><table><thead><tr><th>{t('当前步', 'Current step')}</th><th>mask IoU</th><th>{t('输出', 'Output')}</th></tr></thead><tbody id="hr-step-rows"></tbody></table></div></div></div>
<h3>{t('同一后续窗口的读数', 'Readouts over the same follow-up window')}</h3><div class="table-wrap"><table><thead><tr>{''.join('<th>'+s+'</th>' for s in [t('组', 'Group'),t('正确／可见步', 'Correct/visible steps'),t('平均 IoU', 'Mean IoU'),t('确认偏移', 'Confirmation offset'),t('最长正确串', 'Longest correct streak'),t('复发', 'Relapses')])}</tr></thead><tbody id="hr-score-rows"></tbody></table></div><p id="hr-differences"></p><p id="hr-prompts" class="small"></p><div class="table-wrap"><table><thead><tr><th>{t('前史', 'History')}</th><th>{t('固定预测 ID', 'Fixed prediction ID')}</th><th>{t('锚点步', 'Anchor step')}</th><th>{t('锚点到 t0', 'Anchor to t0')}</th><th>{t('最近观测到 t0', 'Last observation to t0')}</th><th>{t('前史标签（截至 t0−1）', 'Prefix label through t0−1')}</th></tr></thead><tbody id="hr-history-rows"></tbody></table></div>
<p id="hr-records" class="small"></p></div>
<details><summary>{t('展开全部事件的 30 步索引', 'All event 30-step readouts')}</summary><div class="table-wrap"><table><thead><tr>{''.join('<th>'+s+'</th>' for s in [t('事件', 'Event'),'Video/GT',t('模型', 'Model'),t('新版 t0 标签', 'Current t0 label'),t('框', 'Box'),'N/H/R','H−N','R−H'])}</tr></thead><tbody>{''.join(index_rows)}</tbody></table></div></details>
{script_data('current-hr-data', {'events': events, 'language': language, 'prefix': prefix})}'''


def event_findings(events, language):
    t = tr(language)
    counts = {}
    for m in ('A0', 'B0'):
        labels = [e['event']['new_labels'][m] for e in events]
        counts[m] = {label: labels.count(label) for label in sorted(set(labels))}
    records = ''.join('<tr><th>' + m + '</th><td>' + ', '.join(escape(k) + ': ' + str(v) for k, v in labels.items()) + '</td></tr>' for m, labels in counts.items())
    return '<p>' + t('以下按新版未纠正轨迹的 t0 状态分层，不能把所有坐标都称为失败恢复事件。', 'These strata use the current uncorrected trajectory at t0; not every coordinate is a failure-recovery event.') + '</p><div class="table-wrap"><table><thead><tr><th>' + t('系统', 'System') + '</th><th>' + t('当前事件标签与数量', 'Current event labels and counts') + '</th></tr></thead><tbody>' + records + '</tbody></table></div><p>' + t('先按同一模型、事件、框来源读 N/H/R，再讨论条件差异。多个目标／事件可能来自同一视频；两个框来源、多个窗口和重复核验都不能增加独立样本数。', 'Read N/H/R within the same model, event and box source first. Several targets/events may share a video; box sources, windows and repeats do not increase the independent sample count.') + '</p>'


def downloads(manifest, language):
    t = tr(language)
    entries = [('final-verification.json', '总验收', 'Final acceptance'), ('original-gt-verification.json', '原始 GT 复核', 'Original GT verification'), ('baseline-scores.csv', '当前基线成绩', 'Current baseline scores'), ('baseline-by-class.csv', '当前分类别成绩', 'Current per-class scores'), ('baseline-by-video-class.csv', '当前逐视频分类别成绩', 'Current per-video/class scores'), ('hr-pairs.csv', '当前 H/R 配对读数', 'Current H/R paired readouts'), ('hr-video-weighted.csv', '当前按视频加权汇总', 'Current video-weighted readouts'), ('events.csv', '当前事件标签与状态', 'Current event labels/states'), ('repeats.csv', '重复核验索引', 'Repeat verification index')]
    packages = '<p>' + link(href('replication', language, '#records'), t('两批新版结果包与开发复验验收', 'Both aligned result packages and replication verification')) + '</p>' if manifest.get('replication') else ''
    combined=manifest.get('display_downloads')
    current=''
    if combined:
        current='<p>'+link(combined['baselines'],t('Yupu 全部基线视频索引','Yupu complete baseline clip index'))+' · '+link(combined['events'],t('Yupu 全部事件与窗口读数','Yupu complete event/window readouts'))+'</p><p>'+t(f'合并索引包含 {combined["baseline_rows"]} 段基线视频、{len(manifest["events"])} 个事件、{combined["box_conditions"]} 个框条件，共 {combined["event_rows"]} 行读数（每条件 2 模型 × 3 窗口）。每行保留来源；窗口、模型和框来源不增加独立事件数。',f'The combined index contains {combined["baseline_rows"]} baseline clips, {len(manifest["events"])} events and {combined["box_conditions"]} box conditions, with {combined["event_rows"]} rows (two models × three windows per condition). Each row retains its source; windows, models and box sources do not add independent events.')+'</p>'
    return current + packages + '<details><summary>'+t('展开原始来源批次的保存表与验收','Saved source-batch tables and verification')+'</summary><ul>' + ''.join('<li>' + link(PREFIX + 'records/' + f + ('.txt' if f.endswith('.csv') else ''), t(zh, en)) + '</li>' for f, zh, en in entries) + '<li>' + link(MARKER, t('原主实验来源清单与 SHA-256', 'Original main-study provenance and SHA-256')) + '</li></ul><p class="small">' + t('本组原始 H/R 配对表为438行，来自73个框条件；新增开发批次另有192行，已一起纳入上方630行索引。每事件的 scores、frame-curves、checkpoints 和验收记录也可在统一事件查看器打开。','The original H/R source table has 438 rows from 73 box conditions; 192 additional-development rows are included in the combined 630-row index above. The unified event explorer also links each event’s scores, frame-curves, checkpoints and verification.') + '</p></details>'


def limits(language):
    t = tr(language)
    return '<p>' + t('标注用于选定目标、纠正时刻和参考框。此后跟踪器自主运行，比较同一目标保留和重置历史后的表现。', 'Annotations identify the target, correction time and reference box. The tracker then runs autonomously so retention and reset can be compared within each target.') + '</p><p>' + t('Yupu 的验证与留出结果复用已审阅坐标。ByteTrack 重置运动状态，SAM 重置目标视觉历史；各自的 R−H 衡量该系统内重置的效果。', 'Yupu’s validation and held-out results revisit previously inspected coordinates. ByteTrack resets the motion state and SAM resets the target’s visual history. Each R−H measures the effect within its own system.') + '</p><p>' + t('视频 2981 拍摄骑手与马。容量按活跃预测轨迹计数。Christina 的 39 段配对统计与 Yupu 的 40 段留出评分分别报告。', 'Clip 2981 shows a rider and horse. Capacity counts active predicted tracks. Christina’s 39-clip paired statistics and Yupu’s 40-clip held-out scores are reported separately.') + '</p>'


def event_coordinate_summary(manifest, language):
    """Define event locations and show every completed cohort in one table."""
    t = tr(language)
    labels = [('development', t('开发集', 'Development')), ('validation', t('验证集', 'Validation')), ('evaluation', t('保留集（已见数据复分析）', 'Evaluation (seen-data reanalysis)'))]
    records = []
    for stage, label in labels:
        events = [e for e in manifest['events'] if e['stage'] == stage]
        videos = [v for v in manifest['viewer']['videos'] if v['stage'] == stage]
        records.append('<tr><th>' + label + '</th><td>' + str(len(videos)) + '</td><td><strong>' + str(len(events)) + '</strong></td><td>' + str(len({e['event']['video_id'] for e in events})) + '</td></tr>')
    total = len(manifest['events'])
    distinct = len({e['event']['video_id'] for e in manifest['events']})
    body = '<p>' + t(f'全部已完成结果包含 {total} 个干预事件，涉及 {distinct} 段不同视频。先完整运行自动基线，再在选定的视频、目标和时刻做一次纠正，比较 N/H/R。', f'All completed results include {total} intervention events across {distinct} distinct videos. Run full automatic baselines, then compare N/H/R after one correction at a selected video, target and step.') + '</p>'
    headers = [t('集合', 'Split'), t('完整自动基线视频数', 'Full automatic baseline clips'), t('干预事件数', 'Intervention events'), t('事件涉及的视频数', 'Videos containing events')]
    body += '<div class="table-wrap"><table><thead><tr>' + ''.join('<th>' + h + '</th>' for h in headers) + '</tr></thead><tbody>' + ''.join(records) + '</tbody></table></div>'
    body += '<p><strong>' + t('一个事件位置 = 视频编号 + GT 目标编号 + 纠正时刻 t0。', 'One event location = video ID + GT target ID + correction step t0.') + '</strong> ' + t('“原坐标”指此前已确认的这个事件位置；框的像素坐标另行报告。t0 使用从 0 开始的导出帧索引。', 'An original coordinate means a previously confirmed event location; box pixel coordinates are reported separately. t0 is a zero-based exported-frame index.') + '</p>'
    example = next(e for e in manifest['events'] if e['job'] == 'validation-01')
    event = example['event']
    body += '<p>' + t(f'例如：视频 {event["video_id"]} 中的 GT{event["gt_id"]} 目标，在导出帧索引 {event["frame"]} 处接受一次纠正，算 1 个事件。', f'For example, correcting GT{event["gt_id"]} in video {event["video_id"]} at exported-frame index {event["frame"]} counts as one event.') + ' ' + link(href('recovery', language, '?hrEvent=' + example['job'] + '&hrBox=yolo#events'), t('对照这个实际事件', 'Inspect this actual event')) + '</p>'
    body += '<p>' + t('同一视频可包含多个目标或纠正时刻；同一事件下的 A/B 模型、两种框、H/R 和 8/20/30 步读数都不另算新事件。事件包含稳定维持对照，不能全部叫作失败案例。', 'One video can contain multiple targets or correction times. A/B models, box sources, H/R and 8/20/30-step readouts within an event do not create new events. Events include maintenance controls, so not every event is a failure case.') + '</p>'
    if manifest.get('extension'):
        body += '<p class="small">' + t('开发集的 41 个事件由原先 25 个和新增视频中的 16 个组成，已合并在同一个事件选择器。来源记录保留 11 月 29 日和 30 日的批次标识。', 'The 41 development events comprise the original 25 and 16 from additional videos, combined in the same event selector. Source records retain their November 29/30 batch identifiers.') + '</p>'
    return body


def release_scope(manifest, language):
    t = tr(language)
    videos, events = manifest['viewer']['videos'], manifest['events']
    conditions = sum(len(e['conditions']) for e in events)
    repeats = sum(s['repeat_branches'] for s in manifest['verification']['stages'].values())
    rows = []
    for stage, label in [('development', t('开发集', 'Development')), ('validation', t('验证集', 'Validation')), ('evaluation', t('保留集复分析', 'Evaluation reanalysis'))]:
        selected = [e for e in events if e['stage'] == stage]
        counts = [sum(v['stage'] == stage for v in videos), len(selected), sum(len(e['conditions']) for e in selected)]
        counts += [4 * counts[-1], manifest['verification']['stages'][stage]['repeat_branches']]
        rows.append('<tr><th>' + label + '</th>' + ''.join('<td>' + str(n) + '</td>' for n in counts) + '</tr>')
    headers = [t('集合', 'Split'), t('完整基线视频', 'Baseline clips'), t('干预事件', 'Intervention events'), t('框条件', 'Box conditions'), t('H/R 主分支', 'H/R main branches'), t('重复核验分支', 'Repeat branches')]
    body = '<p><strong>' + t(f'{len(videos)} 段视频、{2*len(videos)} 条 A0/B0 自动基线；{len(events)} 个干预事件、{4*conditions} 条 H/R 主分支，另 {repeats} 条重复核验。', f'{len(videos)} clips and {2*len(videos)} A0/B0 baselines; {len(events)} intervention events, {4*conditions} main H/R branches and {repeats} repeats.') + '</strong> ' + t('全部使用已完成的实验结果；30 步是纠正后的观察窗口，8/20/30 步是同一轨迹的读数。', 'All views use completed results. Thirty steps is the post-correction observation window; 8/20/30 are readouts of the same trajectory.') + '</p>'
    body += '<div class="table-wrap"><table><thead><tr>' + ''.join('<th>' + h + '</th>' for h in headers) + '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
    body += '<p>' + t('事件由视频、GT 目标和纠正时刻确定。不同框来源、模型、窗口和复跑均不增加独立事件数。开发、验证、保留的评分按原有统计范围报告。', 'An event specifies a video, GT target and correction step. Box sources, models, windows and repeats do not add independent events. Scores retain their development, validation and evaluation aggregation scopes.') + ' ' + link(href('experiments', language, '#selection'), t('查看事件单位与选样说明', 'See event units and selection')) + '</p>'
    if manifest.get('extension'):
        body += '<details><summary>' + t('数据来源与完成状态', 'Sources and completion status') + '</summary><p>' + t('开发集包括起步 5 段、候选 32 段、补充 6 段和新增 20 段，合计 63 段。新增视频原计划 21 组，其中 2975 因资源上限退出，未计入完整基线；2782 的单独批准资源上限例外保留在记录中。', 'Development includes five starting clips, 32 candidates, six reserves and 20 additional clips, totaling 63. Of 21 additional groups, 2975 stopped at its resource limit and is excluded from completed baselines; the separately approved 2782 resource exception remains documented.') + ' ' + link(href('replication-baselines', language, '#coverage'), t('逐组来源与退出记录', 'Per-group provenance and stops')) + '</p><p class="small">' + t('11 月 29 日主实验及补测、11 月 30 日新增开发视频采用各自保存的来源与验收记录，统一在本网站浏览。验证和保留坐标此前已见过，按复分析报告。', 'Saved provenance and acceptance records distinguish the November 29 main measurements and November 30 additional development videos within this unified site. Previously inspected validation/evaluation coordinates are reported as reanalysis.') + '</p></details>'
    return body


def current_parameters(output,manifest,language):
    t=tr(language);c=manifest['summary']['configuration'];h=read(Path(output)/PREFIX/'hr/development-01/config.json');bt=c['bytetrack']
    entries=[
        ('YOLO',f'imgsz={c["imgsz"]}; conf={c["detector_conf"]}; NMS IoU={c["detector_nms_iou"]}'),
        ('ByteTrack',f'high={bt["track_high_thresh"]}; low={bt["track_low_thresh"]}; new={bt["new_track_thresh"]}; match={bt["match_thresh"]}; fuse_score={bt["fuse_score"]}'),
        (t('失联时钟','Lost-state clock'),f'A={bt["track_buffer"]}; B={c["sam_retention_steps"]} '+t('导出步；关联前检查超时','exported steps; expire before association')),
        ('SAM',f'refresh={c["discovery_interval"]}; prompt_conf={c["sam_prompt_conf"]}; match IoU={c["sam_match_iou"]}; duplicate IoU={c["sam_duplicate_iou"]}'),
        (t('t0 外部纠正门槛','External t0 correction gate'),f'score ≥ {h["correction_box_min_score"]}; box IoU ≥ {h["correction_box_min_iou"]}'),
        (t('后续读数','Follow-up readouts'),f'window={h["window"]}; readouts={h["report_windows"]}; mask IoU ≥ {h["mask_iou_threshold"]}; streak={h["streak_required"]}; skip-refresh={h["sam_skip_next_refresh"]}'),
        (t('固定权重','Fixed weights'),'YOLO11s-seg; SAM 2.1 Hiera Tiny; seed='+str(c['seed'])),
    ]
    body='<div class="table-wrap"><table><thead><tr><th>'+t('组件／用途','Component/purpose')+'</th><th>'+t('已保存的实际设置','Saved actual settings')+'</th></tr></thead><tbody>'+''.join('<tr><th>'+k+'</th><td><code>'+escape(v)+'</code></td></tr>' for k,v in entries)+'</tbody></table></div>'
    body+='<p>'+t('最后一次实际获配观测或纠正后的第 30 步仍可关联，第 31 步开始前超时；不是原视频 30 秒。主实验常规容量为 32 个预测目标槽位，2981 获准使用 64；槽位不是 GT 目标数。SAM 使用 BF16 与 CPU 卸载同步保护。','The 30th step after the last assigned observation/correction remains eligible for association; expiry occurs before step 31. These are exported steps, not 30 original-video seconds. In the main study the normal prediction-slot budget is 32, with the approved 64-slot exception for 2981; slots are not GT object counts. SAM uses BF16 and synchronized CPU offload.')+'</p><p>'+t('主实验复用参数、权重及文件哈希一致的冻结 YOLO 观测缓存，重新运行 30 步生命周期的跟踪／H/R 并评分；不能把这轮缓存作业时间当成在线速度。独立 AP 与正式在线成本使用单独补测，AP conf=0.001、跟踪 conf=0.1、t0 纠正 score≥0.25 是三个用途不同的门槛。','The main study reuses frozen YOLO observations with matching settings, weights and file hashes, reruns tracking/H/R with the 30-step lifecycle and scores saved predictions. Cached-job time is not online throughput. Independent AP and formal online cost use the separate supplement: AP conf=0.001, tracking conf=0.1 and t0 corrective score≥0.25 serve distinct purposes.')+'</p><p>'+link(PREFIX+'batches/dev5/config.json',t('基线配置','Baseline configuration'))+' · '+link(PREFIX+'hr/development-01/config.json',t('H/R 配置','H/R configuration'))+' · '+link('current-results/site-audit.json',t('全站来源与结论核对报告','Site-wide source and conclusion audit'))+'</p>'
    if manifest.get('extension'):
        body=body.replace('2981 获准使用 64','2981 与 2782 分别获准使用 64').replace('the approved 64-slot exception for 2981','the separately approved 64-slot exceptions for 2981 and 2782')
    return body


def current_findings(manifest,language,stage=None):
    t=tr(language);all_events=manifest['events'];selected=[e for e in all_events if not stage or e['stage']==stage]
    if not selected:return ''
    body=(observed_history(manifest,language) if not stage else '')+'<p>'+t('下列读数直接取当前事件的 30 步 checkpoints；按模型、框来源和原 ID 分开。','Readouts below come directly from current 30-step checkpoints, separated by model, box source and original ID.')+'</p>'
    if stage:
        from .matched_results import reset_difference
        body += '<table><caption>'+t('本组事件的 R−H，按视频等权（百分点）','R−H in this cohort, weighted equally by video (percentage points)')+'</caption><thead><tr><th>'+t('纠正框','Correction box')+'</th><th>'+t('事件数','Events')+'</th><th>ByteTrack</th><th>SAM</th></tr></thead><tbody>'
        for box, label in (('yolo','YOLO'),('reference',t('人工参考框','GT reference'))):
            eligible = [e for e in selected if box in e['conditions']]
            if eligible:
                cells = ''.join(f'<td>{reset_difference(eligible,m,box):+.1f}</td>' for m in ('A','B'))
                body += f'<tr><th>{label}</th><td>{len(eligible)}</td>{cells}</tr>'
        body += '</tbody></table><p>'+t('正数表示重置后跟对原 ID 的可见步比例更高，负数表示保留更高。以下单事件展示差值如何产生。','Positive values favor reset and negative values favor retention on original-ID correct-visible-step rate. The individual cases below show where differences arise.')+'</p>'
    cases=[('development-01','B','yolo',t('R 比 H 多正确 22 步；此坐标的当前标签为短暂失败。','R adds 22 correct steps over H; this coordinate is currently transient failure.')),
        ('2717','A','yolo',t('纠正时仍稳定，之后 R 维持而 N/H 退化；同一事件的 SAM 三组均为 30/30/30。','Stable at correction; R maintains tracking while N/H deteriorate. SAM stays at 30/30/30 at this same event.')),
        ('2734','A','yolo',t('持续失败后 H/R 都达到 29 个正确步，本例的纠正收益不能归为重置独有。','After persistent failure, H and R both have 29 correct steps; the correction benefit is not unique to reset.')),
        ('validation-01','B','yolo',t('N、H、R 都维持原 ID 跟对 30 步，H−N 和 R−H 均为零。','N, H and R all maintain the original ID for 30 correct steps. Both paired differences are zero.')),
        ('validation-03','B','yolo',t('R 增加 3 个正确步，不等于 N 完全没有自然恢复。','R adds three correct steps; N also recovers natively.')),
        ('validation-04','B','yolo',t('R 正确步为零；本轮指定原 ID 的目标在 30 步窗内未超时退场，不能沿用旧 TTL 解释。','R has zero correct steps; the designated original-ID target does not time out in this 30-step window, so the old TTL explanation does not apply.')),
        ('validation-04','B','reference',t('同一事件换作已存在的参考框条件，三个分支都维持。','All three maintain tracking in this event’s existing reference-box condition.')),
        ('evaluation-01','A','yolo',t('仅一个持续失败视频上的结果；两个框来源不能算两个独立样本。','One persistent-failure video; the two box sources are not independent samples.')),
        ('evaluation-02','A','yolo',t('当前属于维持对照，重置使后续正确步减少。','This is a maintenance control; reset reduces subsequent correct steps.')),
        ('evaluation-02','A','reference',t('同一维持对照对纠正框来源敏感。','The same maintenance control is sensitive to the corrective-box source.'))]
    records=[]
    for job,method,box,meaning in cases:
        e=next((e for e in selected if e['job']==job),None)
        if not e:continue
        c=e['conditions'][box];values=[c['checkpoints'][method+'-'+g]['30']['correct_visible_steps'] for g in 'NHR'];slug='recovery' if e['stage']=='development' else e['stage']
        target=href(slug,language,f'?hrEvent={job}&hrBox={box}&hrWindow=30#events')
        records.append('<tr><td>'+link(target,e['event']['name'])+'</td><td>'+method+' / '+box+'</td><td>'+'/'.join(map(str,values))+'</td><td>'+meaning+'</td></tr>')
    if records:body+='<div class="table-wrap"><table><thead><tr><th>'+t('当前事件','Current event')+'</th><th>'+t('模型／框','Model/box')+'</th><th>N/H/R</th><th>'+t('结论范围','Interpretation scope')+'</th></tr></thead><tbody>'+''.join(records)+'</tbody></table></div>'
    fork_rows=[]
    for s in ('development','validation','evaluation'):
        events=[e for e in selected if e['stage']==s]
        if not events:continue
        pairs=[c for e in events for c in e['conditions'].values()]
        forks=sum(c['first_different_target_prompt_offset'] is not None for c in pairs)
        persistent=sum(e['event']['new_labels']['B0']=='persistent_failure' for e in events)
        fork_rows.append('<tr><td>'+s+'</td><td>'+str(forks)+' / '+str(len(pairs))+'</td><td>'+str(persistent)+'</td></tr>')
    body+='<div class="table-wrap"><table><thead><tr><th>'+t('阶段','Stage')+'</th><th>'+t('SAM 后续提示分叉／配对','SAM prompt-divergent/all pairs')+'</th><th>'+t('SAM 持续失败坐标','Persistent SAM failure coordinates')+'</th></tr></thead><tbody>'+''.join(fork_rows)+'</tbody></table></div><p>'+t('R−H 是包括后续自主关联／提示刷新的闭环效果，不能都解释成全程同提示下旧记忆的直接作用。保留集没有合格 SAM 持续失败坐标，其记录只能支持相应维持条件的观察。开发 E09／E13 的后续可见步分别为 27／29，正确比例使用实际可见步作分母，不统一强写 30。','R−H is a closed-loop effect including subsequent autonomous association/prompt refresh, not necessarily a direct old-memory effect under identical prompts throughout. Evaluation has no eligible persistent SAM failure coordinate, so its records describe the observed maintenance conditions. Development E09/E13 have 27/29 visible follow-up steps; fractions use actual visible-step denominators.')+'</p>'
    return body


def supplement_blocks(manifest,language):
    from statistics import median
    t=tr(language); supplement=manifest['supplement'];data=supplement['data'];prefix=supplement['prefix']
    def table(head,records):
        return '<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+escape(str(s))+'</th>' for s in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+escape(str(s))+'</td>' for s in r)+'</tr>' for r in records)+'</tbody></table></div>'
    ap=data['ap']['metrics']
    ap_table=table([t('独立 YOLO 指标','Independent YOLO metric'),'AP50:95 (%)','AP50 (%)','AP75 (%)'],[[name,*[f'{ap[key][k]*100:.2f}' for k in ('AP','AP50','AP75')]] for key,name in [('bbox',t('框','Box')),('segm','Mask')]])
    ap_table+=table([t('类别','Class'),'Box AP50:95 (%)','Mask AP50:95 (%)'],[[c,f'{ap["bbox"]["per_class_AP"][c]*100:.2f}',f'{ap["segm"]["per_class_AP"][c]*100:.2f}'] for c in ap['bbox']['per_class_AP']])
    ap_table+='<p>'+t('40 段、1,425 个 PNG 导出步，2,940 个可见实例步及 45 张无目标图像。AP 专用推理采用 FP32、单帧、imgsz 640、conf 0.001、NMS IoU 0.7，最多 300 个输出；跟踪观测继续使用 conf 0.1。官方 COCOeval 主指标采用十个 IoU 阈值、101 个召回采样点、全部面积、maxDets 100。','40 clips, 1,425 exported PNG steps, 2,940 visible instance-steps and 45 negative images. Dedicated AP inference uses FP32, batch 1, imgsz 640, conf 0.001, NMS IoU 0.7 and up to 300 detections; tracking observations retain conf 0.1. Official COCOeval uses ten IoU thresholds, 101 recall samples, all areas and maxDets 100.')+'</p><p>'+t('这是独立逐帧 YOLO 的检测／分割 AP，不是完整 ByteTrack 或 SAM 跟踪系统的 HOTA，也不是视频级官方 VIS AP。','This is independent framewise YOLO detection/segmentation AP, not ByteTrack/SAM tracking HOTA or official video-level VIS AP.')+'</p><figure><img src="'+prefix+'ap/pr-curves.png" width="1500" height="700" style="width:100%;height:auto" alt="'+t('YOLO 框与 mask 的已保存精确率–召回率曲线','Saved YOLO box and mask precision–recall curves')+'"><figcaption>'+t('保存的 PR 曲线，具体 IoU／类别见图例；数值可下载复查。','Saved PR curves; see legends for IoU/class. Numerical values are downloadable.')+'</figcaption></figure>'
    performance=[]
    for method,name in [('A0','ByteTrack'),('B0','SAM')]:
        p=data['performance'][method];passes=sorted([r for r in data['formal_passes'] if r['system']==method],key=lambda r:r['rep'])
        performance.append([method+' / '+name,*[f'{r["fps"]:.2f}' for r in passes],f'{p["median_fps"]:.2f}',p['calls_per_pass'],f'{p["max_peak_allocated_mib"]:.1f}',f'{p["max_peak_reserved_mib"]:.1f}'])
    charts = []
    for key, caption, unit, interval, precision in (
        ('median_fps', t('处理速度 · 导出步/秒，越高越快', 'Throughput · exported steps/s, higher is faster'), t('导出步/秒', 'Exported steps/s'), 20, 2),
        ('max_peak_allocated_mib', t('PyTorch 已分配显存峰值 · MiB，越低越省显存', 'Peak PyTorch allocated memory · MiB, lower uses less memory'), 'MiB', 250, 1),
    ):
        pair = [data['performance'][model][key] for model in ('A0', 'B0')]
        charts.append(tracker_chart(language, caption, [('', pair)], group_header=None, axis_label=unit,
                                    interval=interval, precision=precision))
    speed = '<p>' + t('RTX 3080 上，两套系统各跑同样的 40 段留出视频三遍，每遍 1,425 个导出步。速度取三遍的中位数，已分配显存取三遍中的最高峰值。',
                      'Both systems ran three passes over the same 40 held-out clips on the RTX 3080, with 1,425 exported steps per pass. The charts show median throughput and the highest allocated-memory peak across the three passes.') + '</p>'
    speed += '<div class="cost-charts">' + ''.join(charts) + '</div>'
    speed += table([t('系统','System'),'Pass 1','Pass 2','Pass 3',t('中位导出步/秒','Median steps/s'),t('YOLO 调用/遍','YOLO calls/pass'),'allocated MiB','reserved MiB'],performance)
    speed+='<p>'+t('两套系统均先预热／等价重放，再各测三遍，每遍 40 段／1,425 步。逐遍用 1,425 除以同步逐视频耗时之和，再取三遍中位。包含 PNG 解码、原生初始化／预处理、在线 YOLO、关联或 SAM 传播、mask 和 ID 后处理；排除模型载入、GT、评分、核验、渲染和写盘。A 每步在线检测，B 保留五步原生周期；正式系统计时不复用检测缓存。','Both systems undergo warmup/equivalence replay, then three formal passes of 40 clips/1,425 steps. Each pass divides 1,425 by summed synchronized video time; report the median of three passes. Timing includes PNG decoding, native initialization/preprocessing, online YOLO, association or SAM propagation, and mask/ID postprocessing. Model loading, GT, scoring, verification, rendering and serialization are excluded. A detects every step and B keeps its native five-step schedule; formal system timing does not reuse detector caches.')+'</p><p>'+t('峰值列取三遍正式峰值中的最大值，属于 PyTorch allocated／reserved，不是整张显卡的总占用。SAM 使用 BF16 与 CPU 卸载同步保护；2981 保留原 64 目标容量。RTX 3080 同时承担 Windows 桌面显示。导出步/秒不能换算成原视频实时率；5 fps 播放速度也不是推理 FPS。','Peak columns are the maximum of three formal pass peaks, measured as PyTorch allocated/reserved rather than total GPU usage. SAM uses BF16 and synchronized CPU offload, retaining video 2981’s existing 64-target capacity. This RTX 3080 also drives the Windows desktop. Exported steps/s is not original-video real-time throughput, and 5 fps playback is not inference FPS.')+'</p>'
    timing=table([t('分支','Branch'),t('指定纠正操作 ms','Specified correction ms'),t('整个 t0 步 ms','Whole t0 step ms'),t('首个后续步 ms','First follow-up step ms')],[[g,*[f'{values[k]:.3f}' for k in ('correction_ms','t0_step_ms','next_step_ms')]] for g,values in data['correction_milliseconds'].items()])
    timing+='<p>'+t('保留六个原事件 × 两种框 × 四组＝48 条件。各条件一次预热、三次正式测量，共 144 次正式操作。先对每条件三次取中位，再对每组 12 个条件中位数取中位；不是把所有操作混在一起算一次均值。每次从相同前史重新克隆。','Six original evaluation events × two box sources × four groups = 48 conditions. Each has one warmup and three formal measurements, totaling 144 formal operations. Take each condition’s median of three, then the median of the 12 condition medians per group. Each operation starts from a fresh clone of the same history.')+'</p><p>'+t('ByteTrack 的指定操作从纠正框转换成测量值开始，含 KF 更新／初始化、生命周期及原 ID 重新挂接，用 CPU 墙钟。SAM 从纠正或清理目标历史开始，含该步共同提交的原生提示与记忆预处理，用 GPU 同步墙钟。整个 t0 步还含正常跟踪工作；首个后续步另计。此局部计时使用缓存检测，前史、克隆、GT、构造框、证据哈希和核验在计时外。','The specified ByteTrack operation starts at corrective-box conversion and includes KF update/initialization, lifecycle records and original-ID reattachment, using CPU wall time. SAM starts before correction/target-history clearing and includes co-scheduled native prompts and memory preflight, using GPU-synchronized wall time. Whole t0 timing additionally includes native tracking; the first following step is timed separately. These local measurements use cached detections and exclude prefix replay, cloning, GT, box construction, evidence hashing and verification.')+'</p>'
    timing+=table([t('模型','Model'),t('配对数','Pairs'),t('指定操作 R−H ms','Specified operation R−H ms'),t('首后续步 R−H ms','First following step R−H ms')],[[m,12,f'{median(r["R_minus_H_correction_ms"] for r in data["paired_costs"] if r["model"]==m):.3f}',f'{median(r["R_minus_H_next_step_ms"] for r in data["paired_costs"] if r["model"]==m):.3f}'] for m in ('A','B')])
    timing+='<p>'+t('配对差先在同一事件／同一框来源中计算 R 中位数−H 中位数，再对 12 对取中位。耗时差为正表示重置更慢；与正确步数／IoU 的正差含义不同。六个已见事件、本机三次读数不能证明通用成本或策略优劣。','Paired differences subtract H from R within the same event/box source, then take the median of 12 pairs. A positive time difference means reset is slower, unlike positive correct-step/IoU differences. Six seen events and three local readings per condition do not establish universal cost or policy superiority.')+'</p>'
    detail=table(['Event','Video','Box','Group','Correction ms','t0 ms','t0+1 ms'],[[r['event'],r['video'],r['box'],r['group'],*[f'{r[k]:.3f}' for k in ('correction_ms','t0_step_ms','next_step_ms')]] for r in data['correction_conditions']])
    timing+='<details><summary>'+t('48 个条件中位数','48 condition medians')+'</summary>'+detail+'</details>'
    sources='<ul>'+''.join('<li>'+link(prefix+name+('.txt' if name.endswith(('.csv','.md')) else ''),label)+'</li>' for name,label in [('website-data.json',t('网站权威数据','Authoritative website data')),('verification.json',t('补测总验收与 SHA-256','Supplement acceptance and SHA-256')),('SUPPLEMENT_RESULTS_ZH.md',t('中文测量口径与原始链接','Chinese measurement notes and original links')),('ap/results.json','AP results.json'),('ap/pr-curves.csv','PR curve values'),('system-cost/results.json','System results.json'),('system-cost/per-video.csv','System per-video.csv'),('system-cost/equivalence.json',t('在线轨迹等价核验','Online trajectory equivalence')),('correction-cost/results.json','Correction results.json'),('correction-cost/raw.csv',t('192 条操作（含预热）','192 operations including warmup')),('correction-cost/condition-medians.csv','48 condition medians'),('correction-cost/paired-costs.csv','24 paired differences')])+'</ul>'
    return [block('ap',t('独立 YOLO 框与 mask AP','Independent YOLO box and mask AP'),ap_table),block('system-cost',t('正式端到端速度与显存','Formal end-to-end speed and GPU memory'),speed),block('correction-cost',t('一次纠正、整步与后续步开销','Correction, whole-step and following-step cost'),timing),block('sources',t('补测来源与核验','Supplement sources and verification'),sources)]


def page_cards(language, manifest=None):
    t = tr(language)
    n = sum(v['stage'] == 'development' for v in manifest['viewer']['videos']) if manifest else 43
    events = sum(e['stage'] == 'development' for e in manifest['events']) if manifest else 25
    entries = [
        ('experiments', '先读实验怎么做', 'Understand the experiment', '先弄清 A0/B0、GT 用途、一次纠正与 N/H/R，再看结果。', 'First understand A0/B0, GT roles, one correction and N/H/R, then read the results.'),
        ('results', '再看 5 段起步基线', 'Explore the five-clip baselines', '选一段，把视频、当前帧、错误与曲线对起来，学会读自动基线。', 'Select one clip and connect its video, current frame, errors and curve to learn how to read a baseline.'),
        ('development', f'开发集 {n} 段', f'{n} development clips', f'在同一选择器查看全部开发视频及 {events} 个事件的 N/H/R。', f'Inspect all development clips and {events} N/H/R events in one explorer.'),
        ('validation', '验证 40 段', '40 validation clips', '按相同读法查看完整系统与 6 个坐标的 N/H/R。', 'Use the same approach for whole-system scores and six-coordinate N/H/R.'),
        ('evaluation', '保留 40 段复分析', '40-clip evaluation reanalysis', '最后看已见坐标的复分析；与开发、验证分别报告。', 'Finish with reanalysis of previously seen evaluation coordinates, reported separately.'),
    ]
    cards = ''.join('<li><a href="' + href(slug, language) + '"><span class="reading-step">' + t(f'第 {i} 步', f'Step {i}') + '</span><strong>' + t(z, e) + '</strong><span class="reading-detail">' + t(zd, ed) + '</span></a></li>' for i, (slug, z, e, zd, ed) in enumerate(entries, 1))
    return ('<p class="reading-intro">' + t('第一次看，先读第 1 步的方法，再用第 2 步的五段视频练习读结果。第 3–5 步再展开各批实验；已熟悉方法可直接选对应批次。', 'On your first visit, read the method in step 1, then practice reading results with the five clips in step 2. Steps 3–5 cover the larger batches; returning readers can open a batch directly.') + '</p><ol class="release-reading-route">' + cards + '</ol><div class="reading-reference"><strong>' + t('查实现时再看', 'Implementation reference') + '</strong><p>' + link(href('program', language), t('从调用关系查实现', 'Trace program calls')) + ' · ' + t('需要核对源码、参数或运行记录时，随时打开。', 'Open whenever you need to check source code, parameters or run records.') + '</p></div>')


def observed_history(manifest, language):
    if 'matched_results' not in manifest:
        return ''
    t = tr(language)
    return '<p>' + t('在 Jingdi 与 Yupu 完全相同的 16 个开发事件里，用 YOLO 框纠正后，保留历史使 ByteTrack 的平均可见步正确率在两组都高 4.2 个百分点，SAM 在两组分别高 11.7 和 12.7 个百分点。各视频等权。', 'On the same 16 development events, retaining history after a YOLO correction raises the average correct-visible-step rate by 4.2 points for ByteTrack in both studies and by 11.7 and 12.7 points for SAM in Jingdi’s and Yupu’s studies respectively. Each video has equal weight.') + ' ' + link(href('conclusions',language,'#history'),t('查看两种框来源与扩大样本后的结果','Compare both box sources and the expanded cohort')) + '</p>'


def write_handbook(output, manifest, language):
    """Keep established metric labs and read progress; replace empirical lessons."""
    t = tr(language)
    template = (WEB / ('tutorial.en.html' if language == 'en' else 'tutorial.html')).read_text(encoding='utf-8')
    def replace_chapter(key, body):
        nonlocal template
        pattern = r'<section id="' + re.escape(key) + r'".*?(?=\n<section id=|\n</main>)'
        template, count = re.subn(pattern, lambda _: body + '\n', template, count=1, flags=re.S)
        if count != 1:
            raise ValueError('Missing teaching chapter: ' + key)
    def chapter(key, title, content, complete=False):
        if complete:
            content += f'<button class="complete" data-complete="{key}" aria-pressed="false">{t("标记已读", "Mark as read")}</button>'
        return section(key, title, content)
    replace_chapter('overview', chapter('overview', t('目标检测、分割与跟踪', 'Detection, segmentation and tracking'), notice(language, bool(manifest.get('replication'))) + '<p class="lead">' + t('从模型职责读到完整基线，再理解外部纠正后的历史保留／重置。当前实测示例统一使用 2026-11-29 版本；指标交互实验仍是明确标注的合成例子。', 'Follow model roles into full baselines, then study retention/reset after an external correction. Empirical illustrations use the 2026-11-29 release; interactive metric labs remain explicitly synthetic.') + '</p><p>' + link('#chapter-1', t('从 YOLO 开始', 'Start with YOLO')) + ' · ' + link('#evidence', t('看当前基线视频与帧', 'Inspect current baseline video/frames')) + ' · ' + link(href('experiments', language), t('阅读受控实验流程', 'Read the controlled protocol')) + '</p>' + glossary(language) + systems(language)))
    lessons = {
        'chapter-1': (t('1. YOLO：目标检测', '1. YOLO: object detection'), '<p>' + t('固定的 yolo11s-seg.pt 对每张 RGB 图像预测类别、矩形框、检测分数和实例 mask。检测不是运动检测，静止目标也可以被识别。Ultralytics 是调用模型的库，PyTorch 是张量和神经网络运行环境；包版本不等于模型代数。', 'The fixed yolo11s-seg.pt predicts classes, rectangles, detection scores and instance masks for each RGB image. Detection is not motion detection: stationary objects can be recognized. Ultralytics provides the model interface; PyTorch runs tensors/neural networks. Package versions differ from model generations.') + '</p><p>' + t('图像按模型需要缩放、填充和归一化后进入网络，预测经类别／分数过滤与 NMS 后保存。同一个冻结检测缓存同时供应 A0 和 B0；本轮复用了该缓存，没有把缓存读取耗时当成检测速度。', 'Images are resized, padded and normalized for the network; predictions are class/score-filtered and processed by NMS. One frozen detector cache supplies A0 and B0. This release reused that cache, so cache-reading job times are not detection speeds.') + '</p><p>' + t('dog · 0.73 · [x1,y1,x2,y2] 表示类别、分数和像素坐标，不表示 73% 像素正确，也不证明是上一帧那只狗。框位置、mask 边界与身份正确性需要分别检查。', 'dog · 0.73 · [x1,y1,x2,y2] gives class, score and pixel coordinates. It does not mean 73% of pixels are correct or establish identity across frames. Inspect boxes, mask boundaries and identity separately.') + '</p>'),
        'chapter-2': (t('2. YOLO：实例分割', '2. YOLO: instance segmentation'), '<p>' + t('每个实例的 mask 是一张二值像素图。模型组合图像特征中的共享 mask 原型和实例系数，处理尺寸与裁剪后得到该实例区域；不是把矩形填满。显示颜色只用于区别实例。', 'Each instance mask is a binary pixel image. The model combines shared image-dependent mask prototypes with instance coefficients, then resizes/crops the result; it does not simply fill a rectangle. Display colors distinguish instances.') + '</p><p>' + t('同一帧中第 i 个框与第 i 张 mask 对应，数组下标不是跨帧 ID。A0 的最终 mask 沿用 YOLO；ByteTrack 只负责运动预测和关联。面积是前景像素数，必须与 GT 比较才知道边界对不对。', 'Within one frame the ith box corresponds to the ith mask; the array index is not a cross-frame ID. A0 retains YOLO masks; ByteTrack handles motion prediction and association. Area counts foreground pixels, and GT is needed to assess boundary accuracy.') + '</p>'),
        'chapter-3': (t('3. ByteTrack：维持身份', '3. ByteTrack: maintaining identity'), '<p>' + t('每条轨迹保存卡尔曼运动估计和不确定性，用预测位置与新检测计算匹配代价，再做全局一对一关联。先匹配高分框，再用合格低分框接续尚未匹配的活动轨迹。卡尔曼预测本身不决定哪个框属于谁。', 'Each track stores Kalman motion estimates and uncertainty. Predicted positions and new detections define costs for global one-to-one association. High-score matching is followed by eligible low-score matching for unmatched active tracks. Kalman prediction alone does not assign detections.') + '</p><p>' + t('短暂失联先保留状态，超过期限删除。本轮保留时钟对齐到 30 个导出步，具体边界见冻结代码。新编号可能来自超时、关联竞争或新建轨迹，不能仅凭换号断言运动预测错误。当前没有外观 ReID 网络，也没有“扔球—追球—返回”的事件推理。', 'Lost state is retained temporarily and deleted after expiry. This release aligns retention to 30 exported steps, with exact boundaries in frozen code. A new ID may result from expiry, association competition or a new track; ID changes alone do not diagnose motion failure. No appearance ReID network or throw–chase–return event reasoning is implemented.') + '</p><p>' + t('H 用新框更新原运动历史；R 以同框重建指定目标状态。自主低分关联仍保留，而外部 t0 纠正要求 score ≥ 0.25。两种门槛用途不同。', 'H updates the original motion history with a new box; R rebuilds the selected target from that same box. Autonomous low-score association remains active, while an external t0 correction requires score ≥ 0.25. These thresholds serve different roles.') + '</p>'),
        'chapter-4': (t('4. SAM 2.1：提示与视觉记忆', '4. SAM 2.1: prompts and visual memory'), '<p>' + t('SAM 2.1 Hiera Tiny 用当前图像特征、空间提示和目标相关视觉记忆生成 mask。框指定“分割这里的对象”，不直接给出类别；本项目类别来自 YOLO。首帧和刷新帧的最终 mask 也由 SAM 生成。', 'SAM 2.1 Hiera Tiny combines current image features, spatial prompts and object-related visual memory to generate masks. A box specifies an object to segment, not a semantic class; classes come from YOLO here. SAM generates final masks on first and refresh frames too.') + '</p><p>' + t('教学视频使用正式 B0，每 5 个导出步用 YOLO 框发现或刷新目标。评估身份时，同时检查槽位编号和掩码是否仍覆盖原目标。', 'Teaching videos use the evaluated B0 with YOLO discovery and refresh every five exported steps. Check both the slot ID and whether its mask still covers the original target.') + '</p><p>' + t('H 保留该目标提示、输出和视觉历史再加一次新框；R 清理该目标旧状态后以同一框重建。其他目标与冻结权重不因此重新训练。之后仍执行正常五步刷新，不能把刷新后的自然变化都解释成历史重置收益。', 'H retains the target’s prompts, outputs and visual history while adding one box. R clears its old state and reinitializes from the same box. This does not retrain other targets or frozen weights. Normal five-step refresh continues, so later native changes cannot all be attributed to reset.') + '</p>'),
    }
    for key, (title, text) in lessons.items():
        text += '<p>' + link('#evidence', t('用当前视频、曲线和逐帧诊断对照', 'Compare current video, curves and frame diagnostics')) + ' · ' + link(href('program', language, '#calls'), t('查实际冻结源码调用', 'Inspect frozen source calls')) + ' · ' + link(href('math', language), t('展开数学与实现', 'Explore mathematics and implementation')) + '</p>'
        replace_chapter(key, chapter(key, title, text, True))
    replace_chapter('chapter-7', chapter('chapter-7', t('7. 从自动基线到外部纠正', '7. From automatic baselines to external correction'), '<p>' + t('先完整自动运行，再用 GT 离线检查。这里研究一次送达指定旧 ID 的外部纠正，尚无自动判错／自动纠正策略。', 'Run automatic baselines first, then inspect them offline with GT. We study one external correction routed to a specified original ID; no automatic error-detection/correction policy is implemented.') + '</p>' + protocol(language) + comparisons(language) + observed_history(manifest, language) + release_scope(manifest, language) + unmeasured(language,manifest), True))
    selected = [v for v in manifest['viewer']['videos'] if v['batch'] == 'dev5']
    replace_chapter('evidence', chapter('evidence', t('当前基线：视频、帧与错误', 'Current baselines: video, frames and errors'), '<span id="viewer"></span>' + baseline(manifest, language, selected, 'handbook')))
    replace_chapter('run-record', chapter('run-record', t('当前来源与运行记录', 'Current sources and run records'), downloads(manifest, language) + unmeasured(language,manifest) + '<p>' + link(href('program', language, '#calls'), t('当前冻结源码调用图', 'Current frozen-source call map')) + '</p>'))
    from .proposal import prepare_proposals
    proposal = prepare_proposals(output)[language]
    values = {'CSS': ''.join((WEB / name).read_text(encoding='utf-8') for name in ('tutorial.css','study.css','experiments.css','results.css','current-release.css')),
              'JS': (WEB / 'tutorial.js').read_text(encoding='utf-8').replace("document.querySelectorAll('video')", "document.querySelectorAll('video:not(#baseline-video)')") + (WEB / 'results.js').read_text(encoding='utf-8'),
              'DATA': json.dumps({'fps':5,'frames':[],'yolo':[],'sam':[],'run':RELEASE,'totalFrames':30,'language':language}),
              'PROPOSAL_BODY': proposal['html'], 'PROPOSAL_PDF': proposal['pdf'], 'PROPOSAL_SOURCE': proposal['source'], 'PROPOSAL_SOURCE_NAME': proposal['source_name'], 'PROPOSAL_HASH': proposal['hash'], 'GENERATED':'2026-11-29',
              'LATEX_BYTES':str(proposal['latex_bytes']), 'TEMPLATE_BYTES':str(proposal['template_bytes']), 'TEX_BYTES':str(proposal['tex_bytes']), 'SHORT_PDF':proposal['short_pdf'], 'SHORT_SOURCE':proposal['short_source'], 'SHORT_PDF_BYTES':str(proposal['short_pdf_bytes']), 'SHORT_LATEX_BYTES':str(proposal['short_latex_bytes']), 'SHORT_TEX_BYTES':str(proposal['short_tex_bytes'])}
    template = re.sub(r'@@([A-Z_]+)@@', lambda m: values[m[1]], template)
    template = template.replace('href="index.en.html"','href="handbook.en.html"').replace('href="index.html"','href="handbook.html"')
    template = template.replace('播放器的 30 FPS 更不等于模型推理 30 FPS', '播放器的 5 fps 更不等于模型推理 5 FPS').replace('A player showing 30 FPS does not mean the model infers at 30 FPS', 'A player showing 5 fps does not mean the model infers at 5 FPS')
    template = template.replace('当前日志是冷启动诊断，不是正式性能排名', '主实验记录复用检测缓存的作业耗时与 PyTorch allocated 峰值；正式在线系统计时与纠正开销已另行补测，见 AP 与性能成本页').replace('Current logs are cold-start diagnostics, not a formal speed ranking.', 'Main-run records are cached-job durations and PyTorch allocated peaks. Separate formal online system and correction measurements are available on the AP and performance-cost page.')
    template = decorate_page(template, language, 'handbook', output)
    template = template.replace('教学版只演示首帧提示；真实 B0 还包含周期性 YOLO 框刷新和目标管理。','本页当前实测使用正式 B0，包含五步 YOLO 框刷新和目标管理。').replace('The lesson demonstrates first-frame prompts; real B0 also refreshes YOLO box prompts periodically and manages targets.', 'Current empirical lessons use formal B0 with five-step YOLO box refresh and target management.')
    (Path(output) / href('handbook', language)).write_text(template, encoding='utf-8')


def archive_previous(output):
    """Preserve the previous presentation without modifying its saved science."""
    destination = Path(output) / 'history/pre-aligned-20261129'
    if (destination / 'archive.json').is_file():
        return
    destination.mkdir(parents=True, exist_ok=True)
    files = []
    for source in Path(output).glob('*.html'):
        if '.before-refresh-' in source.name:
            continue
        shutil.copy2(source, destination / source.name)
        files.append(source.name)
    if (Path(output) / 'baseline-code').is_dir():
        shutil.copytree(Path(output) / 'baseline-code', destination / 'baseline-code', dirs_exist_ok=True)
    write_json(destination / 'archive.json', {'kind': 'offline historical presentation before current release', 'files': files, 'date': '2026-11-29', 'note': 'Unmodified offline HTML snapshot. Relative assets remain in the original output root; historical scientific runs and manifests remain untouched.'})


def write_site(output):
    output = Path(output)
    saved_manifest = read(output / MARKER)
    manifest = combined_evidence(output, saved_manifest)
    if manifest['run'] != RELEASE or manifest['verification']['status'] != 'passed':
        raise ValueError('A verified current manifest is required')
    from .baseline_boxes import viewer_boxes
    manifest['id_boxes'] = viewer_boxes(output, manifest)
    from .team_site import INDEX as TEAM_INDEX
    if (output/TEAM_INDEX).is_file():
        from .matched_results import matched_results
        manifest['matched_results'] = matched_results(output, manifest)
    manifest['display_downloads']=write_display_records(output,manifest)
    archive_previous(output)
    catalog = snapshot_catalog(output, manifest)
    from .dataset_page import write_dataset_pages
    write_dataset_pages(output)
    results_js = (WEB / 'results.js').read_text(encoding='utf-8')
    hr_js = (WEB / 'current-hr.js').read_text(encoding='utf-8')
    for language in ('zh', 'en'):
        t = tr(language)
        if manifest.get('replication'):
            render_replication(output, {**saved_manifest, 'id_boxes': manifest['id_boxes']}, language)
        if manifest.get('supplement'):
            render(output,language,'costs',t('AP 与性能成本：三项补测','AP and performance cost: verified supplementary measurements'),'<p>'+t('保留 40 段／1,425 导出步与原六事件，RTX 3080。AP、系统在线计时与局部纠正操作采用各自明确的边界；这些是已见数据上的测量。','Previously seen 40 evaluation videos/1,425 steps and the original six events on RTX 3080. AP, online system timing and local correction timing use separately defined boundaries.')+'</p>',supplement_blocks(manifest,language))
        intro = '<p class="lead">' + t('Yupu 先让两套系统从头跟到尾，用人工标注核对它们何时丢失或跟错目标。随后回到指定的一帧，给原来的目标一次外部纠正。这样可以分别回答：整段视频哪套系统跟得好？同一个系统收到纠正后，重置历史又多带来多少改善？', 'Yupu first ran both systems from start to finish and checked their predictions against human annotations to locate lost or misidentified objects. Replaying the history up to each selected moment made it possible to apply one external correction to the original target. The whole clips show how each system tracks. The replay shows what resetting history adds after a correction.') + '</p>'
        from .team_site import INDEX as TEAM_INDEX, yupu_example
        heldout_batch = next(b for b in manifest['batches'] if b['label'] == 'evaluation')
        heldout_errors = baseline_error_chart({model: heldout_batch['metrics'][model]['macro'] for model in ('A0', 'B0')},
                                              language, len(heldout_batch['ids']), member='Yupu', minimum_limit=2000)
        worked_example = yupu_example(manifest, language) if (output / TEAM_INDEX).is_file() else ''
        render(output, language, 'yupu' if (output/TEAM_INDEX).is_file() else 'index', t('Yupu 实验过程与结果总览', 'Yupu experiment process and results'), intro, [
            block('pipeline', t('同一段视频怎样得到两套预测？', 'How does one clip produce two sets of predictions?'), systems(language)),
            block('scope', t('本轮范围与验收', 'Release scope and acceptance'), release_scope(manifest, language)),
            block('evidence-summary', t('自动基线成绩：视频组、用途与数量', 'Automatic baseline scores: groups, roles and clip counts'), '<p>' + t('每组视频对照 A0 和 B0 两行。验证集上，两套系统的 HOTA 分别为 43.55 和 55.53；在 40 段保留集上，分别为 63.23 和 62.84。与 Christina 和 Jingdi 的保留集结果一致，SAM 漏检和换号更少，误报更多。', 'Compare A0 and B0 within each batch. Their HOTA scores are 43.55 and 55.53 on validation and 63.23 and 62.84 on the 40 held-out clips. As in Christina’s and Jingdi’s held-out evaluations, SAM missed fewer targets and switched IDs less often, but produced more false positives.') + '</p>' + heldout_errors + aggregate_table(manifest, language)),
            block('recovery-results', t('一次纠正带来多少改善？重置又增加多少？', 'What does the correction gain, and what does resetting add?'), worked_example + comparisons(language) + event_findings(manifest['events'], language) + current_findings(manifest,language)),
            block('next', t('完成状态与补测', 'Completed measurements'), unmeasured(language,manifest) + limits(language)),
            block('experiment-route', t('查阅方法、五段起步视频与各批结果', 'Explore the method, five starting clips and split results'), page_cards(language, manifest)),
            *([block('review', t('逐项复核证据', 'Verify the underlying evidence'), review_route(language))] if manifest.get('replication') else []),
            block('proposal', t('历史提案与当前资料', 'Historical proposal and current documents'), '<p>' + link(href('documents', language, '#proposal'), t('阅读历史提案', 'Read the historical proposal')) + '</p>')])

        dev5 = next(b for b in manifest['batches'] if b['label'] == 'dev5')
        pilot = [v for v in manifest['viewer']['videos'] if v['batch'] == 'dev5']
        render(output, language, 'results', t('六格视频、曲线与结论：五类起步样本', 'Six-panel video, curves and findings: starting samples'), '<p>' + t('五段共 207 个导出步。选定一段后，六格对比视频、当前帧、定位曲线、整段结果解读与逐目标错误同步切换。六格分别是 RGB、GT、A0 预测、A0 像素错误、B0 预测、B0 像素错误。这里是 30 步对齐版自动基线。', 'Five clips contain 207 exported steps. Select a clip to align its six-panel video, current frame, localization curve, full-clip interpretation and target errors. Panels show RGB, GT, A0 predictions, A0 pixel errors, B0 predictions and B0 pixel errors. These are the aligned-retention automatic baselines.') + '</p>', [
            block('viewer', t('六格视频、曲线与本段结论', 'Six-panel video, curves and clip findings'), baseline(manifest, language, pilot, 'results')),
            block('scores', t('完整系统评分', 'Whole-system scores'), score_table(dev5['metrics'], language)),
            block('code', t('冻结源码调用关系', 'Frozen-source call relationships'), call_map(manifest, catalog, language)),
            block('recovery', t('从基线进入纠正实验', 'Continue to controlled correction'), '<p>' + link(href('experiments', language), t('先看 GT 如何参与以及 H/R 如何复制状态', 'Understand GT roles and copied H/R state')) + ' · ' + link(href('recovery', language), t('查看当前开发 N/H/R', 'Inspect current development N/H/R')) + '</p>')], extra_js=results_js)

        for stage, slug in (('development','development'), ('validation','validation'), ('evaluation','evaluation')):
            videos = [v for v in manifest['viewer']['videos'] if v['stage'] == stage]
            events = [e for e in manifest['events'] if e['stage'] == stage]
            label = {'development': t(f'开发集：{len(videos)} 段基线与 {len(events)} 个干预事件', f'Development: {len(videos)} baselines and {len(events)} intervention events'), 'validation': t('验证 40 段与 6 个干预事件', 'Validation: 40 clips and six intervention events'), 'evaluation': t('保留 40 段：已见坐标复分析', 'Evaluation: 40 clips, seen-coordinate reanalysis')}[stage]
            scores = aggregate_table(manifest, language) if stage == 'development' else score_table(next(b['metrics'] for b in manifest['batches'] if b['label'] == stage), language)
            if stage == 'development':
                scores = '<p>' + t('全部开发视频和事件已接入下方同一选择器。评分保留起步、候选、补充和新增视频各自的原表；逐视频宏平均不直接再平均为总分。', 'All development clips and events are in the explorers below. Scores retain their starting/candidate/reserve/additional source tables; per-clip macros are not averaged into an invented overall score.') + '</p>' + scores
            render(output, language, slug, label, '<p>' + t('先读完整系统评分，再按同一段查看视频与错误，最后进入选定干预事件的 N/H/R。', 'Read whole-system scores, inspect a clip and its errors, then explore N/H/R for selected intervention events.') + '</p>', [
                block('scope', t('数据与干预范围', 'Data and intervention scope'), '<p>' + str(len(videos)) + t(' 段基线，', ' baseline clips; ') + str(len(events)) + t(' 个干预事件（各指定视频、GT 目标和纠正时刻 t0）。', ' intervention events, each specifying a video, GT target and correction step t0. ') + (t('保留集不是本轮未见盲测；坐标在此前已经检查过。', 'Evaluation is not an unseen blind test in this release; its coordinates were previously inspected.') if stage == 'evaluation' else '') + '</p>'),
                block('baseline', t('自动基线成绩', 'Automatic baseline scores'), scores),
                block('baseline-videos', t('逐段视频、曲线与错误', 'Clip video, curves and errors'), '<span id="viewer"></span>' + baseline(manifest, language, videos, slug)),
                block('findings', t('当前 t0 状态与结论', 'Current t0 strata and findings'), event_findings(events, language) + current_findings(manifest,language,stage)),
                block('events', t('同一事件的 N/H/R', 'N/H/R for one event'), hr_explorer(events, language, slug)),
                block('protocol', t('怎样读这项诊断', 'Reading this diagnostic'), comparisons(language) + '<p>' + link(href('experiments', language, '#gt-role'), t('完整流程与 GT 作用', 'Full protocol and GT roles')) + '</p>'),
                block('limits', t('结论边界与测量口径', 'Limits and measurement scope'), limits(language) + unmeasured(language,manifest)),
                block('records', t('验收与数据下载', 'Acceptance and downloads'), downloads(manifest, language))], extra_js=results_js+hr_js)

        events = manifest['events']
        render(output, language, 'recovery', t(f'保留与重置：全部 {len(events)} 个事件', f'Retain and reset: all {len(events)} events'), '<p>' + t('开发、验证和保留集的事件集中在同一个选择器。选定事件后，视频、曲线、逐帧错误和 N/H/R 读数同步切换；来源与评分范围随事件保留。', 'Development, validation and evaluation events share one selector. Video, curves, frame errors and N/H/R readouts switch together, retaining each event’s source and scoring scope.') + '</p>', [
            block('design', t('N、H、R 回答什么', 'What N, H and R answer'), comparisons(language)),
            block('findings', t('事件状态与实验结论', 'Event strata and findings'), event_findings(events, language) + current_findings(manifest,language)),
            block('events', t('事件、视频与时间曲线', 'Events, video and temporal curves'), hr_explorer(events, language, 'recovery')),
            block('limits', t('结论与限制', 'Interpretation and limits'), limits(language)),
            block('records', t('来源与验收', 'Sources and acceptance'), downloads(manifest, language))], extra_js=hr_js)

        render(output, language, 'experiments', t('外部纠正后：保留还是重置历史？', 'After external correction: retain or reset history?'), '<p class="lead">' + t('本实验模拟一次明确送达指定目标的外部纠正，研究保留或重置历史对后续跟踪的影响；尚未实现自动判错或自动纠正策略。', 'We simulate one external correction explicitly delivered to a target and study subsequent tracking with retained or reset history. Automatic error-detection/correction policies are not implemented.') + '</p>', [
            block('terms', t('先认识输出和状态', 'Outputs and state'), glossary(language)),
            block('baselines', t('先完整运行自动基线', 'Run complete automatic baselines first'), systems(language)),
            block('logic', t('从完整 N 到纠正后评分', 'From complete N to post-correction scoring'), protocol(language)),
            block('gt-role', t('GT、框坐标、选框和旧 ID', 'GT, coordinates, selection and original IDs'), boxes(language)),
            block('selection', t('干预事件：数量、位置与当前状态', 'Intervention events: counts, locations and current state'), event_coordinate_summary(manifest, language) + '<h3>' + t('沿用事件位置，重新核对状态', 'Retain event locations, reassess state') + '</h3><p>' + t('在这些此前确认的事件位置，使用各事件所属批次保存的完整未纠正基线 N 重新核对目标状态、原预测 ID 的首次合格匹配（锚点）与 t0 标签。t0 标签使用未纠正 N 截至 t0 的输出；H/R 共享前史只到 t0−1，两种标签分别保留。持续失败标签要求此前有连续 3 步正确，最近连续 3 个 GT 可见导出步固定原 ID 的 mask IoU < 0.5（无输出也算失败）。稳定／短暂失败／近期不稳须分别报告；不能因为旧标题含 failure 就沿用旧结论。', 'At these previously confirmed event locations, the complete saved uncorrected N baselines for each source batch are used to reassess target state, the original prediction ID’s first qualifying match (anchor), and t0 labels. The t0 label uses uncorrected N through t0; the shared H/R prefix ends at t0−1. Both labels are retained separately. Persistent failure requires three prior consecutive correct steps and three latest consecutive GT-visible steps with original-ID mask IoU < 0.5, including absent outputs. Report maintenance, transient failure and recent instability separately; historical failure titles do not determine current labels.') + '</p><p>' + t('资格复核读取未来 GT 可见性，因此不是完全不使用未来信息。验证／保留各六坐标及自然失败条件要求后续 30 步全可见；原开发对照保留部分可见窗口，E09 为 27／30、E13 为 29／30，可见步作正确比例分母。它不按未来原生预测成绩或 H/R 胜负选择时刻。状态已删的时刻不能虚构保留分支；参考框条件与无合格 YOLO 框的例外单独标明。', 'Eligibility reads future GT visibility, so it does use future annotation information. Validation/evaluation and natural-failure conditions require all 30 follow-up steps visible; original development controls retain partially visible windows: E09 has 27/30 and E13 29/30, with visible steps as the correctness-fraction denominator. It does not select times by future native scores or H/R winners. Deleted state cannot support an invented retention branch; reference-only cases without an eligible YOLO box are labeled separately.') + '</p>'),
            block('walkthrough', t('复制前史，再做一次纠正', 'Copy history, then correct once'), protocol(language)),
            block('matrix', t('N/H/R 与差值方向', 'N/H/R and difference direction'), comparisons(language)),
            block('case-study', t('一个当前实例：验证 2783 / GT1', 'A current example: validation 2783 / GT1'), '<p>' + t('t0=21；A0 当前为持续失败，B0 为维持。SAM 在两种框来源的 30 步 N/H/R 都为 30/30/30，不能把此例解释成新纠正恢复收益。先从完整视频看 t0 前后，再对照事件的固定旧 ID、框和读数。', 'At t0=21, A0 is currently persistent_failure and B0 maintenance. SAM has 30/30/30 correct steps for N/H/R with both box sources, so this case does not show a new correction-recovery benefit. Inspect the complete video around t0, then compare the event’s original ID, box and readouts.') + '</p><p>' + link(href('validation', language, '?video=2783&frame=21&hrEvent=validation-01&hrBox=yolo#events'), t('打开这个新版实例', 'Open this current example')) + '</p>'),
            block('readouts', t('怎样判断恢复', 'How recovery is assessed'), comparisons(language)),
            block('scope', t('当前已完成范围', 'Completed current scope'), release_scope(manifest, language)),
            block('sources', t('证据与测量口径', 'Evidence and measurement scope'), downloads(manifest, language) + unmeasured(language,manifest))])

        code = call_map(manifest, catalog, language)
        if (output / TEAM_INDEX).is_file():
            code_links = [
                (href('christina',language,'#code'), t('Christina · 配对统计','Christina · Paired statistics')),
                (href('jingdi',language,'#code'), t('Jingdi · M4 跟踪与策略','Jingdi · M4 tracking and policies')),
                ('#yupu-code', t('Yupu · 基线与纠正','Yupu · Baselines and correction')),
            ]
            code = ('<nav class="member-code-nav" aria-label="'+t('按实验查代码','Code by study')+'">'
                    + ''.join(link(url,label) for url,label in code_links)+'</nav>'
                    + '<h3 id="yupu-code">'+t('Yupu · 基线与纠正','Yupu · Baselines and correction')+'</h3>'+code)
        hr_modules = ('aligned_events', 'recovery', 'recovery_events', 'recovery_engines',
                      'recovery_state', 'recovery_metrics', 'recovery_report')
        hr_files = ' → '.join(link(f'baseline-code/{module}.py'+('.en' if language=='en' else '')+'.html',
                                   module+'.py') for module in hr_modules if module+'.py' in catalog)
        render(output, language, 'program', t('程序流程与冻结源码调用', 'Program flow and frozen-source calls'), '<p>' + t('沿 RGB → 缓存 YOLO → A0/B0 → GT 评分阅读。受控 H/R 有独立的离线 GT 路径，不能与自动基线混为一谈。', 'Follow RGB → cached YOLO → A0/B0 → GT scoring. Controlled H/R has a separate offline GT path from the automatic baselines.') + '</p>', [
            block('calls', t('程序调用关系：文件、函数与层级', 'Program call map: files, functions and hierarchy'), code),
            block('parameters',t('实验参数设置与来源','Experimental parameters and sources'),current_parameters(output,manifest,language)),
            block('map', t('输入、模型与状态', 'Inputs, models and state'), systems(language)),
            block('steps', t('自动推理与 GT 的边界', 'Automatic inference and GT boundary'), boxes(language)),
            block('evidence', t('从输出查当前证据', 'Trace outputs to current evidence'), page_cards(language, manifest)),
            block('recovery', t('H/R 独立调用链', 'Separate H/R call chain'), protocol(language) + '<p>'+hr_files+'</p><p>' + t('箭头表示职责阅读顺序；实际函数调用和行号见上方冻结源码树。事件复核使用 eligibility 的新版 new_labels、anchors 与 pre_correction_history，不执行代码。', 'The sequence is a responsibility reading order; actual function calls and line numbers are in the frozen-source tree above. Event review reads current new_labels, anchors and pre_correction_history from eligibility; viewing the site does not execute them.') + '</p>'),
            block('criteria', t('纠正与恢复判据', 'Correction and recovery criteria'), comparisons(language)),
            block('support', t('运行记录与源码校验', 'Run records and source verification'), downloads(manifest, language) + '<p>' + link(PREFIX+'batches/dev5/config.json', t('30 步固定配置', 'Frozen 30-step configuration')) + ' · ' + link(PREFIX+'batches/dev5/summary.json', t('环境、固定权重与源码哈希', 'Environment, fixed weights and source hashes')) + '</p>'),
            block('next', t('补测与范围', 'Supplementary measurement scope'), unmeasured(language,manifest))])

        render(output, language, 'runs', t('当前运行记录、验收与下载', 'Current run records, acceptance and downloads'), '<p><code>' + RELEASE + '</code> · passed · RTX 3080</p>', [
            block('parameters',t('当前实验参数与来源','Current experimental parameters and sources'),current_parameters(output,manifest,language)),
            block('process', t('已完成范围', 'Completed scope'), release_scope(manifest, language)),
            block('baseline', t('新版基线记录', 'Current baseline records'), aggregate_table(manifest, language)),
            block('hr-run', t('重复核验与原始 GT', 'Repeat checks and original GT'), '<p>' + t('总验收 passed；原始 GT 的像素、尺寸、类别、通道／ID、可见面积和输入清单均通过复核。三个阶段各 8 条复跑分支通过；这是本机设置下观察到的重复性，不是所有硬件的位级确定性保证。', 'Final acceptance passed. Original GT pixels, dimensions, classes, channels/IDs, visible areas and input manifests were checked. Eight repeat branches per stage passed; this is observed repeatability on this setup, not a universal bitwise-determinism guarantee.') + '</p>'),
            block('records', t('当前下载入口', 'Current downloads'), downloads(manifest, language)),
            block('pending', t('测量口径与证据边界', 'Measurement scope and evidence limits'), unmeasured(language,manifest) + limits(language))])

        from .proposal import prepare_proposals
        proposal = prepare_proposals(output)[language]
        render(output, language, 'documents', t('研究问题、历史提案与当前资料', 'Research question, historical proposal and current documents'), '<p>' + t('历史提案保留当时计划。当前完成范围、成绩和限制以 2026-11-29 结果为准。', 'The historical proposal retains its original plans. Current scope, measurements and limitations use the 2026-11-29 release.') + '</p>', [
            block('approved-design', t('当前研究问题', 'Current research question'), comparisons(language) + release_scope(manifest, language)),
            block('downloads', t('当前数据与核验下载', 'Current data and verification downloads'), downloads(manifest, language)),
            block('proposal', t('历史方案原文', 'Historical proposal'), '<p class="notice">' + t('以下为原始提案；实际测量结果见「检测精度与运行成本」。', 'Original proposal. For measured results see Detection accuracy and runtime costs.') + '</p><p>' + link(proposal['pdf'], t('打开提案 PDF', 'Open proposal PDF')) + ' · ' + link(proposal['source'], t('提案原始文本', 'Proposal source text')) + '</p><details><summary>' + t('展开历史提案', 'Read historical proposal') + '</summary>' + proposal['html'] + '</details>'),
            block('team-assets', t('当前证据边界', 'Current evidence limits'), limits(language) + unmeasured(language,manifest))])

        # Old auxiliary experiments are no longer current result-bearing pages.
        for slug in ('recovery-long','recovery-cohort','recovery-natural'):
            render(output, language, slug, t('当前结果入口已统一', 'Current result entry points are consolidated'), '<p>' + t('此旧入口涉及的历史辅助条件不属于本轮当前展示。原始离线产物保留；继续查看新版 30 步主实验。', 'Historical auxiliary conditions from this old entry are outside the current release display. Offline artifacts are retained; continue with the current 30-step main study.') + '</p>', [block('current', t('进入当前结果', 'Open current results'), page_cards(language, manifest))])

        from .study_math import content as mathematics
        from .study_history import content as history
        for slug, builder in (('math', mathematics), ('research', history)):
            title, introduction, sections = builder(language, href('handbook', language))
            render(output, language, slug, title, introduction + observed_history(manifest, language), sections)
        write_handbook(output, manifest, language)

    # Dataset previews remain GT-only; append the new original-GT verification.
    for language in ('zh','en'):
        path = output / href('dataset', language)
        html = path.read_text(encoding='utf-8')
        extra = notice(language, bool(manifest.get('replication'))) + '<p>' + tr(language)('这里的帧查看器只展示原始 RGB／GT，不是旧版模型预测。原有 123 段输入通过原始 GT 复核，新增开发视频另有输入核验记录；保留坐标属于已见数据复分析。', 'This frame viewer shows original RGB/GT, not historical model predictions. The original 123 input clips passed original-GT verification, and additional development videos have separate input verification. Evaluation coordinates are seen-data reanalysis.') + ' ' + link(PREFIX+'records/original-gt-verification.json', tr(language)('查看复核记录','Inspect verification')) + '</p>'
        html = html.replace('</h1>', '</h1>' + extra, 1)
        path.write_text(html, encoding='utf-8')
    from .team_site import render_members
    if (output/TEAM_INDEX).is_file():
        render_members(output,manifest)
        from .presentation import render_presentation
        render_presentation(output, manifest)
        # Earlier internal links addressed the former Yupu homepage sections.
        for page in output.glob('*.html'):
            if '.before-refresh-' in page.name:
                continue
            text=page.read_text(encoding='utf-8')
            text=re.sub(r'href="index(\.en)?\.html#(proposal|evidence-summary|recovery-results|pipeline|next)"',lambda m:'href="yupu'+(m[1] or '')+'.html#'+m[2]+'"',text)
            page.write_text(text,encoding='utf-8')
    build = {'owner':'Yupu', 'release': RELEASE, 'languages':['zh','en'], 'baseline_clips':len(manifest['viewer']['videos']), 'baseline_frames':sum(v['frames'] for v in manifest['viewer']['videos']), 'hr_coordinates':len(manifest['events']), 'hr_box_conditions':sum(len(e['conditions']) for e in manifest['events']), 'main_branches':4*sum(len(e['conditions']) for e in manifest['events']), 'repeat_branches':24, 'local_only':True, 'scientific_runs_modified':False}
    if manifest.get('replication'):
        data = read(output / manifest['replication']['index'])
        build['replication'] = {k: v for k, v in data['verification'].items() if k != 'receipts'}
        build['latest_results_date'] = '2026-11-30'
    write_json(output / 'current-results/build.json', build)
    write_public_catalog(output,manifest)


def write_public_catalog(output,manifest):
    """Only active presentation assets are served; all other files stay offline."""
    from html.parser import HTMLParser
    from urllib.parse import urlsplit,unquote
    class References(HTMLParser):
        def __init__(self,text):
            super().__init__();self.refs=[];self.feed(text)
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            self.refs.extend(a[k] for k in ('href','src','poster') if a.get(k))
    paths={MARKER,'current-results/build.json','current-results/public-files.json','current-results/site-audit.json'}
    paths.update(manifest['prefix']+name for name in manifest['files'])
    paths.update(manifest.get('supplement',{}).get('files',{}))
    paths.update(manifest.get('replication',{}).get('files',{}))
    slugs=('index','results','development','recovery','validation','evaluation','experiments','program','runs','documents','math','research','handbook','dataset','recovery-long','recovery-cohort','recovery-natural')
    if manifest.get('supplement'):slugs+=('costs',)
    if manifest.get('replication'):slugs+=('replication','replication-baselines')
    from .team_site import INDEX as TEAM_INDEX, SLUGS as TEAM_SLUGS
    if (output/TEAM_INDEX).is_file():
        slugs+=(*TEAM_SLUGS, "presentation")
        paths.add(TEAM_INDEX)
        paths.update(read(output/TEAM_INDEX)['files'])
    for slug in slugs:
        for language in ('zh','en'):
            name=href(slug,language);paths.add(name)
            for ref in References((output/name).read_text(encoding='utf-8')).refs:
                url=urlsplit(ref)
                if url.scheme or url.netloc or not url.path:continue
                relative=unquote(url.path)
                target=(output/relative).resolve()
                if target.is_relative_to(output.resolve()) and target.is_file():paths.add(target.relative_to(output.resolve()).as_posix())
    for folder in ('baseline-code','dataset-samples','proposal'):
        paths.update(p.relative_to(output).as_posix() for p in (output/folder).rglob('*') if p.is_file())
    paths.update(('favicon.svg','favicon-32.png','favicon.ico'))
    forbidden=('history/','downloads/','frames/','code/','program-code/','evidence-review/','recovery-results/','recovery-long-results/','recovery-cohort-results/','natural-recovery-results/','validation-results/','evaluation-results/')
    if any(p.startswith(forbidden) or '.before-refresh-' in p or (p.startswith('pilot-results/') and not p.startswith(PREFIX)) for p in paths):
        raise ValueError('Historical experiment asset leaked into current catalog')
    catalog=output/'current-results/public-files.json'
    temporary=catalog.with_suffix('.json.tmp')
    write_json(temporary,{'release':RELEASE,'supplement':manifest.get('supplement',{}).get('run'),'replication':manifest.get('replication',{}).get('run'),'files':sorted(paths),'historical_artifacts':'retained offline, excluded from HTTP service'})
    temporary.replace(catalog)


