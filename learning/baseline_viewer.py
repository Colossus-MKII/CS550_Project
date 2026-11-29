"""One selected saved baseline: video, frame, curve and diagnostics together."""
from html import escape
import math

from .study import pick


NAMES = {'person': '人', 'dog': '狗', 'cat': '猫', 'horse': '马', 'car': '汽车'}


def localization_curve(video, prefix, language):
    """Plot the already-saved localization values; no evaluation or inference."""
    t = lambda zh, en: pick(language, zh, en)
    n = video['frames']
    rows = [video.get(method, []) for method in ('A0', 'B0')]
    if not all(len(values) == n and all(isinstance(row.get('mean_best_mask_iou'), (int, float)) and math.isfinite(row['mean_best_mask_iou']) for row in values) for values in rows):
        return f'<img src="{prefix}{video["id"]}/iou-curve.png" alt="{t("已保存的定位 IoU 曲线", "Saved localization IoU curve")}">'
    lines = []
    for method, values in zip(('A0', 'B0'), rows):
        points = ' '.join(f'{48 + 570*i/max(1,n-1):.3f},{178 - 150*row["mean_best_mask_iou"]:.3f}' for i, row in enumerate(values))
        lines.append(f'<polyline class="baseline-line baseline-line-{method}" points="{points}"></polyline>')
    grid = ''.join(f'<line class="baseline-grid" x1="48" x2="618" y1="{178-150*v}" y2="{178-150*v}"></line><text x="38" y="{182-150*v}" text-anchor="end">{v:g}</text>' for v in (0, .5, 1))
    return f'''<svg class="baseline-curve" data-curve-video="{video['id']}" viewBox="0 0 640 220" role="img" aria-label="{t('A0/B0 平均定位 IoU；点击曲线可选帧，键盘可使用下方帧滑块', 'A0/B0 mean localization IoU; click to select a frame or use the frame slider with a keyboard')}">
{grid}{''.join(lines)}<line class="baseline-curve-cursor" x1="48" x2="48" y1="22" y2="182"></line><circle class="baseline-point baseline-line-A0" data-curve-method="A0" cx="48" cy="178" r="4"></circle><circle class="baseline-point baseline-line-B0" data-curve-method="B0" cx="48" cy="178" r="4"></circle>
<text x="48" y="207">0</text><text x="618" y="207" text-anchor="end">{n-1}</text><text x="333" y="207" text-anchor="middle">{t('导出帧编号（从 0 开始）', 'Exported frame index (zero-based)')}</text></svg>'''


def unified_viewer(manifest, language, review_links, reading_guide):
    t = lambda zh, en: pick(language, zh, en)
    videos, prefix = manifest['viewer']['videos'], manifest['prefix']
    first = videos[0]
    options = ''.join(f'<option value="{v["id"]}">{v["id"]} · {escape(v["focus"] if language == "en" else NAMES.get(v["focus"], v["focus"]))} · {v["frames"]} {t("帧", "frames")}</option>' for v in videos)
    panels = []
    for index, video in enumerate(videos):
        key = str(video['id'])
        panels.append(f'''<article id="video-{key}" class="baseline-case" data-baseline-panel="{key}"{'' if index == 0 else ' hidden'}>
<h3>{t('视频', 'Video')} {key} · {escape(video['focus'] if language == 'en' else NAMES.get(video['focus'], video['focus']))}</h3>
<p class="small">{video['frames']} {t('个导出帧', 'exported frames')} · 0–{video['frames']-1} · <a href="{prefix}{key}/comparison.mp4">{t('打开本段视频', 'Open this clip')}</a></p>
<div class="baseline-curve-heading"><strong>{t('本段定位曲线', 'Localization in this clip')}</strong><span class="baseline-curve-legend"><span class="baseline-label-A0">A0</span><span class="baseline-label-B0">B0</span></span></div>
{localization_curve(video, prefix, language)}
<p class="small baseline-curve-note">{t('竖线对应当前帧；点击曲线可暂停并选帧。曲线只看平均定位 IoU，误检和身份问题见下方。', 'The cursor marks the current frame; click the curve to pause and select. This is mean localization IoU; inspect errors and identities below.')}</p>
<p class="review-frame-label">{t('复查此段 · 点击同步暂停视频并定位错误帧', 'Review this clip · pause and align video and frame diagnostics')}</p>
{review_links(video, language)}</article>''')
    fallback = ''.join(f'<li>{video["id"]} · <a href="{prefix}{video["id"]}/comparison.mp4">{t("视频", "Video")}</a> · <a href="{prefix}{video["id"]}/iou-curve.png">{t("曲线", "Curve")}</a></li>' for video in videos)
    return f'''<span id="curves" class="baseline-bookmark" aria-hidden="true"></span>
<p>{t('先选择一段视频，再沿同一帧对照画面、曲线和错误。播放时当前帧自动跟随；点击复查帧、曲线或帧控件都会暂停并同步定位。', 'Select a clip, then compare its picture, curve and errors at the same frame. Playback follows the current frame; review links, the curve and frame controls pause and align the views.')}</p>
<div class="baseline-workbench" id="baseline-workbench" aria-busy="true">
<div id="viewer-controls" class="baseline-toolbar" hidden><label for="video-select">{t('选择基线视频', 'Baseline clip')}</label><select id="video-select">{options}</select><span class="small">{t('5 fps 为浏览速度；帧号从 0 开始', '5 fps is browsing speed; frame indices start at 0')}</span></div>
<div class="baseline-inspection-layout">
<div class="baseline-media-column">
<div class="baseline-view-modes" role="group" aria-label="{t('观看方式', 'Viewing mode')}"><button type="button" data-baseline-mode="playback" aria-pressed="true">{t('整段播放', 'Full video')}</button><button type="button" data-baseline-mode="frames" aria-pressed="false">{t('逐帧查看', 'Frame by frame')}</button></div>
<div class="baseline-stage" id="baseline-stage"><video id="baseline-video" controls playsinline preload="none" poster="{prefix}{first['id']}/visuals/00000.jpg" src="{prefix}{first['id']}/comparison.mp4"></video><img id="frame-image" src="{prefix}{first['id']}/visuals/00000.jpg" alt="{t('当前帧六格图：RGB、GT、A0/B0 预测与像素错误', 'Current six-panel frame: RGB, GT, A0/B0 predictions and pixel errors')}" hidden><div id="baseline-loading" class="baseline-loading" hidden>{t('正在载入所选视频…', 'Loading the selected clip…')}</div></div>
<div class="baseline-frame-controls"><div class="baseline-frame-actions"><button id="prev" type="button">{t('上一帧', 'Previous')}</button><button id="next" type="button">{t('下一帧', 'Next')}</button><output id="position" aria-live="polite">0 / {first['frames']-1}</output><a id="baseline-frame-source" href="{prefix}{first['id']}/visuals/00000.jpg">{t('放大当前帧', 'Open current frame')}</a></div><label for="frame-range" class="small">{t('同一帧：联动视频、曲线与诊断', 'Shared frame: video, curve and diagnostics')}</label><input id="frame-range" type="range" min="0" max="{first['frames']-1}" value="0"></div>
<p id="frame-status" class="small" role="status">{t('正在载入当前帧…', 'Loading current frame…')}</p><p id="baseline-media-status" class="small" role="status"></p>
<details class="baseline-panel-guide"><summary>{t('六格画面怎么看？', 'How to read the six panels')}</summary><p class="small">{t('上排：原图 / GT；中排：A0 预测 / 像素错误；下排：B0 预测 / 像素错误。GT 身份为 channel+1，预测 ID 独立编号；结合右侧诊断表判断匹配关系。', 'Top: RGB / GT; middle: A0 / pixel errors; bottom: B0 / pixel errors. GT identity is channel+1; predicted IDs are independently assigned. Use the diagnostic table to inspect their matches.')}</p><p class="results-legend"><span style="--color:#3c964b">{t('同类前景覆盖', 'Covered foreground')}</span><span style="--color:#2d7df5">{t('漏掉的 GT', 'Missing GT')}</span><span style="--color:#f04632">{t('额外／错类像素', 'Extra/wrong-class pixels')}</span></p></details>
</div>
<div class="baseline-evidence-column">{''.join(panels)}
<section class="baseline-frame-diagnostics" aria-label="{t('当前帧错误诊断', 'Current frame diagnostics')}"><h3>{t('当前帧的错误与匹配', 'Errors and matches in this frame')} <span id="diagnostic-frame"></span></h3><div id="frame-summary" class="baseline-frame-summary"></div><p id="baseline-events" class="small"></p>
<details open class="baseline-target-details"><summary>{t('逐目标匹配与诊断', 'Per-target matches and diagnostics')}</summary><div class="table-wrap" id="diagnostic-table" hidden><table><thead><tr>{''.join('<th>'+value+'</th>' for value in [t('方法', 'Method'),t('GT / 类别', 'GT / class'),t('预测 ID', 'Prediction ID'),t('mask IoU', 'Mask IoU'),t('诊断', 'Diagnosis')])}</tr></thead><tbody id="diagnostic-rows"></tbody></table></div><p class="small">{t('匹配门限为 mask IoU ≥ 0.5。匹配 ID 变化是逐帧诊断标记；正式 IDSW 见整段评分。YOLO 框与 mask 的细节可从下方代码导读继续查。', 'Matches use mask IoU ≥ 0.5. Match-ID changes are frame diagnostic flags; official IDSW is in the full-clip scores. Follow the code guide below for YOLO-box and mask details.')}</p></details></section>
</div></div></div>
<details class="baseline-selection-guide"><summary>{t('复查帧怎样选？', 'How are review frames chosen?')}</summary><p class="small">{t('沿用已保存的列表：将 A0/B0 每帧的漏检数、误检数、3 倍匹配 ID 变化标记数相加，取最高的 3 帧；并列时较早帧优先。帧 7 即第 8 张导出图。', 'Use the saved list: add A0/B0 missed and extra predictions plus three times their match-ID change flags, then take the top three; earlier frames break ties. Frame 7 is the eighth exported image.')}</p></details>
<details class="baseline-code-guide"><summary>{t('从画面中的错误追到代码', 'Trace an error from the picture to the code')}</summary>{reading_guide}</details>
<noscript><p>{t('开启 JavaScript 可联动切换样本和帧；以下是五段已保存视频和曲线。', 'Enable JavaScript for linked clip/frame selection. Saved videos and curves:')}</p><ul>{fallback}</ul></noscript>'''
