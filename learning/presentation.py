"""Build the two local versions of the presentation from the site's saved evidence."""
from html import escape
import re
import shutil

from .comparison_chart import baseline_error_chart
from .current_release import ROOT, digest, read
from .current_site import href, script_data, tr
from .matched_results import accuracy_lead, clip_weighted_accuracy, coordinates, matched_measurements, paired_accuracy_chart
from .navigation import workspace_switcher
from .study import WEB


CAT_RUN = "jd-2689-presentation-20261201-3080"
CAT_MEDIA = "current-results/" + CAT_RUN + "/"


def render_presentation(output, manifest):
    cat_run = ROOT / 'experiments/runs' / CAT_RUN
    proof = read(cat_run / 'verification.json')
    if proof['status'] != 'passed' or proof['clip'] != 2689:
        raise ValueError('Clip 2689 reproduction failed verification')
    cat = read(cat_run / 'presentation-data.json')
    if digest(cat_run / 'presentation-data.json') != proof['files']['presentation-data.json']:
        raise ValueError('Clip 2689 frame data differs from the verified recording')
    (output / CAT_MEDIA).mkdir(parents=True, exist_ok=True)
    for name in ('sam-cat-dual-id.mp4', 'poster.jpg'):
        asset = cat_run / 'media' / name
        if digest(asset) != proof['files']['media/' + name]:
            raise ValueError(f'Clip 2689 media differs from the verified recording: {name}')
        shutil.copyfile(asset, output / CAT_MEDIA / name)
    team = output / "current-results/team"
    matched_count, shared_results = matched_measurements(output, manifest)
    matched_rates = [(model, box, (m4, rtx)) for model, box, m4, rtx, _ in shared_results]
    metrics = read(team / "christina/metrics.json")
    sign = read(team / "christina/sign-test-recomputed.json")
    boot = read(team / "christina/bootstrap-recomputed.json")["results"]["HOTA"]
    jingdi_tables = read(team / "jingdi/tables.json")["tables"]
    strategy_notes = (team / "jingdi/strategies.zh.txt").read_text(encoding="utf-8")
    (m4_keep, m4_window, m4_reset), = re.findall(
        r"开发视频 2909 用同一个纠正框，保留历史跟对 (\d+)/(\d+) 步，重置跟对 (\d+)/\2 步", strategy_notes)
    trigger_plan = read(team / "jingdi/strategy-plan.json")
    reset_gap = trigger_plan["missed_updates"] * trigger_plan["detector_interval_steps"]
    decision_counts = {split: (int(total), int(reset)) for split, total, reset in
                       re.findall(r"^(开发集|验证集)\s+(\d+)\s+(\d+)\s+\d+/\d+", strategy_notes, re.M)}
    held = jingdi_tables[21]
    scenes = {row[5]: row[6:9] for row in jingdi_tables[22][1:]
              if row[:5] == ["prospective operational selection", "both sources", "yolo", "B0", "scene"]}
    stable_n, stable_h, stable_r = scenes["stable"]
    distractor_n, distractor_h, distractor_r = scenes["distractor"]
    paired = [event for event in manifest["events"] if {"reference", "yolo"} <= event["conditions"].keys()]
    video_count = len({coordinates(event)[0] for event in paired})
    pooled_rates = []
    for model in ("A", "B"):
        for box in ("yolo", "reference"):
            rates = tuple(clip_weighted_accuracy(paired, model, box, arm) for arm in "HR")
            pooled_rates.append((model, box, (rates,)))
    surfer = next(e for e in paired if coordinates(e) == (2896, 1, 22))
    surf_box = surfer['conditions']['yolo']
    surf_steps = {g: [p['frame'] for p in surf_box['curves']['A-'+g] if p['correct']] for g in 'NHR'}
    first_surf_difference = min(set(surf_steps['H']) ^ set(surf_steps['R'])) - surfer['event']['frame']
    clip_total = len(manifest['viewer']['videos'])
    event_total = len(manifest['events'])
    retain_wins = reset_wins = 0
    for event in paired:
        checkpoints = event["conditions"]["yolo"]["checkpoints"]
        h, r = (checkpoints["A-" + group]["30"] for group in "HR")
        margin = h["correct_visible_steps"] * r["visible_steps"] - r["correct_visible_steps"] * h["visible_steps"]
        retain_wins += margin > 0
        reset_wins += margin < 0
    event_ties = len(paired) - retain_wins - reset_wins
    demo = next(e for e in manifest["events"] if coordinates(e) == (2717, 1, 5))
    case = demo["conditions"]["reference"]
    dog_event = next(e for e in manifest["events"] if coordinates(e) == (2909, 1, 20))
    dog_condition = dog_event["conditions"]["yolo"]
    dog_scores = dog_condition["checkpoints"]
    dog_curves = dog_condition["curves"]
    # This example has one step on which the two corrected branches disagree.
    difference_step, = [h["offset"] for h, r in zip(dog_curves["A-H"], dog_curves["A-R"], strict=True)
                        if h["correct"] != r["correct"]]
    cover = next(v for v in manifest["viewer"]["videos"] if v["id"] == 2909)
    m4_timeout = read(team / "jingdi/config.json")["sam_retention_steps"]
    rtx_timeout = read(output / manifest["prefix"] / "batches" / cover["batch"] / "config.json")["sam_retention_steps"]
    cover_root = cover.get("asset_prefix", manifest["prefix"]) + "2909/"
    geometry = manifest["id_boxes"][str(cover["id"])]
    dog_id = dog_event["event"]["gt_id"]
    targets = {str(item['gt_id']): item['category'] for frame in cover['A0'] for item in frame['targets']}
    clip_frames = []
    for frame, boxes in enumerate(geometry["frames"]):
        row = {key: {'gt': box} for key, box in boxes['GT'].items()}
        for model in ("A0", "B0"):
            for target in cover[model][frame]["targets"]:
                prediction = target["matched_prediction_id"]
                row[str(target["gt_id"])][model] = {"id": prediction, "box": boxes[model].get(str(prediction))}
        clip_frames.append(row)
    clip_hits = {m: sum(f[str(dog_id)][m]["id"] is not None for f in clip_frames) for m in ("A0", "B0")}
    css = "\n".join((WEB / name).read_text(encoding="utf-8") for name in
                    ("tutorial.css", "navigation.css", "presentation.css", "comparison-chart.css", "id-labels.css"))
    js = (WEB / "presentation.js").read_text(encoding="utf-8")
    for lang in ("zh", "en"):
        t = tr(lang)
        slides = []

        def evidence(page, anchor, zh, en):
            return (f'<a class="source-link" href="{escape(href(page, lang, anchor))}" target="_blank" '
                    f'rel="noopener">{t(zh,en)} ↗</a>')

        def slide(key, speaker, clock, title, content, note):
            cover_slide = key == 'title'
            byline = (t('罗格斯大学 · CS550 海量数据挖掘 · 第 3 组', 'Rutgers University · CS550 Massive Data Mining · Group 3')
                      if cover_slide else f'{speaker}<span>{clock}</span>')
            slide_class = 'talk-slide cover-slide' if cover_slide else 'talk-slide'
            visibility = '' if cover_slide else ' hidden'
            slides.append((key, speaker, title,
                f'<section class="{slide_class}" id="{key}" aria-labelledby="{key}-title"{visibility}>'
                f'<div class="slide-byline">{byline}</div>'
                f'<h2 id="{key}-title">{escape(title)}</h2>{content}<div class="slide-foot">'
                f'<details class="talk-notes"><summary>{t("讲者提示","Speaker notes")}</summary><p>{note}</p>'
                '</details></div></section>'))

        def p(zh, en):
            return '<p>' + t(zh, en) + '</p>'

        def controls(first, last, stops):
            previous = t('上一帧','Previous frame')
            following = t('下一帧','Next frame')
            play = t('播放','Play')
            keys = ''.join(f'<button type="button" data-jump="{n}" aria-pressed="false">{label}</button>'
                           for n, label in stops)
            return ('<div class="media-controls"><div class="transport">'
                    f'<button type="button" data-play>{play}</button><button type="button" data-move="-1">← {previous}</button>'
                    f'<button type="button" data-move="1">{following} →</button><output data-position></output>'
                    '<button type="button" data-expand aria-pressed="false">'+t('放大对照','Enlarge view')+'</button></div>'
                    f'<input type="range" data-scrub min="{first}" max="{last}" value="{first}" step="1" aria-label="'
                    + t('选择实测画面','Select a recorded frame')+'">'
                    + ('<div class="bookmarks"><span>'+t('关键帧','Key frames')+'</span>'+keys+'</div>' if keys else '')+'</div>')

        def event_player(event, condition, first_difference, caption, bookmarks=()):
            at = event['event']['frame']
            end = condition['curves']['A-H'][-1]['frame']
            original = event['event']['anchors']['A0']['prediction_id']
            return (f'<figure class="talk-player event-player" data-first="{max(0,at-2)}" data-initial="{at}" data-param="step">'
                    f'<figcaption>{caption} · '+t(f'原预测 ID #{original}',f'Original track #{original}')+'</figcaption>'
                    '<div class="event-labels"><span>'+t('H · 保留历史','H · Keep history')+'</span><span>'
                    +t('R · 重置历史','R · Reset history')+'</span></div>'
                    f'<video class="strip-film byte-strip" muted playsinline preload="metadata" src="{condition["video"]}"></video>'
                    '<div class="event-readout"><output data-quality="H"></output><output data-quality="R"></output></div>'
                    +controls(max(0,at-2),end,[(at,t(f'{at} · 纠正',f'{at} · Correction')),
                              (at+first_difference,t(f'{at+first_difference} · 首次分歧',f'{at+first_difference} · First difference')),
                              *bookmarks, (end,t(f'{end} · 末帧',f'{end} · Final frame'))])+'</figure>')

        main_title = t("多目标分割与跟踪", "Multi-Object Segmentation and Tracking")
        subtitle = t("历史状态与错误恢复", "Historical State and Error Recovery")
        title = main_title + t("：", ": ") + subtitle
        slide("title", "Christina", "0:00–0:15", main_title,
              f'<p class="cover-subtitle">{escape(subtitle)}</p>'
              '<div class="cover-meta"><p><time datetime="2026-12-02T08:48:00-05:00">'
              + t('2026 年 12 月 2 日（周三）上午 8:48–9:06', 'Wednesday, December 2, 2026 · 8:48–9:06 AM')
              + '</time> · Busch SEC 117</p></div>'
              + '<ul class="cover-team"><li>Christina Ross</li><li>Jingdi Wu</li><li>Yupu Guo</li></ul>',
              t("今天，我们小组要介绍多目标分割与跟踪项目，重点是跟踪器的历史状态，以及它出错后如何恢复。\n\n"
                "跟踪器在视频中跟随一个目标时，会借助前几帧的信息继续跟踪。可是，如果它把目标跟丢了，会发生什么？\n\n"
                "我们想回答这样一个问题：给跟踪器指出正确位置之后，保留它原来的记忆更有用，还是重新开始更好？",
                "Today, our group will be presenting our project on multi-object segmentation and tracking, specifically focusing on historical state and error recovery.\n\n"
                "When a tracking model follows an object throughout a video, it uses information from previous frames to help track that object. However, what happens when the model loses track of it?\n\n"
                "Our project investigates whether, after correcting the tracker, it's more beneficial to keep what it remembers or to start over?"))
        slide("question", "Christina", "0:15–1:00",
              t("跟踪器怎样在连续画面中跟住同一只狗？", "How can a tracker follow the same dog across frames?"),
              '<div class="talk-split"><div>'
              + p("右图中，人工标出的彩色像素组成这只狗的掩码。我们把它记作 GT #1，整段视频都用这个编号。",
                  "On the right, the colored pixels mark the dog. That’s its ground-truth mask. We use the same label, GT #1, each time the dog appears.")
              + p("跟踪器只看左侧原图。它要在每一帧画出掩码，还要让自己的编号一路跟着这只狗。",
                  "The tracker sees the video on the left. It has to mark the dog’s pixels in each frame and keep the same tracking ID as the dog moves.")
              + '<p class="talk-credits">' + t('200 段视频分为开发集 120 段、验证集 40 段、留出集 40 段。最早试跑的 5 段归入开发集。',
                  'We used 120 clips for development, 40 for validation, and 40 for held-out evaluation. The development set includes the five pilot clips.') + '</p>'
              + '</div><figure class="talk-player" data-param="frame"><div class="opening-picture"><video class="strip-film rgb-strip" id="opening-film" muted playsinline preload="metadata" poster="'
              + cover_root + 'visuals/00000.jpg" src="' + cover_root + 'comparison.mp4"></video><div id="opening-id-layer" class="identity-layer" aria-hidden="true"></div></div>'
              + controls(0,len(clip_frames)-1,[(0,t('0 · 起点','0 · Start')), (20,t('20 · 仍是 GT #1','20 · Still GT #1')), (46,t('46 · 同一只狗','46 · Same dog'))])+'<figcaption>'
              + t(f'YouTube-VIS 2021（SlotCurri 预处理版）· 视频 {cover["id"]} · 左为原图，右为人工标注 · 播放速度 5 fps',
                  f'YouTube-VIS 2021 (SlotCurri release) · clip {cover["id"]} · original video (left), human annotation (right) · playback at 5 fps')
              + '</figcaption></figure></div>',
              t("左边是原始视频，右边是我们说的真实标注，也就是 ground truth。你可以把它理解成人工标出的正确答案。\n\n"
                "播放视频时，请留意这只狗。它的位置一直在变，但标注给它的编号始终相同。\n\n"
                "跟踪器要完成两件事。第一，找出哪些像素属于这只狗，这就是分割。第二，在狗移动的过程中，一直用同一个编号跟着它。\n\n"
                "跟踪器可以给狗分配任意编号。重要的是，同一个编号始终指向同一个目标。\n\n"
                "我们使用了 SlotCurri 发布的 YouTube-VIS 2021 数据，关注五类目标：人、狗、猫、马和汽车。\n\n"
                "我们把数据分成了三组：120 段视频用于开发，40 段用于验证，另留 40 段用于最终评估。\n\n"
                "接下来看看我们用了哪些方法来跟踪这只狗。",
                "On the left, we have the original video, and on the right, we have what's called the ground truth. Ground truth is essentially the correct answer that has been manually annotated by humans.\n\n"
                "As we play the video, notice how the dog moves, but its ground-truth ID remains the same.\n\n"
                "The goal of our tracker is to accomplish two things. First, it needs to correctly identify which pixels belong to the dog, which is known as segmentation. Second, it needs to maintain the same tracking ID as the dog moves throughout the video.\n\n"
                "The tracker doesn't necessarily have to assign the dog ID number one. What's important is that it consistently associates the same ID with the same object.\n\n"
                "For our project, we used the SlotCurri release of the YouTube-VIS 2021 dataset, focusing on five object categories: people, dogs, cats, horses, and cars.\n\n"
                "We divided our dataset into 120 clips for development, 40 for validation, and 40 reserved for held-out evaluation.\n\n"
                "Now, let's look at the different tracking methods we used to accomplish this."))

        slide("methods", "Christina", "1:00–1:55",
              t("同一只狗，两套系统怎样跟？", "How do the two systems follow the dog?"),
              p("两套系统都用 YOLO 检测器找目标，再用不同方式跟踪同一只狗。",
                "Both systems use YOLO to detect the dog. They differ in how they use those detections to track it.")
              + '<div class="pipeline-comparison"><article><h3>A0 · ByteTrack</h3><ol class="method-steps"><li>'
              + t('逐帧读取 YOLO 检出的目标框和掩码。', 'YOLO provides a bounding box and a mask for each detection in every frame.')
              + '</li><li>' + t('ByteTrack 根据运动轨迹预测下一处位置，把匹配的检测接回原 ID。', 'ByteTrack predicts where the dog will move next and matches a detection to its existing ID.')
              + '</li></ol></article><article><h3>B0 · SAM 2.1</h3><ol class="method-steps"><li>'
              + t('首帧及之后每 5 步，YOLO 提供候选框。', 'YOLO supplies candidate boxes in the first frame and every five steps after that.')
              + '</li><li>' + t('SAM 记住框中目标的样子，逐帧为该 ID 画出自己的掩码。', 'SAM uses its visual memory of the dog to produce a mask for that ID in each frame.')
              + '</li></ol></article></div>'
              + p('回到泳池边的狗。同时播放两套系统的预测，看谁找到了它、各自给了它什么编号。',
                  'Let’s go back to the dog by the pool. Watch which tracker finds it and which ID each one assigns.'),
              t("我们比较了 A0 和 B0 两套跟踪系统。它们都用 YOLO 检测目标，但跟踪方式不同。\n\n"
                "A0 使用 ByteTrack。它根据这只狗之前的运动，预测它接下来会出现在哪里，从而继续用原来的编号跟踪它。\n\n"
                "B0 使用 SAM 2.1。它记住这只狗在前几帧的样子，再用这些信息继续跟踪。\n\n"
                "简单来说，ByteTrack 依靠运动信息，SAM 依靠视觉记忆。\n\n"
                "我们想弄清楚，跟踪器出错后，保留这些历史信息究竟会帮助它恢复，还是会妨碍它？\n\n"
                "在讨论纠正之前，我们先看看两套系统各自自动跟踪的表现。",
                "For our project, we compared two tracking systems, A0 and B0. Both use YOLO to detect objects, but they track them differently.\n\n"
                "A0 uses ByteTrack, which looks at the dog's previous movement to predict where it will appear next and maintain its tracking ID.\n\n"
                "B0 uses SAM 2.1, which remembers what the dog looks like from previous frames and uses that information to continue tracking it.\n\n"
                "So, essentially, ByteTrack relies on motion, while SAM relies on visual memory.\n\n"
                "What we wanted to investigate was whether keeping this historical information helps or hurts the tracker when recovering from a mistake.\n\n"
                "Before we get into that, let's look at how both systems perform on their own."))

        panels = []
        for model, name in (("A0", "ByteTrack"), ("B0", "SAM 2.1")):
            panels.append(f'<div><strong>{name}</strong> <output id="dog-id-{model}">…</output></div>')
        target_options = ''.join(f'<option value="{key}">{t("狗","Dog") if targets[key]=="dog" else t("人","Person")} · GT #{key}</option>'
                                 for key in sorted(targets, key=int))
        slide("clip-2909", "Christina", "1:55–3:00",
              t('同一只狗，ByteTrack 找回时换了编号', 'ByteTrack picked up the same dog under a new ID'),
              '<div class="dog-study"><figure class="talk-player dog-comparison" data-param="frame"><label class="target-choice">'
              +t('对照目标','Compare target')+f' <select id="dog-target">{target_options}</select></label><div class="dog-panel-labels">'+''.join(panels)+'</div>'
              + '<div class="dog-screen"><video id="dog-film" muted playsinline preload="auto" aria-hidden="true" src="'
              + cover_root + 'comparison.mp4"></video>'
              + f'<canvas id="dog-pair" width="{2*geometry["width"]}" height="{geometry["height"]}" role="img" aria-label="'
              + t('同一帧的跟踪预测，左为 ByteTrack，右为 SAM。','Tracking predictions for the same frame, ByteTrack on the left and SAM on the right.')+'"></canvas><div id="pair-layer" class="identity-layer" aria-hidden="true"></div></div>'
              + controls(0,len(clip_frames)-1,[(17,t('17 · 漏检前','17 · Before miss')), (20,t('20 · 漏检','20 · Miss')), (21,t('21 · 换号','21 · New ID')), (46,t('46 · 再次换号','46 · Another switch'))])+'<figcaption>'
              + t('YouTube-VIS 2021 · 开发视频 2909 · RTX 3080。实线为匹配的预测，虚线为漏检时的标注位置。狗为 GT #1。',
                  'YouTube-VIS 2021 · development clip 2909 · RTX 3080. Solid boxes show matched predictions. Dashed boxes mark missed targets at their annotated positions. The dog is GT #1.')+'</figcaption></figure>'
              + '<div class="dog-findings"><h3>'+t('匹配到这只狗的帧数','Frames with a match for the dog')+'</h3>'
              + f'<strong>ByteTrack · {clip_hits["A0"]}/{len(clip_frames)}</strong>'
              + p(f'第 18–20 帧连续漏检。第 21 帧重新匹配，预测编号变成 #{clip_frames[21][str(dog_id)]["A0"]["id"]}。',
                  f'It missed frames 18–20. In frame 21 it picked the dog up under a new ID, #{clip_frames[21][str(dog_id)]["A0"]["id"]}.')
              + f'<strong>SAM · {clip_hits["B0"]}/{len(clip_frames)}</strong>'
              + p('每帧都有掩码匹配到狗，匹配到的预测编号在 #2 和 #3 之间变化。',
                  'A mask matched the dog in every frame. The matching ID varied between #2 and #3.')+'</div></div>',
              t('先播放，再点第 20 帧和第 21 帧。这里按每帧掩码与 GT 的匹配来读编号，门槛是 mask IoU ≥ 0.5。SAM 可以同时输出重叠的掩码，每帧匹配到的编号会变化。接下来换到我评估的 39 段留出视频，看整批的漏检、误检和正式身份切换次数。',
                'Play the clip, then pause at frames 20 and 21. We match a predicted mask to the annotated dog at a mask IoU of at least 0.5. Overlapping SAM masks can give the dog different matching IDs across frames. Now I’ll switch from this development example to the 39 held-out clips I evaluated and compare misses, false positives and scored ID switches.'))

        slide("systems","Christina","3:00–4:00",t("SAM 漏检和换号更少，误检更多","SAM had fewer misses and ID switches but more false positives"),
              baseline_error_chart({model: metrics[model]['macro'] for model in ('A0', 'B0')}, lang, len(metrics['A0']['per_video'])),
              t("两套系统共同排除了超出 SAM 轨迹上限的视频 2981。我们对照人工标注统计错误。SAM 漏掉的目标更少，保持身份更稳定，但它也输出了更多未匹配的预测。画面中没有标注的人也可能计为误检。",
                "We excluded clip 2981 from both systems after SAM reached its track limit. We scored the automatic runs against the human annotations. SAM missed fewer targets and switched IDs less often, but it also produced more unmatched predictions. Even a real person can count as a false positive if that person is missing from the annotations."))

        w,l,ties=sign["wins"],sign["losses"],sign["ties_excluded_from_test"]
        delta=boot["full_sample_difference"]*100
        lo,hi=(x*100 for x in boot["ci_95_percentile"])
        slide("statistics","Christina","4:00–5:00",t("SAM 在 39 段中的 31 段取得更高 HOTA","SAM had the higher HOTA score on 31 of 39 clips"),
              '<div class="win-strip" aria-hidden="true">'+''.join(f'<i class="w{i}"></i>' * n for i,n in enumerate((w,l,ties)))+'</div>'
              + '<div class="strip-label">'+t(f"SAM 胜 {w} 段　·　ByteTrack 胜 {l} 段　·　平 {ties} 段",
                  f"SAM ahead on {w} clips · ByteTrack ahead on {l} · {ties} tie")+'</div>'
              + p(f"HOTA 同时衡量检测和身份关联。按类别等权汇总，整批 HOTA 差值为 {delta:+.2f} 个百分点。成对重抽视频得到的 95% 区间为 {lo:+.2f} 至 {hi:+.2f}。",
                  f"HOTA measures how well a tracker detects objects and links them across frames. With equal weight for each class, SAM led by {delta:.2f} percentage points. The 95% bootstrap confidence interval for that difference was {lo:+.2f} to {hi:+.2f} points.")
              + p("如果跟踪器漏掉一个目标，后来又给它一个新编号，怎样把它接回来？接下来看 M4 上的一只猫。",
                  "What happens when a tracker misses an animal and picks it up under a new ID? Jingdi tested this on a cat."),
              t("31 段回答哪套系统更常赢，约 2 个百分点回答整批相差多大。区间来自成对重抽视频。劲笛，能用你在 M4 上看到的一个换号案例，说明怎样把旧编号接回来吗？",
                "SAM came out ahead on most clips. The two-point lead tells us how large the gap was when we gave each class equal weight. We resampled the same clips for both systems. Jingdi, can you show us an ID switch you were able to repair?"))

        # Each viewBox crops a published panel from the M4 figure, including its mask contour.
        cat_steps = (
            (35, 84, t('原编号 #1', 'Original ID #1')),
            (40, 758, t('没有掩码', 'No mask')),
            (45, 1432, t('#3 接回 #1', '#3 relinked to #1')),
        )
        cat_shots = []
        for n, x, label in cat_steps:
            step_label = t(f'第 {n} 帧', f'Frame {n}')
            cat_shots.append(
                f'<button type="button" data-jump="{n}" aria-pressed="false">'
                f'<svg viewBox="{x} 301 642 416" aria-hidden="true">'
                '<image href="current-results/team/jingdi/cat-2689.png" width="2160" height="952"/></svg>'
                f'<strong>{step_label}</strong><span>{label}</span></button>')
        slide('m4-cat', 'Jingdi', '5:00–6:05',
              t('怎样把这只猫接回原编号？', 'How did we get the cat’s ID back?'),
              '<figure class="talk-player cat-demo" data-param="step"><div class="cat-source"><figcaption>'
              +t('YouTube-VIS 2021 · 开发视频 2689','YouTube-VIS 2021 · development clip 2689')
              +' · '+t('SAM 2.1 预测掩码','SAM 2.1 predicted mask')+'</figcaption>'
              +f'<div class="cat-screen"><video muted playsinline preload="metadata" width="{cat["width"]}" height="{cat["height"]}" '
              +f'poster="{CAT_MEDIA}poster.jpg" src="{CAT_MEDIA}sam-cat-dual-id.mp4"></video></div>'
              +'<div class="cat-ids"><span>'+t('重接后编号','Relinked ID')+' <strong data-cat-id="relinked"></strong></span>'
              +'<span>'+t('SAM 原编号','Native SAM ID')+' <strong data-cat-id="native"></strong></span></div>'
              +controls(0,len(cat['frames'])-1,[])+'</div><div class="cat-evidence"><h3>'
              +t('三个关键帧 · Apple M4 原实验截图','Three key frames from the original Apple M4 run')+'</h3>'
              +'<div class="bookmarks cat-shots" role="group" aria-label="'+t('跳到对应帧','Jump to a recorded frame')+'">'
              +''.join(cat_shots)+'</div><p>'
              +t('第 35 帧，猫的编号是 #1。SAM 漏跟了 9 帧，到第 45 帧用 #3 找回它。新旧框的 IoU 为 0.864，重接规则据此恢复了 #1。',
                 'The cat had ID #1 at frame 35. SAM missed it for nine frames and picked it up as #3 at frame 45. The old and new boxes had an IoU of 0.864, so the rule restored #1.')
              +'</p><p><strong>'+t('猫类 IDF1 从 72.73 升至 90.91。','Cat IDF1 rose from 72.73 to 90.91.')+'</strong> '
              +t('编号接回了，中间漏跟的 9 帧仍然空着。','The nine missed frames still had no mask.')
              +'</p><small>'+t('点击关键帧可暂停并定位录像。录像用相同的 15 步保留设置在 RTX 3080 上复现。','Select a key frame to pause the video there. We reproduced the clip on an RTX 3080 with the same 15-step retention setting.')
              +'</small></div></figure>',
              t('依次点第 35、40、45 步。规则在 15 步内查找同类旧目标，要求框 IoU 至少 0.5 且双向唯一。这个操作只改输出编号，SAM 的内部记忆沿用原样。接下来固定编号，在同一帧给同一个纠正框，单独测保留或重置内部历史的作用。',
                'Select steps 35, 40 and 45. The rule looks for a recently lost track of the same class within 15 steps, with box IoU of at least 0.5 and a unique match in both directions. It changes the output ID while keeping SAM’s internal memory intact. Next, we hold the ID and correction box fixed and test whether to keep or reset that memory.'))

        dog_counts = {g: dog_scores["A-"+g]["30"]["correct_visible_steps"] for g in "NHR"}
        dog_rows = []
        for group, label in (("N", t("不纠正", "No box")), ("H", t("给框保留", "Box + keep")),
                             ("R", t("给框重置", "Box + reset"))):
            points = dog_curves["A-" + group]
            cells = []
            for point in points:
                state = "hit" if point["correct"] else "miss"
                highlight = ' difference' if group in ('H', 'R') and point["offset"] == difference_step else ''
                cells.append(f'<i class="{state}{highlight}" data-offset="{point["offset"]}"></i>')
            hits = ', '.join(str(point["offset"]) for point in points if point["correct"])
            description = t(f'跟对的步数位置：{hits or "无"}', f'Correct at steps: {hits or "none"}')
            total = dog_scores['A-' + group]['30']['visible_steps']
            dog_rows.append(f'<tr><th scope="row"><b>{group}</b> {label}</th>'
                            f'<td><div class="correction-steps" role="img" aria-label="{description}">{"".join(cells)}</div></td>'
                            f'<td>{dog_counts[group]}/{total}</td></tr>')
        axis = ''.join(f'<span style="grid-column:{step}">+{step}</span>' for step in (1, 10, 20, 30))
        slide("intervention","Jingdi","6:05–7:15",t("同一目标，同一帧，给一次纠正","One target, one frame, one correction"),
              p("用人工标注找到跟丢的狗，重放到第 20 步。在原编号上给 H 和 R 同一个 YOLO 框，然后让三组继续自动跟踪。",
                "We used the annotations to find the lost dog and replayed its track up to frame 20. H and R received the same YOLO box for the original ID. All three branches then tracked on their own.")
              + '<div class="intervention-study"><div><table class="correction-timeline"><caption>'+t("YouTube-VIS 2021（SlotCurri 预处理版）· 开发视频 2909 · 狗 GT #1 · ByteTrack · RTX 3080",
                    "YouTube-VIS 2021 (SlotCurri release) · development clip 2909 · dog GT #1 · ByteTrack · RTX 3080")
              + '<span class="correction-position" data-timeline-position></span>'
              + '</caption><thead><tr><th scope="col">'+t('处理方式','Condition')+'</th><th scope="col">'
              + t('纠正后 30 步','30 steps after correction')+f'<div class="correction-axis" aria-hidden="true">{axis}</div></th>'
              + '<th scope="col">'+t('跟对步数','Correct')+'</th></tr></thead><tbody>'+''.join(dog_rows)+'</tbody></table>'
              + '<div class="correction-key"><span><i class="hit"></i>'+t('跟对','Correct')+'</span><span><i class="miss"></i>'+t('未跟对','Incorrect')+'</span>'
              + '<span><i class="difference"></i>'+t('H 与 R 结果不同','H and R differ')+'</span>'
              + t('原 ID 掩码 IoU ≥ 0.5 算跟对。', 'Correct = original-ID mask IoU ≥ 0.5.')+'</div>'
              + p(f'给框并保留历史，多跟对 {dog_counts["H"]-dog_counts["N"]} 步。同框重置只多跟对 1 步，就在第 {dog_event["event"]["frame"]+difference_step} 帧。',
                  f'The box alone gained {dog_counts["H"]-dog_counts["N"]} correct steps. Resetting added one more, at frame {dog_event["event"]["frame"]+difference_step}.')
              + '</div>'+event_player(dog_event,dog_condition,difference_step,t('ByteTrack · YOLO 检测框','ByteTrack · YOLO box'))+'</div>',
              t("人工标注帮助选框，并把纠正送给指定旧 ID。重置时，ByteTrack 从框重新初始化该目标的运动状态，SAM 为该目标重建视觉记忆。两者都沿用原 ID 和原模型权重。H−N 衡量增加纠正带来的变化，R−H 衡量同框重置的增量。",
                "Each step is one exported video frame. IoU is the area the two masks share divided by the area they cover together. We used the annotations to choose the box and give it to the right track. Resetting clears that target’s motion state in ByteTrack or its visual memory in SAM. Its ID and the model weights stay the same. Comparing H with N tells us what the correction added. Comparing R with H tells us what resetting added."))

        sam = {r[2]:r for r in held[1:] if r[3]=="B0"}
        box_rows = "".join(f'<tr><th scope="row">{label}</th><td>{sam[k][5]}</td><td>{sam[k][6]}</td><td>{sam[k][7]}</td>'
                           f'<td>{accuracy_lead(lang, float(sam[k][8].split()[0]))}</td></tr>'
                           for k,label in (("yolo",t("YOLO 检测框","YOLO box")),("reference",t("标注参考框","Reference box"))))
        slide("m4","Jingdi","7:15–8:45",t("两个有干扰目标的场景拉低了 SAM 重置后的正确率","Resetting hurt SAM’s accuracy in two clips with distractors"),
              p("Jingdi 在 M4 上跑了 200 段基线、56 个纠正事件。12 个留出事件在纠正时 SAM 都还跟对。表中是后续 30 步的可见帧正确率，每段视频等权。",
                "On the M4, I ran both trackers on 200 clips and tested 56 corrections. SAM was on target in all 12 held-out events at the time of correction. Each clip counts equally in the 30-step accuracy scores.")
              + '<div class="m4-evidence"><div><table><thead><tr>'+''.join('<th scope="col">'+v+'</th>' for v in (t("纠正框","Box"),t("不纠正 N","No correction (N)"),t("保留 H","Keep (H)"),t("重置 R","Reset (R)"),t("正确率差距","Accuracy gap (pp)")))+'</tr></thead><tbody>'+box_rows+'</tbody></table>'
              + p(f"用 YOLO 框时，{stable_n} 个稳定场景中，保留 {stable_h}、重置 {stable_r}。{distractor_n} 个有干扰目标的场景中，保留 {distractor_h}、重置 {distractor_r}。",
                  f"With YOLO boxes, H scored {stable_h} and R scored {stable_r} across {stable_n} stable scenes. In the {distractor_n} scenes with distractors, H scored {distractor_h} and R scored {distractor_r}.")
              + '</div><figure><img src="current-results/team/jingdi/heldout.' + lang + '.png" alt="'
              + t("YOLO 框纠正后的平均掩码 IoU 曲线。下图中 SAM 的保留曲线始终高于重置曲线。",
                  "Mean mask IoU after a YOLO correction. In the lower panel, SAM’s curve for keeping history stays above the curve for resetting.") + '"><figcaption>'
              + t("M4 原图 · YOLO 框 · 下图看 SAM 随时间的平均掩码 IoU；表中统计达到 0.5 的比例。",
                  "The lower plot shows SAM’s mean mask IoU with YOLO boxes. The table shows how often IoU reached 0.5 on visible frames.")
              + '</figcaption></figure></div>',
              t("12 个目标在纠正时都跟对，所以这里测的是能否继续跟对。YOLO 框下 10 个事件打平（含 1 个突然运动场景），2 个重置后变差。参考框下 11 个打平，1 个重置后变好。差值用未舍入的正确率计算。",
                "All 12 tracks were correct when we intervened, so we’re asking whether they stayed correct. With YOLO boxes, resetting hurt accuracy in two events. The other ten were ties, including one with sudden motion. With reference boxes, eleven were ties and resetting helped in one. We calculated the gaps before rounding."))

        decision_rows = []
        for split, label in (('开发集', t('开发集', 'Development')), ('验证集', t('验证集', 'Validation'))):
            total, resets = decision_counts[split]
            decision_rows.append(f'<tr><th scope="row">{label}</th><td>{total}</td><td>{total-resets}</td><td>{resets}</td></tr>')
        slide("rule","Jingdi","8:45–10:00",t("只有这只狗触发了 SAM 重置","Only one correction triggered a SAM reset"),
              '<div class="rule-study"><div><h3>'+t('重置后，这只狗多跟对了 5 步','Resetting kept the dog on track for five more steps')+'</h3>'
              +'<figure class="m4-dog-totals"><figcaption>'+t('YouTube-VIS 2021 · 开发视频 2909 · 狗 GT #1。第 20 步给同一个 YOLO 框，比较 SAM 在 M4 上随后 30 步跟对了几步。',
                  'YouTube-VIS 2021 · development clip 2909 · dog GT #1. On the M4, SAM received the same YOLO box at step 20. The bars count correct steps over the next 30.')+'</figcaption>'
              + ''.join(f'<div><span>{label}</span><progress aria-label="{label}" value="{count}" max="{m4_window}"></progress><b>{count}/{m4_window}</b></div>'
                        for label, count in ((t('保留历史','Keep history'),m4_keep),(t('重置历史','Reset history'),m4_reset)))+'</figure></div>'
              +'<div><h3>'+t('纠正时怎样选','How the rule chooses')+'</h3><p>'
              +t('给这个目标纠正框时，距它上一次匹配到 YOLO 检测框，过去了多少个导出步？',
                 'At the correction step, how many steps have passed since this track last matched a YOLO detection?')+'</p><dl>'
              +'<dt>'+t(f'不到 {reset_gap} 步',f'Fewer than {reset_gap} steps')+'</dt><dd>'+t('保留历史','Keep history')+'</dd>'
              +'<dt>'+t(f'{reset_gap} 步或更久',f'{reset_gap} steps or more')+'</dt><dd>'+t('重置历史','Reset history')+'</dd></dl></div></div>'
              +'<table class="rule-counts"><caption>'+t('规则实际选了什么？每个有合格 YOLO 纠正框的事件计一次。','What did the rule choose? Each event with an eligible YOLO correction box counts once.')+'</caption><thead><tr>'
              +''.join(f'<th scope="col">{label}</th>' for label in (t('数据集','Dataset'),t('纠正事件数','Eligible events'),t('选择保留','Kept history'),t('选择重置','Reset history')))
              +'</tr></thead><tbody>'+''.join(decision_rows)+'</tbody></table>'
              +p('验证集 7 次都选了保留，因此这条规则与始终保留历史的结果相同。',
                 'The rule kept history in all seven validation events and matched the always-keep strategy.'),
              t("看过开发案例后提出这条规则，再用纠正前的信息作选择。验证集里，按规则选择与始终保留都跟对了 206 个可见步中的 205 步。7 次都没触发重置，所以这组验证数据无法检验触发后的收益。另有两个事件只有参考框。Yupu，你在同一帧给这只狗纠正时，也看到那 5 步收益了吗？",
                "I chose the rule after looking at the development cases. It uses only information available before correction. The rule and always keeping history each tracked correctly on 205 of 206 visible validation steps. No validation event triggered a reset, so this split did not test the benefit of triggering one. Two other validation events had reference boxes only, so they fall outside this YOLO test. Yupu, did resetting help you track this same dog for five more frames?"))

        dog_h, dog_r = (dog_scores["B-"+g]["30"]["correct_visible_steps"] for g in "HR")
        slide("yupu-scope","Yupu","10:00–10:40",t("同一只狗，只有 Jingdi 的运行在重置后多跟对了 5 步","For this dog, resetting helped only in Jingdi’s run"),
              p("视频 2909，第 20 帧。我们都给狗 GT #1 一次 YOLO 框纠正，再看 SAM 用原 ID 跟对了随后 30 步中的几步。",
                "At frame 20 of clip 2909, we each gave SAM a YOLO box for dog #1. We counted how many of the next 30 steps it tracked the dog with the original ID.")
              +'<table class="dog-timeouts"><thead><tr>'+''.join('<th scope="col">'+v+'</th>' for v in
                 (t('运行','Run'),t('SAM 失联时限','SAM timeout'),t('保留历史','Keep history'),t('重置历史','Reset history')))+'</tr></thead><tbody>'
              +f'<tr><th scope="row">Jingdi · M4</th><td>{m4_timeout} '+t('步','steps')+f'</td><td>{m4_keep}/{m4_window}</td><td>{m4_reset}/{m4_window}</td></tr>'
              +f'<tr><th scope="row">Yupu · RTX 3080</th><td>{rtx_timeout} '+t('步','steps')+f'</td><td><strong>{dog_h}/30</strong></td><td>{dog_r}/30</td></tr></tbody></table>'
              +p(f"我把 SAM 和 ByteTrack 的失联时限统一为 {rtx_timeout} 步。我的保留分支最长只隔 15 步就又收到了框。两台设备使用的计算精度不同，可能影响掩码或下一次匹配到的框。",
                 f"I set SAM’s timeout to {rtx_timeout} steps to match ByteTrack’s. When I kept history, the dog went at most 15 steps between boxes. Differences in precision between the M4 and RTX runs could change a mask or the next box match.")
              +'<p class="talk-credits">'+t(f'我的实验共 {clip_total} 段视频、{event_total} 个纠正事件。下一页比较两人都测过的 {matched_count} 个事件。',
                 f'My study covered {clip_total} clips and {event_total} correction events. Next, I’ll compare the {matched_count} events we both tested.')+'</p>',
              t("Jingdi 的 M4 用 MPS 做 FP32 模型计算，我的 3080 用 CUDA 的 BF16 混合精度。一次掩码变化就可能影响下一次 YOLO 框匹配。在我的保留分支中，第 30 帧和第 45 帧都收到了框，原来的 15 步时限也够用。Jingdi 公布了总数，原编号可能还在但掩码跟偏或为空，也可能已经超时退场。接下来看共同的 16 个事件。",
                "Jingdi’s M4 used FP32 on MPS. My 3080 used BF16 mixed precision on CUDA. A small change in the mask could affect the next YOLO box match. On my run, the dog got boxes at frames 30 and 45, just within the original limit. Jingdi published the total. His track could have stayed active with a poor or empty mask, or it could have timed out. Now let’s compare all 16 shared events."))

        slide("matched","Yupu","10:40–11:25",t("保留历史的平均正确率更高","Both trackers were more accurate with history"),
              '<p class="talk-credits">'+t(f'同一批 {matched_count} 个开发事件，比较纠正后 30 步中原 ID 的可见帧正确率，每段视频等权。数据集标注框取自目标标注掩码的外接矩形。',
                  f'Same {matched_count} development events. Accuracy counts visible frames tracked with the original ID over the next 30 steps. Each clip counts equally. The ground-truth (GT) box encloses the annotated mask.')+'</p>'
              + paired_accuracy_chart(lang, matched_rates, ("Jingdi · M4", "Yupu · RTX 3080"))
              + p("SAM 配 YOLO 框时差距最大，两次运行中保留历史都高约 12 个百分点。",
                  "The biggest gap was for SAM with YOLO boxes. Keeping history gained about 12 percentage points in both runs."),
              t("每行比较同一跟踪器和纠正框。空心橙点是重置，实心绿点是保留，点越靠右正确率越高，两点越远差距越大。以 SAM 配 YOLO 框为例，M4 上保留为 94.0%，重置为 82.4%。接下来看保留历史如何帮 ByteTrack 找回原 ID。",
                "Each row uses the same tracker and correction box. The open orange dot shows a reset and the filled green dot shows retention. Farther right means higher accuracy. On the M4, SAM with a YOLO box scored 94.0% with history and 82.4% after a reset. Next, watch how keeping history helped ByteTrack recover the original ID."))

        def case_results(event, video_box):
            headers = (t("纠正框", "Box"), t("不纠正 N", "No correction (N)"), t("保留 H", "Keep (H)"), t("重置 R", "Reset (R)"))
            rows = []
            for box, label in (("yolo", t("YOLO 检测框", "YOLO box")), ("reference", t("数据集标注框", "GT box"))):
                scores = event["conditions"][box]["checkpoints"]
                counts = []
                for group in "NHR":
                    score = scores["A-"+group]["30"]
                    counts.append(f'<td>{score["correct_visible_steps"]}/{score["visible_steps"]}</td>')
                rows.append(f'<tr><th scope="row">{label}</th>{"".join(counts)}</tr>')
            traces = []
            for group in "HR":
                points = video_box["curves"]["A-"+group]
                cells = ''.join(f'<i data-offset="{p["offset"]}" class="{"hit" if p["correct"] else "miss"}"></i>' for p in points)
                traces.append(f'<div class="step-trace"><b>{group}</b><div>{cells}</div></div>')
            return ('<table class="case-counts"><thead><tr>'+''.join(f'<th scope="col">{col}</th>' for col in headers)
                    +'</tr></thead><tbody>'+''.join(rows)+'</tbody></table><div aria-hidden="true">'+''.join(traces)+'</div>')

        slide("case-2896","Yupu","11:25–12:35",t("保留历史让 ByteTrack 重新跟住了冲浪者","Keeping history helped ByteTrack recover the surfer"),
              '<div class="talk-split"><div>'+p("留出视频 2896 中，ByteTrack 已跟丢冲浪者。第 22 帧给原 ID 一次纠正，两种框下，保留历史都比重置多跟对 18 步。",
                   "ByteTrack had lost the surfer in held-out clip 2896. We corrected the original track at frame 22. With either box, keeping history gained 18 correct steps over resetting.")
              +case_results(surfer,surf_box)+'<p class="talk-credits">'
              +t(f"每格是纠正后的一个可见步，绿色表示跟对。保留历史从第 {surf_steps['H'][0]} 到 {surf_steps['H'][-1]} 帧连续跟对，重置只在第 {surf_steps['R'][0]} 帧跟对。",
                 f"Green squares mark correct frames after correction. With history, the original ID stayed on the surfer from frame {surf_steps['H'][0]} through {surf_steps['H'][-1]}. After a reset, it matched only at frame {surf_steps['R'][0]}.")+'</p>'
              +'</div>'+event_player(surfer,surf_box,first_surf_difference,t('ByteTrack · YOLO 检测框','ByteTrack · YOLO box'),
                                 [(surf_steps['H'][0],t('32 · 保留开始跟对','32 · Recovery with history'))])+'</div>',
              t("点第 32 帧，左边的原 ID 找回冲浪者。第 32 到 50 帧连续正确，最后两步再次跟丢。N、H、R 分别是 0、19、1 步，所以加框并保留比不纠正多 19 步，同框保留比重置多 18 步。这是同一事件内的对照，留出集使用了已见坐标。",
                "Select frame 32. The original ID on the left finds the surfer and stays correct through frame 50, then misses the last two steps. The box with history gains 19 steps over no correction. Keeping history gains 18 over resetting with the same box. This is a within-event replay at a previously reviewed held-out coordinate."))

        first_split = next(h["offset"] for h, r in zip(case["curves"]["A-H"], case["curves"]["A-R"], strict=True)
                           if h["frame"] == r["frame"] and h["correct"] != r["correct"])
        event_url="?video=2717&frame=5&hrEvent="+demo["job"]+"&hrBox=reference&hrWindow=30&hrFrame=2#events"
        slide("case-2717","Yupu","12:35–13:05",t("在视频 2717 中，重置反而多跟对 28 步","In clip 2717, resetting gained 28 correct steps"),
              '<div class="talk-split" id="case-evidence"><div>'+p("第 5 步纠正时，ByteTrack 仍跟对人物 1。换用两种框分别比较，重置都让原 ID 在接下来的 30 步持续跟对。",
                  "ByteTrack was tracking person #1 correctly at step 5 in clip 2717. Resetting kept that ID on target for all 30 frames with either box.")
              +case_results(demo,case)+'<p class="talk-credits">'
              +t("每格为纠正后的一个可见步。H 只跟对前两步，R 跟对全部 30 步。",
                 "Each square is one visible frame. H stayed on target for the first two frames and R for all 30.")+'</p>'
              +'</div>'+event_player(demo,case,first_split,t('ByteTrack · 数据集标注框','ByteTrack · GT box'))+'</div>',
              t("点「看首次分歧」。纠正后第 3 步，保留分支的原 ID 已无输出，重置分支仍跟着这个人。这里重置帮助维持一条原本正确的轨迹。两种框都多跟对 28 步，所以这例解释了为什么有时值得重置，却解释不了两种框在整批结果中的差异。",
                "Select First difference. Three steps after correction, the tracker on the left no longer outputs a mask for the original ID. On the right, it still follows the person under that ID. Resetting helped a track that was correct when we intervened. The gain was 28 frames with either box. Other events account for the difference between box types in the full sample."))

        slide("pooled-history","Yupu","13:05–14:15",t("52 个事件中，哪种做法更准取决于纠正框","Across 52 events, the better choice depended on the box"),
              '<p class="talk-credits">'+t(f"{event_total} 个事件中有 {len(paired)} 个同时测试了两种框。比较纠正后 30 步内原 ID 的可见帧正确率，先在视频内平均，再对 {video_count} 段视频等权平均。",
                 f"We tested both boxes on {len(paired)} of the {event_total} events. We scored the original ID on visible frames in the next 30 steps, averaged within each clip, then gave all {video_count} clips equal weight.")+'</p>'
              + paired_accuracy_chart(lang, pooled_rates, (t('RTX 3080 · 平均正确率','RTX 3080 · Mean accuracy'),))
              + p("两种跟踪器的结果一致。用 YOLO 检测框时，保留历史的平均正确率更高。用数据集标注框时，重置更高。",
                  "Both trackers showed the same pattern. Keeping history was more accurate with YOLO boxes. Resetting was more accurate with ground-truth boxes."),
              t(f"53 个事件中有 1 个只有数据集标注框。图中其余 52 个事件包含第 12 页的 16 个共同事件。ByteTrack 用 YOLO 框时，保留胜 {retain_wins} 次、重置胜 {reset_wins} 次、{event_ties} 次持平。使用数据集标注框时，16 个共同事件上保留的平均正确率更高，扩大到 52 个事件后则是重置更高。2717 在两种框下都多跟对 28 步。",
                f"One of the 53 events had only a GT box. The other 52 include the 16 shared events on slide 12. With YOLO boxes, ByteTrack retention won {retain_wins} events, reset won {reset_wins}, and {event_ties} tied. With GT boxes, keeping history had higher average accuracy on the shared 16. Resetting had higher average accuracy across these 52 events. In clip 2717, resetting gained 28 steps with either box."))

        slide("conclusion","Yupu","14:15–15:00",t("给 YOLO 框纠正时，先保留原 ID 的历史","After a YOLO correction, keep the track’s history by default"),
              '<div class="history-verdict"><div><h3>'+t('整段跟踪','Across full clips')+'</h3>'
              +p("Christina 的 39 段配对结果里，SAM 换号更少、漏检更少，但误检更多。","On Christina’s 39 paired clips, SAM switched IDs less often and missed fewer objects, but produced more false positives.")+'</div><div><h3>'
              +t('纠正一个目标','When correcting one track')+'</h3>'
              +p("Jingdi 和我在共同的 16 个事件上都看到保留历史平均领先。扩大到我的 52 个事件，使用 YOLO 框时，两种跟踪器仍是保留领先。",
                 "Jingdi and I both found that keeping history led on average across our 16 shared events. With YOLO boxes, that advantage held for both trackers across my 52 events.")+'</div></div>'
              +'<div class="open-questions"><h3>'+t('未解决问题','Open questions')+'</h3>'
              +p("跟踪新视频时，系统怎样判断哪一帧需要给框纠偏？给框时，又怎样预判重置历史会不会比保留更好？",
                 "On a new video, how can the tracker tell when it needs a correction box? When it gets one, how can it tell whether resetting history will help more than keeping it?")
              +'<p class="talk-credits">'+t("实验中，我们借助数据集标注选定纠正时刻。仅凭跟踪当时能看到的信息，我们还没有找到能可靠回答这两个问题的规则。",
                 "We used dataset annotations to choose the correction frames. We still lack a reliable rule for either decision using only what the tracker can observe at the time.")+'</p></div>',
              t("给原 ID 一个 YOLO 纠正框时，我们的默认做法是保留历史。视频 2717 里，重置多跟对了 28 步，这是事后比较两条轨迹才知道的。Jingdi 试过用距上次匹配到检测框的步数决定是否重置，但在 7 个合格验证事件里，这条规则每次都选了保留。我们仍无法提前识别哪些目标需要一次重置。",
                "When we give a track a YOLO correction box, our default is to keep its history. In clip 2717, resetting gained 28 correct steps. We learned that by comparing the two trajectories afterward. Jingdi tested a rule based on the time since the last matched detection. It kept history in all seven eligible validation events. We still cannot reliably identify in advance which tracks would benefit from a reset."))

        slide("qa", t("全组", "All speakers"), "15:00–18:00", "Q&A",
              p("谢谢大家，欢迎提问。", "Thank you. We’d be happy to take your questions.")
              + '<div class="qa-evidence"><div><h3>Christina</h3>'
              + evidence("christina", "#statistics", "39 段配对评分与统计", "Paired results for 39 clips")
              + evidence("program", "#calls", "两套系统的程序调用", "How the two trackers work")
              + '</div><div><h3>Jingdi</h3>'
              + evidence("jingdi", "#recovery", "M4 纠正实验", "Correction experiments on the M4")
              + evidence("jingdi", "#strategies", "重置规则与验证", "When the reset rule triggered")
              + '</div><div><h3>Yupu</h3>'
              + evidence("conclusions", "#history", "16 个共同事件", "Results for 16 matched events")
              + evidence("development", event_url, "2717 完整视频与曲线", "Video and frame-by-frame results for clip 2717") + '</div></div>',
              t("Christina 回答整套系统的评分与统计，Jingdi 回答同框保留或重置的实验设计和 M4 结果，Yupu 回答共同事件复核与逐帧案例。",
                "Christina can take questions about system scores and statistics. Jingdi can explain the correction experiments and M4 results. Yupu can walk through the matched events or the video frame by frame."))

        event_readouts = {}
        for key, event, condition in [('intervention',dog_event,dog_condition),('case-2896',surfer,surf_box),('case-2717',demo,case)]:
            event_readouts[key] = {'t0':event['event']['frame'], 'rows':{
                group:{p['frame']:[p['mask_iou'],p['output_present']] for p in condition['curves']['A-'+group]}
                for group in 'HR'}}
        film_data = script_data("case-readout",event_readouts)
        film_data += script_data('cat-clip-data', {'frames':cat['frames'], 'fps':cat['fps']})
        film_data += script_data('dog-clip-data', {'width':geometry['width'], 'height':geometry['height'],
                                                  'frames':clip_frames, 'fps':5, 'target':str(dog_id)})
        opts = ''.join(f'<option value="{k}">{i} · {speaker} · {escape(name)}</option>' for i,(k,speaker,name,_) in enumerate(slides,1))
        other = href("presentation","en" if lang=="zh" else "zh")
        page = f"""<!doctype html><html lang="{t('zh-CN','en')}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="icon" href="favicon.svg"><title>{title} · CS550 Presentation</title><script>if(new URLSearchParams(location.search).has('audience')) document.documentElement.classList.add('audience-view');</script><style>{css}</style></head>
<body class="talk" data-workspace="presentation"><a class="skip-link" href="#deck">{t('跳到幻灯片','Skip to slide')}</a><header class="topbar"><a class="brand" href="{href('index',lang)}"><span class="brand-mark">550</span><span>CS550 Tracking Lab</span></a>{workspace_switcher(lang,'presentation',True)}<div class="top-actions"><a id="language-toggle" href="{other}">{t('English','中文')}</a><button id="theme-toggle">{t('浅色','Light')}</button></div></header>
<noscript><style>.talk .talk-slide[hidden]{{display:block!important}}.talk-controls{{display:none}}</style></noscript>
<div id="projection-setup"><span>{t('将此窗口移到投影屏，再进入全屏。','Move this window to the projector, then enter fullscreen.')}</span><button id="project-full">{t('投影全屏','Present fullscreen')}</button></div>
<div class="presenter-layout"><main id="deck" aria-label="{title}"><div class="talk-head"><h1>{t('CS550 · 期末项目汇报','CS550 · Final project presentation')}</h1><div><button id="present-talk" aria-pressed="false">{t('演讲者模式','Presenter view')}</button><button id="print-talk">{t('打印','Print')}</button><button id="full-talk">{t('全屏','Fullscreen')}</button></div></div><p id="present-status" role="status" hidden></p>
{''.join(slide_html for _,_,_,slide_html in slides)}</main><aside id="presenter-panel" aria-labelledby="presenter-notes-title" hidden><h2 id="presenter-notes-title">{t('本页演讲稿','Speaker notes')}</h2><p id="presenter-script"></p><div id="presenter-up-next"><span>{t('下一页','Up next')}</span><p id="presenter-next-title"></p></div></aside></div><nav class="talk-controls" aria-label="{t('幻灯片导航','Slide navigation')}"><div><label for="jump-slide">{t('幻灯片','Slides')}</label><select id="jump-slide">{opts}</select></div><span id="slide-count" role="status"></span><button id="prev-slide">← {t('上一页','Previous')}</button><button id="next-slide">{t('下一页','Next')} →</button></nav>
{film_data}<script>{js}</script></body></html>"""
        (output / href("presentation",lang)).write_text(page,encoding="utf-8")
