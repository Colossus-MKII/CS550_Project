"""Shared bilingual explanations of the saved N/H/R study, without execution."""

from .study import link, pick


def glossary(language):
    terms = (
        (pick(language, "框 / box", "Box"), "包住目标的矩形坐标。", "Rectangle coordinates enclosing an object."),
        ("mask", "逐像素的目标区域，可与框覆盖不同的内容。", "An object's pixel region, which can differ from the box contents."),
        ("ID", "模型给轨迹的编号；GT 另有实例编号，两者不必相同。", "A predicted track's identity; GT has separate instance IDs whose numbers need not match."),
        ("GT / ground truth", "人工实例标注，给出真实类别、身份及可见 mask。", "Human instance annotations providing category, identity and visible masks."),
        (pick(language, "固定权重", "Fixed weights"), "YOLO 与 SAM 的预训练参数不更新。", "YOLO and SAM pretrained parameters stay unchanged."),
        (pick(language, "历史状态", "Historical state"), "随视频更新的轨迹信息。ByteTrack 保存运动估计与不确定性；SAM 保存目标提示及视觉推理历史。", "Track information updated during a video. ByteTrack retains motion estimates and uncertainty; SAM retains prompts and visual inference history."),
    )
    return '<dl class="protocol-terms">' + "".join(
        f"<div><dt>{name}</dt><dd>{pick(language, zh, en)}</dd></div>"
        for name, zh, en in terms
    ) + "</dl>"


def overview(language):
    steps = (
        ("完整自动基线 N", "Complete native baseline N", "先对完整视频运行并保存 A0、B0、YOLO 缓存和状态日志，自动推理不接收 GT 提示。", "Run complete A0/B0 videos and save predictions, YOLO observations and state logs. Automatic inference receives no GT prompts."),
        ("GT 离线筛选", "Offline GT selection", "用 GT 与固定原 ID 的预测判断前史和错误，选定视频、目标及纠正步 τ，并冻结事件。", "Compare GT with the fixed original ID to assess history and errors. Select and freeze the video, target and correction step τ."),
        ("重放到 τ 之前", "Replay to just before τ", "从视频开头重放各自自动流程，与保存的基线前史核对；恢复纠正前的真实状态。", "Replay each native pipeline from the start and check its prefix against the saved baseline, recovering the actual pre-correction state."),
        ("从同一前史分出 H/R", "Fork H/R from the same prefix", "A-H/A-R 共享 A 的前史，B-H/B-R 共享 B 的前史；A/B 不共享内部状态，各分支隔离可变状态。", "A-H/A-R share A's prefix; B-H/B-R share B's prefix. A and B do not share internal state. Mutable branch states are isolated."),
        ("同框、同原 ID、一次纠正", "Same box, original ID, one correction", "H 保留并更新；R 重建目标状态。两边都收到纠正，外部轨迹编号固定。", "H retains and updates; R reinitializes the target state. Both receive the correction and preserve the external track ID."),
        ("恢复正常运行", "Resume native operation", "继续正常检测、刷新、传播和生命周期处理；不再追加 GT 纠正。", "Continue native detection, refresh, propagation and lifecycle handling, without further GT corrections."),
        ("GT 评分 N/H/R", "Score N/H/R with GT", "排除 τ，当原 ID mask IoU≥0.5 连续 3 步才确认；同一轨迹读取 8/20/30 步，并报告复发。", "Exclude τ. Confirm three successive original-ID mask IoUs ≥0.5; read 8/20/30 steps from the same trajectory and report relapses."),
    )
    return '<ol class="protocol-timeline" aria-label="' + pick(language, "从完整基线到受控比较", "From complete baselines to controlled comparisons") + '">' + "".join(
        f"<li><strong>{pick(language, zh, en)}</strong><p>{pick(language, body, english)}</p></li>"
        for zh, en, body, english in steps
    ) + "</ol>"


def gt_roles(language):
    t = lambda zh, en: pick(language, zh, en)
    rows = (
        ("自动 A0/B0", "Automatic A0/B0", "只看图像和自动检测，完成预测后再用 GT 评分。", "Use images and automatic detections; GT scores completed predictions afterward."),
        ("事件与时刻", "Event and time", "GT 用于离线判断正确前史、持续失败及后续可见窗口。系统没有自动判错策略。", "GT supports offline history/failure labels and follow-up visibility checks. No automatic error-detection policy is implemented."),
        ("YOLO 框坐标", "YOLO box coordinates", "坐标取当前帧已有缓存检测。筛选和选哪个框使用 GT，不能称作完全不借助 GT。", "Coordinates come from an existing cached detection at τ. GT filters and selects the candidate; this condition is GT-assisted too."),
        ("参考框坐标", "Reference-box coordinates", "取当前帧 GT 可见 mask 的外接矩形。SAM 接收这个框，最终 mask 仍由 SAM 生成。", "Take the enclosing rectangle of the current visible GT mask. SAM receives that box and generates its own final mask."),
        ("交给哪个旧 ID", "Which old ID receives it", "在纠正前用 GT 锚定各系统的预测 ID，并把纠正明确送达该 ID。之后固定原 ID，不随每帧最佳 IoU 换号。", "GT anchors each pipeline's prediction ID in the prefix and routes the correction to it. Keep that original ID afterward instead of choosing a new best-IoU output each frame."),
        ("后续与评分", "Follow-up and scoring", "干预之后 GT 只负责评分，不再提供框或重路由。正常自动提示可能因闭环状态而分歧，需要查实际日志。", "After intervention GT is used for scoring, without further boxes or rerouting. Native automatic prompts may diverge through closed-loop state; inspect actual logs."),
    )
    return '<div class="table-wrap"><table class="gt-roles"><thead><tr><th>' + t("阶段", "Stage") + "</th><th>" + t("GT 的作用", "Role of GT") + "</th></tr></thead><tbody>" + "".join(
        f"<tr><th scope='row'>{t(zh, en)}</th><td>{t(body, english)}</td></tr>"
        for zh, en, body, english in rows
    ) + "</tbody></table></div>"


def eligibility(language):
    return "<p>" + pick(language,
        "正式失败事件曾有连续 3 步正确；截至 τ 最近 3 个连续导出步骤 GT 可见，固定原 ID 的 mask IoU 均低于 0.5，缺失输出也计失败。另要求双方旧状态可操作、当前 YOLO 框合格、后续 30 步 GT 全部可见。稳定对照故意在此前正确时干预，单独标为维持实验。早期开发清单使用当时规则，不回填为满足新失败定义。",
        "A formal failure event has an earlier three-step correct streak, then three consecutive exported steps ending at τ with visible GT and original-ID mask IoU below 0.5; missing output also fails. Both old states must remain operable, a current YOLO box must qualify, and GT must remain visible for all 30 following steps. Stable controls intervene after correct tracking and are labeled maintenance. Earlier development lists retain their original rules and are not retrospectively relabeled as persistent failures.") + "</p><p>" + pick(language,
        "YOLO 候选必须同类别、score≥0.25、与 GT 外接框 IoU≥0.3；优先框 IoU，再比较 score。坐标来源、候选选择、旧 ID 路由是三个不同步骤。合格框可能含有重叠人物，也不保证分割无歧义。参考单来源开发案例另报，缺失的 YOLO 条件不补造。",
        "YOLO candidates must have the same class, score≥0.25 and IoU≥0.3 against the GT bounding box. Rank by box IoU, then score. Coordinate source, candidate selection and old-ID routing are separate steps. A qualifying box can contain overlapping people and need not make segmentation unambiguous. Single-source reference-only development cases are reported separately without fabricating a YOLO condition.") + "</p><p class='status-note'>" + pick(language,
        "窗口筛选读取未来 GT 的可见性，因此包含未来标注信息；不使用未来原生预测分数或 H/R 胜负来选点。门槛与实现以实际批次冻结代码和事件清单为准。读取 GT 筛选与评分不等于部署了自动纠正。",
        "Window selection reads future GT visibility and therefore uses future annotation information. It does not select on future native prediction scores or H/R outcomes. The frozen code and event list for each batch govern the exact rules. GT-assisted selection and scoring do not implement an automatic correction policy.") + "</p>"


def comparisons(language):
    return "<p><strong>N</strong> " + pick(language,
        "是完整未纠正原生轨迹；H 是保留历史并纠正，R 是重置历史并纠正。先读 N/H/R，再解释差值。",
        "is the complete uncorrected native trajectory. H retains history and receives a correction; R resets history and receives the same correction. Read N/H/R before interpreting differences.") + "</p><ul><li><strong>H−N</strong> · " + pick(language,
        "加入一次纠正后的变化，包括新观测和生命周期更新；不能全归因于记忆。",
        "Change after adding a correction, including a new observation and lifecycle updates; this is not entirely a memory effect.") + "</li><li><strong>R−H</strong> · " + pick(language,
        "同框下重置的额外效果。对正确步数或平均 IoU，正数表示重置更好，负数表示保留更好；延迟等越低越好的量单独解释。",
        "The additional effect of resetting under the same box. For correct-step counts or mean IoU, positive favors reset and negative favors retention. Interpret lower-is-better quantities such as latency separately.") + "</li></ul><p>" + pick(language,
        "8/20/30 是同一条轨迹的读取窗口。复跑用于重复性核验，两种框来源也不是两个独立事件。正确步数持平仍需查 mask 质量、状态审计和关联记录。",
        "8/20/30 are readout windows on the same trajectory. Repeats check reproducibility; two box sources do not create two independent events. Equal correct-step counts still require mask-quality, state-audit and association checks.") + "</p>"


def guided_case(language, available=False):
    t = lambda zh, en: pick(language, zh, en)
    suffix = ".en" if language == "en" else ""
    return "<p>" + t(
        "沿保留集 EF01 走一遍。视频 2896 的冲浪人物 GT1，τ=22，A/B 均锚定预测 ID1。ByteTrack 此前持续失败，SAM 此前稳定，所以同一个事件对 A 是恢复、对 B 是维持。",
        "Follow held-out event EF01. The surfer is GT1 in video 2896, τ=22, with prediction ID1 anchored in both pipelines. ByteTrack previously fails persistently while SAM is stable, so the same event tests recovery for A and maintenance for B.") + "</p><ol><li>" + t(
        "先有完整 N 和 GT 筛选，再重放至 τ 前。旧 ID1 的状态仍存在；此前没输出不能直接等同于状态已删。",
        "Complete N and GT selection come first, followed by replay to τ. Old ID1's state still exists; missing output does not imply deleted state.") + "</li><li>" + t(
        "GT 选择当前 YOLO 框并路由给旧 ID1，或由 GT mask 构造参考框。每个来源分别对同一 A 前史实施 H/R；B 在自己的前史上做同样配对。",
        "GT selects a current YOLO box and routes it to old ID1, or constructs a reference box from the GT mask. For each source, fork A's prefix into H/R and separately do the same with B's own prefix.") + "</li><li>" + t(
        "A 在两来源下都是 N/H/R=0/19/1。H−N=+19；R−H=−18。H 从 +10 开始连续 19 步正确，+12 才确认，末两步复发；R 只有 +7 单步正确，未确认恢复。",
        "A gives N/H/R=0/19/1 under both sources. H−N=+19 and R−H=−18. H starts 19 successive correct steps at +10, confirms at +12 and relapses in the last two steps. R is correct only at +7 and never confirms recovery.") + "</li><li>" + t(
        "失败步骤仍有准确检测，旧状态整个窗口未被删除，关联日志支持旧 ID 未拿到目标检测的解释。B 为30/30/30，是稳定维持结果，不能称为 SAM 失败恢复。",
        "Accurate detections exist during failures and the old state survives the window. Association logs show the old ID failing to receive the target detection. B scores 30/30/30 as stable maintenance, without a SAM failure-recovery claim.") + "</li></ol><p>" + link(
            "evaluation" + suffix + ".html" + ("#event-EF01" if available else "#scope"),
            t("打开 EF01 的 N/H/R 表、曲线与视频 →", "Open EF01 N/H/R tables, curves and videos →") if available else t("此副本未附案例媒体，查看保留页状态 →", "Case media are not attached to this copy; check the held-out page →"),
        ) + "</p>"
