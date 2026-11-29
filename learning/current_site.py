"""Render the existing bilingual site from one verified current release."""
from html import escape
import json
from pathlib import Path
import re
import shutil

from .baseline_viewer import unified_viewer
from .call_map import snapshot_catalog, call_map
from .current_release import MARKER, PREFIX, RELEASE, read, write_json
from .navigation import decorate_page
from .pilot_page import review_frame_links
from .study import WEB, link, pick, section


def tr(language):
    return lambda zh, en: pick(language, zh, en)


def href(slug, language, target=""):
    return slug + (".en" if language == "en" else "") + ".html" + target


def script_data(identifier, data):
    return '<script id="' + identifier + '" type="application/json">' + json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c").replace("&", "\\u0026") + '</script>'


def block(key, title, body):
    return key, title, section(key, title, body)


def notice(language):
    t = tr(language)
    return '<p class="notice current-release" data-release="' + RELEASE + '"><strong>' + t('当前结果 · 2026-11-29 · 30 步对齐', 'Current release · 2026-11-29 · aligned 30-step retention') + '</strong><br>' + t('本页实测均来自同一新版运行。保留集为已见坐标的复分析；旧产物离线保留。', 'All measurements on this page use this release. Evaluation reanalyzes previously seen coordinates; historical artifacts remain offline.') + '</p>'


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
    return '<div class="table-wrap"><table><thead><tr><th>' + t('组别', 'Group') + '</th><th>' + t('收到纠正', 'Correction') + '</th><th>' + t('历史', 'History') + '</th></tr></thead><tbody><tr><td>A-N / B-N</td><td>' + t('无，未纠正原生轨迹', 'None; uncorrected native trajectory') + '</td><td>' + t('正常运行', 'Native operation') + '</td></tr><tr><td>A-H / B-H</td><td>' + t('同框一次', 'Same box, once') + '</td><td>' + t('保留', 'Retain') + '</td></tr><tr><td>A-R / B-R</td><td>' + t('同框一次', 'Same box, once') + '</td><td>' + t('重置该目标', 'Reset this target') + '</td></tr></tbody></table></div><p><strong>H − N</strong> ' + t('观察增加纠正后的变化；', 'shows the change after adding correction; ') + '<strong>R − H</strong> ' + t('看同框重置的增量，正确步数／IoU 为正时重置更好。不能把全部纠正收益归给重置。', 'isolates the increment from reset under the same box. Positive correct-step/IoU differences favor reset. Do not attribute all correction benefits to reset.') + '</p><p>' + t('固定原 ID mask IoU ≥ 0.5 连续 3 步才确认恢复／维持；纠正步排除。此前稳定的事件称维持对照；当前 persistent_failure、transient_failure、maintenance 等标签以新版原生轨迹重新判定，不沿用旧标签。恢复读数不等同于全系统 HOTA。', 'Recovery/maintenance requires mask IoU ≥ 0.5 for the original fixed ID for three consecutive steps, excluding t0. Previously stable events are maintenance controls. Current persistent_failure, transient_failure and maintenance labels are reassessed from this release’s native trajectories. These readouts are not whole-system HOTA.') + '</p>'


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
    names = {'dev5': t('开发 5', 'Development 5'), 'candidate': t('开发 32', 'Development 32'), 'reserve': t('开发补充 6', 'Development reserve 6'), 'validation': t('验证 40', 'Validation 40'), 'evaluation': t('保留复分析 40', 'Evaluation reanalysis 40')}
    records = []
    for r in manifest['baseline_aggregates']:
        records.append('<tr><th>' + escape(names.get(r['scope'], r['scope'])) + '</th><td>' + r['model'] + '</td>' + ''.join('<td>' + (f'{float(r[k]):.2f}' if k in ('HOTA', 'IDF1') else r[k]) + '</td>' for k in ('HOTA', 'IDF1', 'FP', 'FN', 'IDSW')) + '</tr>')
    return '<div class="table-wrap"><table><thead><tr>' + ''.join('<th>' + s + '</th>' for s in (t('批次', 'Batch'), t('系统', 'System'), 'HOTA', 'IDF1', 'FP', 'FN', 'IDSW')) + '</tr></thead><tbody>' + ''.join(records) + '</tbody></table></div>'


def baseline(manifest, language, videos, page):
    sub = {**manifest, 'viewer': {'videos': videos}}
    def reviews(video, lang):
        return review_frame_links(video, lang).replace('results' + ('.en' if lang == 'en' else '') + '.html?', href(page, lang) + '?')
    t = tr(language)
    guide = '<p>' + t('先区分漏检、额外预测和身份匹配，再沿冻结源码检查检测缓存、关联、SAM 提示与评分。', 'Distinguish missing/extra predictions and identity matches, then inspect detector caches, association, SAM prompts and scoring in frozen source.') + ' ' + link(href('program', language, '#calls'), t('查看调用关系', 'Inspect call relationships')) + '</p>'
    return unified_viewer(sub, language, reviews, guide) + script_data('pilot-data', {**sub['viewer'], 'prefix': PREFIX, 'language': language, 'fps': 5})


def render(output, language, slug, title, intro, blocks, extra_css='', extra_js=''):
    t = tr(language)
    template = (WEB / 'study.html').read_text(encoding='utf-8')
    css = ''.join((WEB / name).read_text(encoding='utf-8') for name in ('tutorial.css', 'study.css', 'experiments.css', 'results.css', 'call-map.css', 'current-release.css')) + extra_css
    values = {'LANG': 'en' if language == 'en' else 'zh-CN', 'TITLE': title, 'INTRO': notice(language) + intro,
              'HOME': href('index', language), 'CSS': css, 'JS': (WEB / 'study.js').read_text(encoding='utf-8') + extra_js,
              'NAV': link('#start', t('页面概览', 'Page overview')) + ''.join(link('#' + k, label) for k, label, _ in blocks),
              'BODY': ''.join(b for _, _, b in blocks), 'OTHER': href(slug, 'zh' if language == 'en' else 'en'),
              'SWITCH': t('English', '中文'), 'BACK': t('项目总览', 'Project overview'), 'MENU': t('本页目录', 'On this page'),
              'THEME': t('主题', 'Theme'), 'SKIP': t('跳到正文', 'Skip to content'), 'TRAIL': t('CS550 · 当前实验', 'CS550 · Current experiment'),
              'FOOT': t('当前实测来源：', 'Current measurements: ') + RELEASE + ' · 2026-11-29'}
    html = re.sub(r'@@([A-Z_]+)@@', lambda m: values[m[1]], template)
    html = decorate_page(html, language, slug, output)
    path = Path(output) / href(slug, language)
    temporary = path.with_suffix('.html.tmp')
    temporary.write_text(html, encoding='utf-8')
    temporary.replace(path)


def hr_explorer(events, language, slug):
    t = tr(language)
    options = ''.join(f'<option value="{e["job"]}">{escape(e["event"]["name"])} · {e["event"]["video_id"]}/GT{e["event"]["gt_id"]} · t0={e["event"]["frame"]}</option>' for e in events)
    curves = ''.join('<div><h3>' + method + ' · ' + ('ByteTrack' if method == 'A' else 'SAM') + '</h3><svg class="hr-curve" data-hr-method="' + method + '" viewBox="0 0 640 220" role="img" aria-label="' + t('固定原 ID 的 mask IoU 曲线', 'Original-ID mask IoU curves') + '"><line x1="48" x2="618" y1="103" y2="103" stroke="currentColor" stroke-dasharray="4 4"></line><text x="6" y="108">0.5</text><text x="6" y="33">1.0</text><text x="6" y="183">0.0</text>' + ''.join(f'<polyline data-hr-group="{method}-{g}" class="hr-line hr-line-{g}" fill="none"></polyline>' for g in ('N', 'H', 'R')) + '<line class="hr-cursor" x1="48" x2="48" y1="28" y2="178"></line><text x="48" y="210">+1</text><text x="295" y="210">+15</text><text x="590" y="210">+30</text></svg></div>' for method in ('A', 'B'))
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
<h3>{t('同一后续窗口的读数', 'Readouts over the same follow-up window')}</h3><div class="table-wrap"><table><thead><tr>{''.join('<th>'+s+'</th>' for s in [t('组', 'Group'),t('正确／可见步', 'Correct/visible steps'),t('平均 IoU', 'Mean IoU'),t('确认偏移', 'Confirmation offset'),t('最长正确串', 'Longest correct streak'),t('复发', 'Relapses')])}</tr></thead><tbody id="hr-score-rows"></tbody></table></div><p id="hr-differences"></p><p id="hr-prompts" class="small"></p><div class="table-wrap"><table><thead><tr><th>{t('前史', 'History')}</th><th>{t('固定预测 ID', 'Fixed prediction ID')}</th><th>{t('锚点步', 'Anchor step')}</th><th>{t('锚点到 t0', 'Anchor to t0')}</th><th>{t('最近观测到 t0', 'Last observation to t0')}</th></tr></thead><tbody id="hr-history-rows"></tbody></table></div>
<p id="hr-records" class="small"></p></div>
<details><summary>{t('展开全部事件的 30 步索引', 'All event 30-step readouts')}</summary><div class="table-wrap"><table><thead><tr>{''.join('<th>'+s+'</th>' for s in [t('事件', 'Event'),'Video/GT',t('模型', 'Model'),t('新版 t0 标签', 'Current t0 label'),t('框', 'Box'),'N/H/R','H−N','R−H'])}</tr></thead><tbody>{''.join(index_rows)}</tbody></table></div></details>
{script_data('current-hr-data', {'events': events, 'language': language, 'prefix': PREFIX})}'''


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
    return '<ul>' + ''.join('<li>' + link(PREFIX + 'records/' + f + ('.txt' if f.endswith('.csv') else ''), t(zh, en)) + '</li>' for f, zh, en in entries) + '<li>' + link(MARKER, t('当前网站清单与源文件 SHA-256', 'Current site manifest and source SHA-256')) + '</li></ul><p class="small">' + t('下载汇总仅保留新版指标及其标识、窗口、来源。H/R 配对表有 438 行：73 个框条件 × 2 模型 × 3 窗口，并非 438 个独立事件。每事件的原始 scores／frame-curves／checkpoints 和验收可在事件查看器下方打开。', 'Aggregate downloads retain only current metrics and their identifiers, windows and sources. The H/R table has 438 rows: 73 box conditions × 2 models × 3 windows, not 438 independent events. Each event explorer links its saved scores/frame-curves/checkpoints and acceptance.') + '</p>'


def limits(language):
    t = tr(language)
    return '<p>' + t('本实验模拟一次明确送达指定目标的外部纠正，研究保留或重置历史对后续跟踪的影响；尚未实现自动判错或自动纠正策略。GT 帮助使该机制诊断不同于完全自动系统。', 'This study simulates one external correction explicitly delivered to a specified target, examining subsequent tracking with retained or reset history. Automatic error detection/correction policies are not implemented. GT assistance makes this a mechanism diagnostic rather than a fully automatic system.') + '</p><p>' + t('坐标来自已检查过的数据，保留集也属于已见坐标的复分析，不能声称独立盲测确认。A 与 B 重置的状态类型不同，应先解释各自内部配对；结果不能推出普遍“保留更好”或“重置更好”。', 'Coordinates come from previously inspected data; evaluation is also reanalysis of seen coordinates, not independent blind confirmation. A and B reset different state types, so interpret each internal pair first. The results do not establish a universal retain/reset policy.') + '</p><p>' + t('视频 2981 是骑手／马。活跃预测轨迹数不是 GT 物体数，目标资源上限也不能解释成真实场景只支持该数量。既有 39 段报告不并入本轮 40 段成绩或置信区间；未提供原脚本核验的统计结论不列作当前证据。', 'Video 2981 depicts a rider/horse. Active predicted tracks are not GT object counts; resource limits do not define real-object capacity. A prior 39-video report is not merged into current 40-video scores or confidence intervals; statistics lacking original-script verification are not current evidence.') + '</p>'


def release_scope(manifest, language):
    t = tr(language)
    final = manifest['verification']
    body = '<p>' + t('123 段、246 条自动基线：开发 5＋32＋6，验证 40，保留 40；共核验 4,946 个 RGB 导出步。37 个原坐标跨 34 段视频，292 条主干预分支，另 24 条重复核验。', '123 clips and 246 automatic baseline trajectories: development 5+32+6, validation 40, evaluation 40; 4,946 RGB exported steps verified. The 37 original coordinates span 34 videos, with 292 main intervention branches and 24 repeat branches.') + '</p>'
    body += '<div class="table-wrap"><table><thead><tr>' + ''.join('<th>'+s+'</th>' for s in [t('阶段', 'Stage'),t('坐标', 'Coordinates'),t('不同视频', 'Distinct videos'),t('框条件', 'Box conditions'),t('主分支', 'Main branches'),t('复跑', 'Repeat branches')]) + '</tr></thead><tbody>'
    for stage in ('development', 'validation', 'evaluation'):
        s = final['stages'][stage]
        body += '<tr><th>' + stage + '</th>' + ''.join('<td>'+str(s[k])+'</td>' for k in ('original_coordinates', 'distinct_videos', 'box_conditions', 'main_branches', 'repeat_branches')) + '</tr>'
    return body + '</tbody></table></div><p>' + t('开发 25 坐标中有一个仅参考框条件，其余有两个框来源。验证与保留各 6 坐标、12 框条件、48 主分支＋8 复跑。多个窗口、框来源和复跑均不增加坐标数。', 'One development coordinate has only a reference-box condition; the others have both sources. Validation and evaluation each have six coordinates, 12 box conditions, 48 main branches and eight repeats. Windows, box sources and repeats do not add coordinates.') + '</p>'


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
    speed=table([t('系统','System'),'Pass 1','Pass 2','Pass 3',t('中位导出步/秒','Median steps/s'),t('YOLO 调用/遍','YOLO calls/pass'),'allocated MiB','reserved MiB'],performance)
    speed+='<p>'+t('两套系统均先预热／等价重放，再各测三遍，每遍 40 段／1,425 步。逐遍用 1,425 除以同步逐视频耗时之和，再取三遍中位。包含 PNG 解码、原生初始化／预处理、在线 YOLO、关联或 SAM 传播、mask 和 ID 后处理；排除模型载入、GT、评分、核验、渲染和写盘。A 每步在线检测，B 保留五步原生周期；正式系统计时不复用检测缓存。','Both systems undergo warmup/equivalence replay, then three formal passes of 40 clips/1,425 steps. Each pass divides 1,425 by summed synchronized video time; report the median of three passes. Timing includes PNG decoding, native initialization/preprocessing, online YOLO, association or SAM propagation, and mask/ID postprocessing. Model loading, GT, scoring, verification, rendering and serialization are excluded. A detects every step and B keeps its native five-step schedule; formal system timing does not reuse detector caches.')+'</p><p>'+t('峰值列取三遍正式峰值中的最大值，属于 PyTorch allocated／reserved，不是整张显卡的总占用。SAM 使用 BF16 与 CPU 卸载同步保护；2981 保留原 64 目标容量。RTX 3080 同时承担 Windows 桌面显示。导出步/秒不能换算成原视频实时率；5 fps 播放速度也不是推理 FPS。','Peak columns are the maximum of three formal pass peaks, measured as PyTorch allocated/reserved rather than total GPU usage. SAM uses BF16 and synchronized CPU offload, retaining video 2981’s existing 64-target capacity. This RTX 3080 also drives the Windows desktop. Exported steps/s is not original-video real-time throughput, and 5 fps playback is not inference FPS.')+'</p>'
    timing=table([t('分支','Branch'),t('指定纠正操作 ms','Specified correction ms'),t('整个 t0 步 ms','Whole t0 step ms'),t('首个后续步 ms','First follow-up step ms')],[[g,*[f'{values[k]:.3f}' for k in ('correction_ms','t0_step_ms','next_step_ms')]] for g,values in data['correction_milliseconds'].items()])
    timing+='<p>'+t('保留六个原事件 × 两种框 × 四组＝48 条件。各条件一次预热、三次正式测量，共 144 次正式操作。先对每条件三次取中位，再对每组 12 个条件中位数取中位；不是把所有操作混在一起算一次均值。每次从相同前史重新克隆。','Six original evaluation events × two box sources × four groups = 48 conditions. Each has one warmup and three formal measurements, totaling 144 formal operations. Take each condition’s median of three, then the median of the 12 condition medians per group. Each operation starts from a fresh clone of the same history.')+'</p><p>'+t('ByteTrack 的指定操作从纠正框转换成测量值开始，含 KF 更新／初始化、生命周期及原 ID 重新挂接，用 CPU 墙钟。SAM 从纠正或清理目标历史开始，含该步共同提交的原生提示与记忆预处理，用 GPU 同步墙钟。整个 t0 步还含正常跟踪工作；首个后续步另计。此局部计时使用缓存检测，前史、克隆、GT、构造框、证据哈希和核验在计时外。','The specified ByteTrack operation starts at corrective-box conversion and includes KF update/initialization, lifecycle records and original-ID reattachment, using CPU wall time. SAM starts before correction/target-history clearing and includes co-scheduled native prompts and memory preflight, using GPU-synchronized wall time. Whole t0 timing additionally includes native tracking; the first following step is timed separately. These local measurements use cached detections and exclude prefix replay, cloning, GT, box construction, evidence hashing and verification.')+'</p>'
    timing+=table([t('模型','Model'),t('配对数','Pairs'),t('指定操作 R−H ms','Specified operation R−H ms'),t('首后续步 R−H ms','First following step R−H ms')],[[m,12,f'{median(r["R_minus_H_correction_ms"] for r in data["paired_costs"] if r["model"]==m):.3f}',f'{median(r["R_minus_H_next_step_ms"] for r in data["paired_costs"] if r["model"]==m):.3f}'] for m in ('A','B')])
    timing+='<p>'+t('配对差先在同一事件／同一框来源中计算 R 中位数−H 中位数，再对 12 对取中位。耗时差为正表示重置更慢；与正确步数／IoU 的正差含义不同。六个已见事件、本机三次读数不能证明通用成本或策略优劣。','Paired differences subtract H from R within the same event/box source, then take the median of 12 pairs. A positive time difference means reset is slower, unlike positive correct-step/IoU differences. Six seen events and three local readings per condition do not establish universal cost or policy superiority.')+'</p>'
    detail=table(['Event','Video','Box','Group','Correction ms','t0 ms','t0+1 ms'],[[r['event'],r['video'],r['box'],r['group'],*[f'{r[k]:.3f}' for k in ('correction_ms','t0_step_ms','next_step_ms')]] for r in data['correction_conditions']])
    timing+='<details><summary>'+t('48 个条件中位数','48 condition medians')+'</summary>'+detail+'</details>'
    sources='<ul>'+''.join('<li>'+link(prefix+name+('.txt' if name.endswith(('.csv','.md')) else ''),label)+'</li>' for name,label in [('website-data.json',t('网站权威数据','Authoritative website data')),('verification.json',t('补测总验收与 SHA-256','Supplement acceptance and SHA-256')),('SUPPLEMENT_RESULTS_ZH.md',t('中文测量口径与原始链接','Chinese measurement notes and original links')),('ap/results.json','AP results.json'),('ap/pr-curves.csv','PR curve values'),('system-cost/results.json','System results.json'),('system-cost/per-video.csv','System per-video.csv'),('system-cost/equivalence.json',t('在线轨迹等价核验','Online trajectory equivalence')),('correction-cost/results.json','Correction results.json'),('correction-cost/raw.csv',t('192 条操作（含预热）','192 operations including warmup')),('correction-cost/condition-medians.csv','48 condition medians'),('correction-cost/paired-costs.csv','24 paired differences')])+'</ul>'
    return [block('ap',t('独立 YOLO 框与 mask AP','Independent YOLO box and mask AP'),ap_table),block('system-cost',t('正式端到端速度与显存','Formal end-to-end speed and GPU memory'),speed),block('correction-cost',t('一次纠正、整步与后续步开销','Correction, whole-step and following-step cost'),timing),block('sources',t('补测来源与核验','Supplement sources and verification'),sources)]


def page_cards(language):
    t = tr(language)
    entries = [('results', '5 段起步', 'Five-clip start', '同一段的视频、曲线与逐帧错误', 'Video, curve and frame errors for one selected clip'), ('development', '开发 43 段', '43 development clips', '分批基线与 25 个原坐标', 'Batch baselines and 25 original coordinates'), ('validation', '验证 40 段', '40 validation clips', '完整系统与 6 坐标 N/H/R', 'Whole systems and six-coordinate N/H/R'), ('evaluation', '保留 40 段复分析', '40-clip evaluation reanalysis', '已见坐标，单独报告', 'Previously seen coordinates, reported separately'), ('experiments', '先读实验怎么做', 'Read the protocol', 'GT、一次纠正、状态复制与 N/H/R', 'GT, one correction, copied state and N/H/R'), ('program', '从调用关系查实现', 'Trace program calls', '冻结源码、参数与运行记录', 'Frozen source, configuration and run records')]
    return '<div class="release-cards">' + ''.join('<a href="'+href(slug, language)+'"><strong>'+t(z,e)+'</strong><span>'+t(zd,ed)+'</span></a>' for slug,z,e,zd,ed in entries) + '</div>'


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
    replace_chapter('overview', chapter('overview', t('目标检测、分割与跟踪', 'Detection, segmentation and tracking'), notice(language) + '<p class="lead">' + t('从模型职责读到完整基线，再理解外部纠正后的历史保留／重置。当前实测示例统一使用 2026-11-29 版本；指标交互实验仍是明确标注的合成例子。', 'Follow model roles into full baselines, then study retention/reset after an external correction. Empirical illustrations use the 2026-11-29 release; interactive metric labs remain explicitly synthetic.') + '</p><p>' + link('#chapter-1', t('从 YOLO 开始', 'Start with YOLO')) + ' · ' + link('#evidence', t('看当前基线视频与帧', 'Inspect current baseline video/frames')) + ' · ' + link(href('experiments', language), t('阅读受控实验流程', 'Read the controlled protocol')) + '</p>' + glossary(language) + systems(language)))
    lessons = {
        'chapter-1': (t('1. YOLO：目标检测', '1. YOLO: object detection'), '<p>' + t('固定的 yolo11s-seg.pt 对每张 RGB 图像预测类别、矩形框、检测分数和实例 mask。检测不是运动检测，静止目标也可以被识别。Ultralytics 是调用模型的库，PyTorch 是张量和神经网络运行环境；包版本不等于模型代数。', 'The fixed yolo11s-seg.pt predicts classes, rectangles, detection scores and instance masks for each RGB image. Detection is not motion detection: stationary objects can be recognized. Ultralytics provides the model interface; PyTorch runs tensors/neural networks. Package versions differ from model generations.') + '</p><p>' + t('图像按模型需要缩放、填充和归一化后进入网络，预测经类别／分数过滤与 NMS 后保存。同一个冻结检测缓存同时供应 A0 和 B0；本轮复用了该缓存，没有把缓存读取耗时当成检测速度。', 'Images are resized, padded and normalized for the network; predictions are class/score-filtered and processed by NMS. One frozen detector cache supplies A0 and B0. This release reused that cache, so cache-reading job times are not detection speeds.') + '</p><p>' + t('dog · 0.73 · [x1,y1,x2,y2] 表示类别、分数和像素坐标，不表示 73% 像素正确，也不证明是上一帧那只狗。框位置、mask 边界与身份正确性需要分别检查。', 'dog · 0.73 · [x1,y1,x2,y2] gives class, score and pixel coordinates. It does not mean 73% of pixels are correct or establish identity across frames. Inspect boxes, mask boundaries and identity separately.') + '</p>'),
        'chapter-2': (t('2. YOLO：实例分割', '2. YOLO: instance segmentation'), '<p>' + t('每个实例的 mask 是一张二值像素图。模型组合图像特征中的共享 mask 原型和实例系数，处理尺寸与裁剪后得到该实例区域；不是把矩形填满。显示颜色只用于区别实例。', 'Each instance mask is a binary pixel image. The model combines shared image-dependent mask prototypes with instance coefficients, then resizes/crops the result; it does not simply fill a rectangle. Display colors distinguish instances.') + '</p><p>' + t('同一帧中第 i 个框与第 i 张 mask 对应，数组下标不是跨帧 ID。A0 的最终 mask 沿用 YOLO；ByteTrack 只负责运动预测和关联。面积是前景像素数，必须与 GT 比较才知道边界对不对。', 'Within one frame the ith box corresponds to the ith mask; the array index is not a cross-frame ID. A0 retains YOLO masks; ByteTrack handles motion prediction and association. Area counts foreground pixels, and GT is needed to assess boundary accuracy.') + '</p>'),
        'chapter-3': (t('3. ByteTrack：维持身份', '3. ByteTrack: maintaining identity'), '<p>' + t('每条轨迹保存卡尔曼运动估计和不确定性，用预测位置与新检测计算匹配代价，再做全局一对一关联。先匹配高分框，再用合格低分框接续尚未匹配的活动轨迹。卡尔曼预测本身不决定哪个框属于谁。', 'Each track stores Kalman motion estimates and uncertainty. Predicted positions and new detections define costs for global one-to-one association. High-score matching is followed by eligible low-score matching for unmatched active tracks. Kalman prediction alone does not assign detections.') + '</p><p>' + t('短暂失联先保留状态，超过期限删除。本轮保留时钟对齐到 30 个导出步，具体边界见冻结代码。新编号可能来自超时、关联竞争或新建轨迹，不能仅凭换号断言运动预测错误。当前没有外观 ReID 网络，也没有“扔球—追球—返回”的事件推理。', 'Lost state is retained temporarily and deleted after expiry. This release aligns retention to 30 exported steps, with exact boundaries in frozen code. A new ID may result from expiry, association competition or a new track; ID changes alone do not diagnose motion failure. No appearance ReID network or throw–chase–return event reasoning is implemented.') + '</p><p>' + t('H 用新框更新原运动历史；R 以同框重建指定目标状态。自主低分关联仍保留，而外部 t0 纠正要求 score ≥ 0.25。两种门槛用途不同。', 'H updates the original motion history with a new box; R rebuilds the selected target from that same box. Autonomous low-score association remains active, while an external t0 correction requires score ≥ 0.25. These thresholds serve different roles.') + '</p>'),
        'chapter-4': (t('4. SAM 2.1：提示与视觉记忆', '4. SAM 2.1: prompts and visual memory'), '<p>' + t('SAM 2.1 Hiera Tiny 用当前图像特征、空间提示和目标相关视觉记忆生成 mask。框指定“分割这里的对象”，不直接给出类别；本项目类别来自 YOLO。首帧和刷新帧的最终 mask 也由 SAM 生成。', 'SAM 2.1 Hiera Tiny combines current image features, spatial prompts and object-related visual memory to generate masks. A box specifies an object to segment, not a semantic class; classes come from YOLO here. SAM generates final masks on first and refresh frames too.') + '</p><p>' + t('当前教学实测直接采用正式 B0：每 5 个导出步使用 YOLO 框发现／刷新目标，并管理生命周期。旧教学脚本只初始化首帧的做法保留在离线历史产物，不能当作本轮 B0。SAM 的槽位 ID 持续不变也不能证明 mask 没有漂移到背景或其他目标。', 'Current empirical lessons use formal B0: YOLO boxes discover/refresh targets every five exported steps, with lifecycle management. The older first-frame-only lesson remains in offline history and does not represent current B0. A constant SAM slot ID does not prove that its mask has not drifted.') + '</p><p>' + t('H 保留该目标提示、输出和视觉历史再加一次新框；R 清理该目标旧状态后以同一框重建。其他目标与冻结权重不因此重新训练。之后仍执行正常五步刷新，不能把刷新后的自然变化都解释成历史重置收益。', 'H retains the target’s prompts, outputs and visual history while adding one box. R clears its old state and reinitializes from the same box. This does not retrain other targets or frozen weights. Normal five-step refresh continues, so later native changes cannot all be attributed to reset.') + '</p>'),
    }
    for key, (title, text) in lessons.items():
        text += '<p>' + link('#evidence', t('用当前视频、曲线和逐帧诊断对照', 'Compare current video, curves and frame diagnostics')) + ' · ' + link(href('program', language, '#calls'), t('查实际冻结源码调用', 'Inspect frozen source calls')) + ' · ' + link(href('math', language), t('展开数学与实现', 'Explore mathematics and implementation')) + '</p>'
        replace_chapter(key, chapter(key, title, text, True))
    replace_chapter('chapter-7', chapter('chapter-7', t('7. 从自动基线到外部纠正', '7. From automatic baselines to external correction'), '<p>' + t('先完整自动运行，再用 GT 离线检查。这里研究一次送达指定旧 ID 的外部纠正，尚无自动判错／自动纠正策略。', 'Run automatic baselines first, then inspect them offline with GT. We study one external correction routed to a specified original ID; no automatic error-detection/correction policy is implemented.') + '</p>' + protocol(language) + comparisons(language) + release_scope(manifest, language) + unmeasured(language,manifest), True))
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
    manifest = read(output / MARKER)
    if manifest['run'] != RELEASE or manifest['verification']['status'] != 'passed':
        raise ValueError('A verified current manifest is required')
    archive_previous(output)
    catalog = snapshot_catalog(output, manifest)
    from .dataset_page import write_dataset_pages
    write_dataset_pages(output)
    results_js = (WEB / 'results.js').read_text(encoding='utf-8')
    hr_js = (WEB / 'current-hr.js').read_text(encoding='utf-8')
    for language in ('zh', 'en'):
        t = tr(language)
        if manifest.get('supplement'):
            render(output,language,'costs',t('AP 与性能成本：三项补测','AP and performance cost: verified supplementary measurements'),'<p>'+t('保留 40 段／1,425 导出步与原六事件，RTX 3080。AP、系统在线计时与局部纠正操作采用各自明确的边界；这些是已见数据上的测量。','Previously seen 40 evaluation videos/1,425 steps and the original six events on RTX 3080. AP, online system timing and local correction timing use separately defined boundaries.')+'</p>',supplement_blocks(manifest,language))
        intro = '<p class="lead">' + t('完整自动系统 A0/B0 与外部纠正后的 N/H/R 分开阅读。先理解输入、输出和 GT，再沿同一事件查看视频、帧、曲线与错误。', 'Read complete automatic A0/B0 systems separately from N/H/R after external correction. Understand inputs, outputs and GT, then inspect video, frames, curves and errors for the same event.') + '</p>'
        render(output, language, 'index', t('实验项目总览', 'Experiment overview'), intro, [
            block('experiment-route', t('从这里进入', 'Choose a route'), page_cards(language)),
            block('scope', t('本轮范围与验收', 'Release scope and acceptance'), release_scope(manifest, language)),
            block('evidence-summary', t('当前自动基线成绩', 'Current automatic baseline scores'), aggregate_table(manifest, language) + '<p>' + t('各批次单独汇总，不将开发、验证和保留成绩混成一个总分。验证 SAM HOTA 为 55.53，保留复分析为 62.84；这两批 A0 分别为 43.55 和 63.23。', 'Batches are aggregated separately rather than pooling development, validation and evaluation. SAM HOTA is 55.53 on validation and 62.84 on evaluation reanalysis; A0 scores are 43.55 and 63.23 respectively.') + '</p>'),
            block('recovery-results', t('先区分纠正与历史处理', 'Separate correction from history treatment'), comparisons(language) + event_findings(manifest['events'], language)),
            block('pipeline', t('两套自动流程', 'Two automatic pipelines'), systems(language)),
            block('proposal', t('历史提案与当前资料', 'Historical proposal and current documents'), '<p>' + link(href('documents', language, '#proposal'), t('阅读历史提案；当前结果见上方新版入口', 'Read the historical proposal; current results are linked above')) + '</p>'),
            block('next', t('完成状态与补测', 'Completed measurements'), unmeasured(language,manifest) + limits(language))])

        dev5 = next(b for b in manifest['batches'] if b['label'] == 'dev5')
        pilot = [v for v in manifest['viewer']['videos'] if v['batch'] == 'dev5']
        render(output, language, 'results', t('5 段基线：视频、曲线与帧诊断', 'Five-clip baselines: video, curves and frame diagnostics'), '<p>' + t('五段共 207 个导出步。选定一段后，视频、当前帧、定位曲线与逐目标错误同步显示。这里是 30 步对齐版自动基线。', 'Five clips contain 207 exported steps. Select a clip to view its video, current frame, localization curve and per-target errors together. These are the aligned-retention automatic baselines.') + '</p>', [
            block('viewer', t('逐段基线联动查看', 'Linked clip explorer'), baseline(manifest, language, pilot, 'results')),
            block('scores', t('完整系统评分', 'Whole-system scores'), score_table(dev5['metrics'], language)),
            block('code', t('冻结源码调用关系', 'Frozen-source call relationships'), call_map(manifest, catalog, language)),
            block('recovery', t('从基线进入纠正实验', 'Continue to controlled correction'), '<p>' + link(href('experiments', language), t('先看 GT 如何参与以及 H/R 如何复制状态', 'Understand GT roles and copied H/R state')) + ' · ' + link(href('recovery', language), t('查看当前开发 N/H/R', 'Inspect current development N/H/R')) + '</p>')], extra_js=results_js)

        for stage, slug in (('development','development'), ('validation','validation'), ('evaluation','evaluation')):
            videos = [v for v in manifest['viewer']['videos'] if v['stage'] == stage]
            events = [e for e in manifest['events'] if e['stage'] == stage]
            label = {'development': t('开发 43 段与 25 坐标', 'Development: 43 clips and 25 coordinates'), 'validation': t('验证 40 段与 6 坐标', 'Validation: 40 clips and six coordinates'), 'evaluation': t('保留 40 段：已见坐标复分析', 'Evaluation: 40 clips, seen-coordinate reanalysis')}[stage]
            scores = aggregate_table(manifest, language) if stage == 'development' else score_table(next(b['metrics'] for b in manifest['batches'] if b['label'] == stage), language)
            if stage == 'development':
                scores = '<p>' + t('开发 5、候选 32、补充 6 是三个保存批次，分别见总表；43 段用于当前开发基线查看，不把逐视频宏平均直接再平均成新总分。', 'Development 5, candidate 32 and reserve 6 are separate saved batches, shown separately below. The 43 clips form the current development viewer; per-video macros are not averaged into an invented overall score.') + '</p>' + scores
            render(output, language, slug, label, '<p>' + t('先读完整系统评分，再按同一段查看视频与错误，最后进入原坐标 N/H/R。', 'Read whole-system scores, inspect a clip and its errors, then explore original-coordinate N/H/R.') + '</p>', [
                block('scope', t('数据与干预范围', 'Data and intervention scope'), '<p>' + str(len(videos)) + t(' 段基线，', ' baseline clips; ') + str(len(events)) + t(' 个原坐标。', ' original coordinates. ') + (t('保留集不是本轮未见盲测；坐标在此前已经检查过。', 'Evaluation is not an unseen blind test in this release; its coordinates were previously inspected.') if stage == 'evaluation' else '') + '</p>'),
                block('baseline', t('自动基线成绩', 'Automatic baseline scores'), scores),
                block('baseline-videos', t('逐段视频、曲线与错误', 'Clip video, curves and errors'), '<span id="viewer"></span>' + baseline(manifest, language, videos, slug)),
                block('findings', t('当前 t0 状态分层', 'Current t0 strata'), event_findings(events, language)),
                block('events', t('同一事件的 N/H/R', 'N/H/R for one event'), hr_explorer(events, language, slug)),
                block('protocol', t('怎样读这项诊断', 'Reading this diagnostic'), comparisons(language) + '<p>' + link(href('experiments', language, '#gt-role'), t('完整流程与 GT 作用', 'Full protocol and GT roles')) + '</p>'),
                block('limits', t('结论边界与测量口径', 'Limits and measurement scope'), limits(language) + unmeasured(language,manifest)),
                block('records', t('验收与数据下载', 'Acceptance and downloads'), downloads(manifest, language))], extra_js=results_js+hr_js)

        events = [e for e in manifest['events'] if e['stage'] == 'development']
        render(output, language, 'recovery', t('开发 N/H/R：25 个原坐标', 'Development N/H/R: 25 original coordinates'), '<p>' + t('本页只展示 30 步对齐版。25 坐标来自 22 段视频，49 个框条件、196 条主干预分支，另 8 条复跑。', 'This page shows the aligned release only: 25 coordinates from 22 videos, 49 box conditions, 196 main intervention branches and eight repeats.') + '</p>', [
            block('design', t('N、H、R 回答什么', 'What N, H and R answer'), comparisons(language)),
            block('findings', t('按新版原生状态分层', 'Strata from current native state'), event_findings(events, language)),
            block('events', t('事件、视频与时间曲线', 'Events, video and temporal curves'), hr_explorer(events, language, 'recovery')),
            block('limits', t('结论与限制', 'Interpretation and limits'), limits(language)),
            block('records', t('来源与验收', 'Sources and acceptance'), downloads(manifest, language))], extra_js=hr_js)

        render(output, language, 'experiments', t('外部纠正后：保留还是重置历史？', 'After external correction: retain or reset history?'), '<p class="lead">' + t('本实验模拟一次明确送达指定目标的外部纠正，研究保留或重置历史对后续跟踪的影响；尚未实现自动判错或自动纠正策略。', 'We simulate one external correction explicitly delivered to a target and study subsequent tracking with retained or reset history. Automatic error-detection/correction policies are not implemented.') + '</p>', [
            block('terms', t('先认识输出和状态', 'Outputs and state'), glossary(language)),
            block('baselines', t('先完整运行自动基线', 'Run complete automatic baselines first'), systems(language)),
            block('logic', t('从完整 N 到纠正后评分', 'From complete N to post-correction scoring'), protocol(language)),
            block('gt-role', t('GT、框坐标、选框和旧 ID', 'GT, coordinates, selection and original IDs'), boxes(language)),
            block('selection', t('原坐标与当前状态', 'Original coordinates and current state'), '<p>' + t('本轮沿用已确认的 25＋6＋6 原坐标，并按新版完整 N 重新核对状态、锚点与 t0 标签。持续失败标签要求此前有连续 3 步正确，最近连续 3 个 GT 可见导出步固定原 ID 的 mask IoU < 0.5（无输出也算失败）。稳定／短暂失败／近期不稳须分别报告；不能因为旧标题含 failure 就沿用旧结论。', 'This release retains the confirmed 25+6+6 original coordinates and rechecks state, anchors and t0 labels against current complete N. Persistent failure requires three prior consecutive correct steps and three latest consecutive GT-visible steps with original-ID mask IoU < 0.5, including absent outputs. Report maintenance, transient failure and recent instability separately; historical failure titles do not determine current labels.') + '</p><p>' + t('筛选读取未来 30 步 GT 可见性，因此不是完全不使用未来信息。它不按未来原生预测成绩或 H/R 胜负选择时刻。状态已删的时刻不能虚构保留分支；参考框条件与无合格 YOLO 框的例外单独标明。', 'Selection reads future GT visibility for the 30-step window, so it does use future annotation information. It does not select times by future native scores or H/R winners. Deleted state cannot support an invented retention branch; reference-only cases without an eligible YOLO box are labeled separately.') + '</p>'),
            block('walkthrough', t('复制前史，再做一次纠正', 'Copy history, then correct once'), protocol(language)),
            block('matrix', t('N/H/R 与差值方向', 'N/H/R and difference direction'), comparisons(language)),
            block('case-study', t('一个当前实例：验证 2783 / GT1', 'A current example: validation 2783 / GT1'), '<p>' + t('t0=21；A0 当前为持续失败，B0 为维持。SAM 在两种框来源的 30 步 N/H/R 都为 30/30/30，不能把此例解释成新纠正恢复收益。先从完整视频看 t0 前后，再对照事件的固定旧 ID、框和读数。', 'At t0=21, A0 is currently persistent_failure and B0 maintenance. SAM has 30/30/30 correct steps for N/H/R with both box sources, so this case does not show a new correction-recovery benefit. Inspect the complete video around t0, then compare the event’s original ID, box and readouts.') + '</p><p>' + link(href('validation', language, '?video=2783&frame=21&hrEvent=validation-01&hrBox=yolo#events'), t('打开这个新版实例', 'Open this current example')) + '</p>'),
            block('readouts', t('怎样判断恢复', 'How recovery is assessed'), comparisons(language)),
            block('scope', t('当前已完成范围', 'Completed current scope'), release_scope(manifest, language)),
            block('sources', t('证据与未测项目', 'Evidence and unmeasured items'), downloads(manifest, language) + unmeasured(language,manifest))])

        code = call_map(manifest, catalog, language)
        render(output, language, 'program', t('程序流程与冻结源码调用', 'Program flow and frozen-source calls'), '<p>' + t('沿 RGB → 缓存 YOLO → A0/B0 → GT 评分阅读。受控 H/R 有独立的离线 GT 路径，不能与自动基线混为一谈。', 'Follow RGB → cached YOLO → A0/B0 → GT scoring. Controlled H/R has a separate offline GT path from the automatic baselines.') + '</p>', [
            block('map', t('输入、模型与状态', 'Inputs, models and state'), systems(language)),
            block('steps', t('自动推理与 GT 的边界', 'Automatic inference and GT boundary'), boxes(language)),
            block('calls', t('文件、函数和调用层级', 'Files, functions and call hierarchy'), code),
            block('evidence', t('从输出查当前证据', 'Trace outputs to current evidence'), page_cards(language)),
            block('recovery', t('H/R 独立调用链', 'Separate H/R call chain'), protocol(language) + '<p><code>aligned_events.py → recovery.py → recovery_events.py → recovery_engines.py → recovery_state.py → recovery_metrics.py → recovery_report.py</code></p><p>' + t('箭头表示职责阅读顺序；实际函数调用和行号见上方冻结源码树。事件复核使用 eligibility 的新版 new_labels、anchors 与 pre_correction_history，不执行代码。', 'The sequence is a responsibility reading order; actual function calls and line numbers are in the frozen-source tree above. Event review reads current new_labels, anchors and pre_correction_history from eligibility; viewing the site does not execute them.') + '</p>'),
            block('criteria', t('纠正与恢复判据', 'Correction and recovery criteria'), comparisons(language)),
            block('support', t('运行记录与源码校验', 'Run records and source verification'), downloads(manifest, language) + '<p>' + link(PREFIX+'batches/dev5/config.json', t('30 步固定配置', 'Frozen 30-step configuration')) + ' · ' + link(PREFIX+'batches/dev5/summary.json', t('环境、固定权重与源码哈希', 'Environment, fixed weights and source hashes')) + '</p>'),
            block('next', t('补测与范围', 'Supplementary measurement scope'), unmeasured(language,manifest))])

        render(output, language, 'runs', t('当前运行记录、验收与下载', 'Current run records, acceptance and downloads'), '<p><code>' + RELEASE + '</code> · passed · RTX 3080</p>', [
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
            block('proposal', t('历史方案原文', 'Historical proposal'), '<p class="notice">' + t('以下是历史计划，不能据此认定 AP／性能测量已经完成。', 'This is a historical plan; it does not establish that AP/performance measurements are complete.') + '</p><p>' + link(proposal['pdf'], t('打开提案 PDF', 'Open proposal PDF')) + ' · ' + link(proposal['source'], t('提案原始文本', 'Proposal source text')) + '</p><details><summary>' + t('展开历史提案', 'Read historical proposal') + '</summary>' + proposal['html'] + '</details>'),
            block('team-assets', t('当前证据边界', 'Current evidence limits'), limits(language) + unmeasured(language,manifest))])

        # Old auxiliary experiments are no longer current result-bearing pages.
        for slug in ('recovery-long','recovery-cohort','recovery-natural'):
            render(output, language, slug, t('当前结果入口已统一', 'Current result entry points are consolidated'), '<p>' + t('此旧入口涉及的历史辅助条件不属于本轮当前展示。原始离线产物保留；继续查看新版 30 步主实验。', 'Historical auxiliary conditions from this old entry are outside the current release display. Offline artifacts are retained; continue with the current 30-step main study.') + '</p>', [block('current', t('进入当前结果', 'Open current results'), page_cards(language))])

        from .study_math import content as mathematics
        from .study_history import content as history
        for slug, builder in (('math', mathematics), ('research', history)):
            title, introduction, sections = builder(language, href('handbook', language))
            render(output, language, slug, title, introduction, sections)
        write_handbook(output, manifest, language)

    # Dataset previews remain GT-only; append the new original-GT verification.
    for language in ('zh','en'):
        path = output / href('dataset', language)
        html = path.read_text(encoding='utf-8')
        extra = notice(language) + '<p>' + tr(language)('这里的帧查看器只展示原始 RGB／GT，不是旧版模型预测。当前 123 段输入另经原始 GT 复核；保留坐标本轮属于已见数据复分析。', 'This frame viewer shows original RGB/GT, not historical model predictions. The current 123 input clips also passed original-GT verification; evaluation coordinates are seen-data reanalysis in this release.') + ' ' + link(PREFIX+'records/original-gt-verification.json', tr(language)('查看复核记录','Inspect verification')) + '</p>'
        html = html.replace('</h1>', '</h1>' + extra, 1)
        path.write_text(html, encoding='utf-8')
    write_json(output / 'current-results/build.json', {'release': RELEASE, 'languages':['zh','en'], 'baseline_clips':123, 'baseline_frames':4946, 'hr_coordinates':37, 'hr_box_conditions':73, 'main_branches':292, 'repeat_branches':24, 'local_only':True, 'scientific_runs_modified':False})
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
    paths={MARKER,'current-results/build.json','current-results/public-files.json'}
    paths.update(manifest['prefix']+name for name in manifest['files'])
    paths.update(manifest.get('supplement',{}).get('files',{}))
    slugs=('index','results','development','recovery','validation','evaluation','experiments','program','runs','documents','math','research','handbook','dataset','recovery-long','recovery-cohort','recovery-natural')
    if manifest.get('supplement'):slugs+=('costs',)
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
    write_json(output/'current-results/public-files.json',{'release':RELEASE,'supplement':manifest.get('supplement',{}).get('run'),'files':sorted(paths),'historical_artifacts':'retained offline, excluded from HTTP service'})


