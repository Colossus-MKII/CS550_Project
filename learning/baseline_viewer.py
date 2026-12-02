"""One selected saved baseline: video, frame, curve and diagnostics together."""
from html import escape
import math

from .study import pick


NAMES = {'person': '人', 'dog': '狗', 'cat': '猫', 'horse': '马', 'car': '汽车'}


def clip_findings(video, manifest, language):
    """Explain the selected clip from its saved per-video/category scores."""
    t = lambda zh, en: pick(language, zh, en)
    batch = next((b for b in manifest.get('batches', []) if b['label'] == video.get('batch')), None)
    metrics = batch['metrics'] if batch else manifest.get('extension', {}).get('metrics', {}).get(str(video['id']), {})
    focus = video['focus']
    scores = {method: metrics.get(method, {}).get('per_video', {}).get(str(video['id']), {}).get(focus, {}).get('scores') for method in ('A0', 'B0')}
    if not all(scores.values()):
        return ''
    category = focus if language == 'en' else NAMES.get(focus, focus)
    fields = ('HOTA', 'IDF1', 'FP', 'FN', 'IDSW')
    rows = ''.join('<tr data-clip-model="' + method + '"><th>' + method + '</th>' + ''.join('<td>' + (f'{scores[method][k]*100:.2f}' if k in ('HOTA', 'IDF1') else str(scores[method][k])) + '</td>' for k in fields) + '</tr>' for method in ('A0', 'B0'))
    def quality(key):
        a, b = (round(scores[m][key]*100, 2) for m in ('A0','B0'))
        return key + ' ' + (t('在显示精度下相同', 'ties at the displayed precision') if a == b else (('A0' if a > b else 'B0') + t(' 较高', ' is higher')))
    comparisons = []
    for key, zh, en in [('FN','漏检','misses'), ('FP','误检','false positives'), ('IDSW','身份切换','identity switches')]:
        a, b = (scores[m][key] for m in ('A0','B0'))
        comparisons.append(t(zh + ('相同' if a == b else '更少' if b < a else '更多'), en + (' are unchanged' if a == b else ' are fewer' if b < a else ' are more numerous')))
    prefix = video.get('asset_prefix', manifest['prefix'])
    source = prefix + 'batches/' + batch['label'] + '/metrics.json' if batch else manifest.get('replication', {}).get('index')
    source_link = ' <a href="' + source + '">' + t('核对本段评分来源', 'Inspect saved score source') + '</a>' if source else ''
    return '<aside class="baseline-clip-findings" data-clip-findings="' + str(video['id']) + '"><h4>' + t('本段结果与结论', 'Results and interpretation for this clip') + ' · ' + category + '</h4><p class="small">' + t('以下读取本视频的该类别评分；对应当前六格画面，切换视频时同步切换。', 'Saved category-specific scores for this video, aligned with its six panels and switched with the clip.') + '</p><div class="table-wrap"><table><thead><tr><th>' + t('系统','System') + '</th>' + ''.join('<th>' + f + '</th>' for f in fields) + '</tr></thead><tbody>' + rows + '</tbody></table></div><p>' + quality('HOTA') + t('；','; ') + quality('IDF1') + t('。','. ') + t('B0 相对 A0：', 'B0 compared with A0: ') + t('、', '; ').join(comparisons) + t('。','.') + '</p><p class="small">' + t('曲线只看忽略身份的定位 IoU，不能代替这些整段评分。这里比较两套完整系统，不能仅凭该差异断言保留或重置历史更好。', 'The curve shows identity-agnostic localization IoU, not these full-clip scores. This compares whole systems; the difference alone does not establish a retain/reset effect.') + source_link + '</p></aside>'


def localization_curve(video, prefix, language):
    """Plot the already-saved localization values; no evaluation or inference."""
    t = lambda zh, en: pick(language, zh, en)
    n = video['frames']
    rows = [video.get(method, []) for method in ('A0', 'B0')]
    if not all(len(values) == n and all('mean_best_mask_iou' in row and (row['mean_best_mask_iou'] is None or isinstance(row['mean_best_mask_iou'], (int, float)) and math.isfinite(row['mean_best_mask_iou'])) for row in values) for values in rows):
        return f'<img src="{prefix}{video["id"]}/iou-curve.png" alt="{t("已保存的定位 IoU 曲线", "Saved localization IoU curve")}">'
    lines = []
    for method, values in zip(('A0', 'B0'), rows):
        segments=[];current=[]
        for i,row in enumerate(values):
            value=row['mean_best_mask_iou']
            if value is None:
                if current:segments.append(current);current=[]
            else:current.append(f'{48 + 570*i/max(1,n-1):.3f},{178 - 150*value:.3f}')
        if current:segments.append(current)
        for segment in segments:
            points=' '.join(segment)
            lines.append(f'<polyline class="baseline-line baseline-line-{method}" points="{points}"></polyline>')
            if len(segment)==1:
                x,y=segment[0].split(',')
                lines.append(f'<circle class="baseline-point baseline-line-{method}" cx="{x}" cy="{y}" r="2"></circle>')
    grid = ''.join(f'<line class="baseline-grid" x1="48" x2="618" y1="{178-150*v}" y2="{178-150*v}"></line><text x="38" y="{182-150*v}" text-anchor="end">{v:g}</text>' for v in (0, .5, 1))
    return f'''<svg class="baseline-curve" data-curve-video="{video['id']}" viewBox="0 0 640 220" role="img" aria-label="{t('A0/B0 平均定位 IoU；点击曲线可选帧，键盘可使用下方帧滑块', 'A0/B0 mean localization IoU; click to select a frame or use the frame slider with a keyboard')}">
{grid}{''.join(lines)}<line class="baseline-curve-cursor" x1="48" x2="48" y1="22" y2="182"></line><circle class="baseline-point baseline-line-A0" data-curve-method="A0" cx="48" cy="178" r="4"></circle><circle class="baseline-point baseline-line-B0" data-curve-method="B0" cx="48" cy="178" r="4"></circle>
<text x="48" y="207">0</text><text x="618" y="207" text-anchor="end">{n-1}</text><text x="333" y="207" text-anchor="middle">{t('导出帧编号（从 0 开始）', 'Exported frame index (zero-based)')}</text></svg>'''


def unified_viewer(manifest, language, review_links, reading_guide):
    t = lambda zh, en: pick(language, zh, en)
    videos, prefix = manifest['viewer']['videos'], manifest['prefix']
    first = videos[0]
    first_prefix = first.get('asset_prefix', prefix)
    identity_tools = ''
    identity_layer = ''
    if manifest.get('id_boxes'):
        identity_tools = f'''<div class="baseline-id-tools"><label for="baseline-id-target">{t('高亮目标 ID', 'Highlight target ID')}</label><select id="baseline-id-target"></select><span id="baseline-id-readout"></span><button type="button" id="baseline-id-fullscreen" hidden>{t('全屏对照', 'Fullscreen comparison')}</button></div>'''
        identity_layer = '<div class="identity-layer" id="baseline-id-layer" aria-hidden="true"></div>'
    options = ''.join(f'<option value="{v["id"]}">{v["id"]} · {escape(v["focus"] if language == "en" else NAMES.get(v["focus"], v["focus"]))} · {v["frames"]} {t("帧", "frames")}</option>' for v in videos)
    panels = []
    for index, video in enumerate(videos):
        key = str(video['id'])
        video_prefix = video.get('asset_prefix', prefix)
        panels.append(f'''<article id="video-{key}" class="baseline-case" data-baseline-panel="{key}"{'' if index == 0 else ' hidden'}>
<h3>{t('视频', 'Video')} {key} · {escape(video['focus'] if language == 'en' else NAMES.get(video['focus'], video['focus']))}</h3>
<p class="small">{video['frames']} {t('个导出帧', 'exported frames')} · 0–{video['frames']-1} · <a href="{video_prefix}{key}/comparison.mp4">{t('打开本段视频', 'Open this clip')}</a></p>
<div class="baseline-curve-heading"><strong>{t('本段定位曲线', 'Localization in this clip')}</strong><span class="baseline-curve-legend"><span class="baseline-label-A0">A0</span><span class="baseline-label-B0">B0</span></span></div>
{localization_curve(video, video_prefix, language)}
<p class="small baseline-curve-note">{t('竖线对应当前帧；点击曲线可暂停并选帧。曲线只看忽略身份的平均定位 IoU，误检和身份问题见下方。本实验类别无可见 GT 的帧没有平均 IoU，曲线断开、读数显示“—”，不画成 0。', 'The cursor marks the current frame; click the curve to pause and select. This is identity-agnostic mean localization IoU; inspect errors and identities below. Frames without visible GT in the experiment classes have undefined mean IoU: leave a gap and show “—”, rather than zero.')}</p>
<p class="review-frame-label">{t('复查此段 · 点击同步暂停视频并定位错误帧', 'Review this clip · pause and align video and frame diagnostics')}</p>
{review_links(video, language)}{clip_findings(video, manifest, language)}</article>''')
    fallback = ''.join(f'<li>{video["id"]} · <a href="{video.get("asset_prefix", prefix)}{video["id"]}/comparison.mp4">{t("视频", "Video")}</a> · <a href="{video.get("asset_prefix", prefix)}{video["id"]}/iou-curve.png">{t("曲线", "Curve")}</a></li>' for video in videos)
    return f'''<span id="curves" class="baseline-bookmark" aria-hidden="true"></span>
<p>{t('先选择一段视频，再沿同一帧对照画面、曲线和错误。播放时当前帧自动跟随；点击复查帧、曲线或帧控件都会暂停并同步定位。', 'Select a clip, then compare its picture, curve and errors at the same frame. Playback follows the current frame; review links, the curve and frame controls pause and align the views.')}</p>
<div class="baseline-workbench" id="baseline-workbench" aria-busy="true">
<div id="viewer-controls" class="baseline-toolbar" hidden><label for="video-select">{t('选择基线视频', 'Baseline clip')}</label><select id="video-select">{options}</select><span class="small">{t('5 fps 为浏览速度；帧号从 0 开始', '5 fps is browsing speed; frame indices start at 0')}</span></div>
<div class="baseline-inspection-layout">
<div class="baseline-media-column">
<div class="baseline-id-player" id="baseline-id-player">
<div class="baseline-view-modes" role="group" aria-label="{t('观看方式', 'Viewing mode')}"><button type="button" data-baseline-mode="playback" aria-pressed="true">{t('整段播放', 'Full video')}</button><button type="button" data-baseline-mode="frames" aria-pressed="false">{t('逐帧查看', 'Frame by frame')}</button></div>
{identity_tools}
<div class="baseline-stage" id="baseline-stage"><video id="baseline-video" controls playsinline preload="none" poster="{first_prefix}{first['id']}/visuals/00000.jpg" src="{first_prefix}{first['id']}/comparison.mp4"></video><img id="frame-image" src="{first_prefix}{first['id']}/visuals/00000.jpg" alt="{t('当前帧六格图：RGB、GT、A0/B0 预测与像素错误', 'Current six-panel frame: RGB, GT, A0/B0 predictions and pixel errors')}" hidden>{identity_layer}<div id="baseline-loading" class="baseline-loading" hidden>{t('正在载入所选视频…', 'Loading the selected clip…')}</div></div>
<div class="baseline-frame-controls"><div class="baseline-frame-actions"><button id="prev" type="button">{t('上一帧', 'Previous')}</button><button id="next" type="button">{t('下一帧', 'Next')}</button><output id="position" aria-live="polite">0 / {first['frames']-1}</output><a id="baseline-frame-source" href="{first_prefix}{first['id']}/visuals/00000.jpg">{t('放大当前帧', 'Open current frame')}</a></div><label for="frame-range" class="small">{t('同一帧：联动视频、曲线与诊断', 'Shared frame: video, curve and diagnostics')}</label><input id="frame-range" type="range" min="0" max="{first['frames']-1}" value="0"></div>
</div><p id="frame-status" class="small" role="status">{t('正在载入当前帧…', 'Loading current frame…')}</p><p id="baseline-media-status" class="small" role="status"></p>
<details class="baseline-panel-guide"><summary>{t('六格画面怎么看？', 'How to read the six panels')}</summary><p class="small">{t('上排：原图 / GT；中排：A0 预测 / 像素错误；下排：B0 预测 / 像素错误。GT 身份为 channel+1，预测 ID 独立编号；结合右侧诊断表判断匹配关系。', 'Top: RGB / GT; middle: A0 / pixel errors; bottom: B0 / pixel errors. GT identity is channel+1; predicted IDs are independently assigned. Use the diagnostic table to inspect their matches.')}</p><p class="results-legend"><span style="--color:#3c964b">{t('同类前景覆盖', 'Covered foreground')}</span><span style="--color:#2d7df5">{t('漏掉的 GT', 'Missing GT')}</span><span style="--color:#f04632">{t('额外／错类像素', 'Extra/wrong-class pixels')}</span></p></details>
</div>
<div class="baseline-evidence-column">{''.join(panels)}
<section class="baseline-frame-diagnostics" aria-label="{t('当前帧错误诊断', 'Current frame diagnostics')}"><h3>{t('当前帧的错误与匹配', 'Errors and matches in this frame')} <span id="diagnostic-frame"></span></h3><div id="frame-summary" class="baseline-frame-summary"></div><p id="baseline-events" class="small"></p>
<details open class="baseline-target-details"><summary>{t('逐目标匹配与诊断', 'Per-target matches and diagnostics')}</summary><div class="table-wrap" id="diagnostic-table" hidden><table><thead><tr>{''.join('<th>'+value+'</th>' for value in [t('方法', 'Method'),t('GT / 类别', 'GT / class'),t('预测 ID', 'Prediction ID'),t('mask IoU', 'Mask IoU'),t('诊断', 'Diagnosis')])}</tr></thead><tbody id="diagnostic-rows"></tbody></table></div><p class="small">{t('匹配门限为 mask IoU ≥ 0.5。匹配 ID 变化是逐帧诊断标记；正式 IDSW 见整段评分。YOLO 框与 mask 的细节可从下方代码导读继续查。', 'Matches use mask IoU ≥ 0.5. Match-ID changes are frame diagnostic flags; official IDSW is in the full-clip scores. Follow the code guide below for YOLO-box and mask details.')}</p></details></section>
</div></div></div>
<details class="baseline-selection-guide"><summary>{t('复查帧怎样选？', 'How are review frames chosen?')}</summary><p class="small">{t('沿用已保存的列表：将 A0/B0 每帧的漏检数、误检数、3 倍匹配 ID 变化标记数相加，取最高的 3 帧；并列时较早帧优先。帧 7 即第 8 张导出图。', 'Use the saved list: add A0/B0 missed and extra predictions plus three times their match-ID change flags, then take the top three; earlier frames break ties. Frame 7 is the eighth exported image.')}</p></details>
<details class="baseline-code-guide"><summary>{t('从画面中的错误追到代码', 'Trace an error from the picture to the code')}</summary>{reading_guide}</details>
<noscript><p>{t('开启 JavaScript 可联动切换样本和帧；以下是五段已保存视频和曲线。', 'Enable JavaScript for linked clip/frame selection. Saved videos and curves:')}</p><ul>{fallback}</ul></noscript>'''
