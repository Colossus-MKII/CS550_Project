"""Shared navigation with explicit project and learning workspaces."""

from html import escape
from pathlib import Path
import re

from . import journey

WEB = Path(__file__).with_name("web")


def contextual_links(language, current):
    """Explain this page's role and connect only the relevant prerequisites."""
    en = language == "en"
    suffix = ".en" if en else ""
    topics = {
        "program": (
            "把模型接成两套程序：A0 用 ByteTrack 关联 YOLO 检测；B0 用 YOLO 框提示 SAM。",
            "Connect the models: A0 associates YOLO detections with ByteTrack; B0 prompts SAM with YOLO boxes.",
            [
                ("handbook", "#chapter-3", "ByteTrack 原理", "ByteTrack basics"),
                ("handbook", "#chapter-4", "SAM 原理", "SAM basics"),
                ("results", "", "接着看真实结果 →", "Then review real results →"),
            ],
        ),
        "results": (
            "A0 = YOLO + ByteTrack；B0 = YOLO 框辅助 SAM。两套预测都与同一份真实标注（GT）比较。",
            "A0 = YOLO + ByteTrack; B0 = YOLO-box-assisted SAM. Both predictions are compared with the same ground truth (GT).",
            [
                ("handbook", "#chapter-6", "先弄懂评分", "Understand the scores"),
                ("dataset", "#samples", "看原图与 GT", "Inspect RGB and GT"),
                (
                    "program",
                    "#evidence",
                    "从失败现象进入恢复研究 →",
                    "From failures to recovery research →",
                ),
            ],
        ),
        "recovery": (
            "接着基线看 H/R：H 保留历史，R 重置目标状态；两组都收到同一个纠正框。",
            "Continue from baselines to H/R: H retains history; R resets target state. Both receive the same corrective box.",
            [
                ("results", "", "回看 A0/B0 基线", "Review A0/B0 baselines"),
                (
                    "experiments",
                    "#walkthrough",
                    "理解四组对照",
                    "Understand the four groups",
                ),
                ("handbook", "#chapter-6", "IoU 与评分", "IoU and evaluation"),
            ],
        ),
        "dataset": (
            "原图是模型输入；GT mask 是人工标注，用来判断预测对不对，不是自动基线的输入。",
            "RGB images are model inputs; GT masks are human annotations used to score predictions, not inputs to the automatic baselines.",
            [
                ("handbook", "#chapter-2", "mask 是什么", "What a mask means"),
                (
                    "program",
                    "?step=data#steps",
                    "这些文件怎样进入程序 →",
                    "How these files enter the program →",
                ),
            ],
        ),
        "experiments": (
            "先比较 A0/B0 完整系统，再分别在 ByteTrack 和 SAM 内比较保留／重置历史（H/R）。第二步不是重新训练模型。",
            "First compare the complete A0/B0 systems, then compare retaining/resetting history (H/R) within ByteTrack and SAM. The second step is not model retraining.",
            [
                ("handbook", "#chapter-3", "运动状态记忆", "Motion-state memory"),
                ("handbook", "#chapter-4", "视觉记忆", "Visual memory"),
                (
                    "program",
                    "#recovery",
                    "用已观察到的失败理解对照 →",
                    "Connect the protocol to observed failures →",
                ),
            ],
        ),
    }
    if current not in topics:
        return ""
    zh, english, links = topics[current]
    return (
        '<aside class="context-links" id="page-context" aria-label="'
        + ("Learning and experiment connections" if en else "知识与实验的对应关系")
        + '"><p>'
        + escape(english if en else zh)
        + "</p><div>"
        + " · ".join(
            f'<a href="{slug}{suffix}.html{target}">{escape(label_en if en else label)}</a>'
            for slug, target, label, label_en in links
        )
        + "</div></aside>"
    )


def connect_lessons(text, language):
    en = language == "en"
    suffix = ".en" if en else ""
    entries = [
        (
            1,
            "YOLO 观测是两套基线的共同起点。",
            "YOLO observations are the shared starting point of both baselines.",
            "program",
            "?step=yolo#steps",
            "看真实检测输入／输出",
            "Inspect real detection inputs/outputs",
            2,
        ),
        (
            2,
            "A0 使用 YOLO mask；B0 使用 SAM mask；两者都与 GT mask 评分。",
            "A0 uses YOLO masks; B0 uses SAM masks; both are scored against GT masks.",
            "dataset",
            "#samples",
            "逐帧看原图与标注",
            "Inspect RGB and annotations frame by frame",
            3,
        ),
        (
            3,
            "这对应 A0 的关联器；保留／重置实验改变它的运动状态，不改变 YOLO mask。",
            "This is A0's associator. Retain/reset interventions change its motion state, not YOLO masks.",
            "program",
            "?step=a0#steps",
            "看 A0 的程序步骤",
            "Inspect the A0 program step",
            4,
        ),
        (
            4,
            "教学版只演示首帧提示；真实 B0 还包含周期性 YOLO 框刷新和目标管理。",
            "The lesson demonstrates first-frame prompts; real B0 also refreshes YOLO box prompts periodically and manages targets.",
            "program",
            "?step=b0#steps",
            "看 B0 如何使用 SAM",
            "Inspect how B0 uses SAM",
            6,
        ),
        (
            6,
            "这里先用合成例子理解指标，再用真实标注给 A0/B0 评分。",
            "Learn the metrics with synthetic examples here, then inspect A0/B0 scores against real annotations.",
            "results",
            "",
            "看真实分数与错误帧",
            "Inspect real scores and failure frames",
            7,
        ),
        (
            7,
            "从完整系统差异，进一步研究同一纠正后历史状态怎样影响恢复。",
            "Move from whole-system differences to how history affects recovery after the same correction.",
            "experiments",
            "#walkthrough",
            "进入四组受控实验",
            "Open the four-group controlled study",
            None,
        ),
    ]
    for chapter, zh, english, slug, target, label, label_en, following in entries:
        marker = f'<button class="complete" data-complete="chapter-{chapter}"'
        bridge = (
            f'<aside class="lesson-connection" id="lesson-connection-{chapter}"><strong>'
            + ("In this project" if en else "在本项目中")
            + "</strong><p>"
            + escape(english if en else zh)
            + "</p><div>"
            + f'<a href="{slug}{suffix}.html{target}">{escape(label_en if en else label)} →</a>'
        )
        if following:
            bridge += (
                " · "
                + f'<a href="#chapter-{following}">'
                + ("Continue the lesson" if en else "继续学习")
                + " →</a>"
            )
        text = text.replace(marker, bridge + "</div></aside>" + marker, 1)
    return text


def render_navigation_groups(
    groups, language, prefix="course-group", current_page=False
):
    """Render native accordions for either page destinations or section links."""
    sections = []
    for index, (title, links) in enumerate(groups, 1):
        count = len(re.findall(r"<a\b", links))
        label = (
            f"{count} {'item' if count == 1 else 'items'}"
            if language == "en"
            else f"{count} 个条目"
        )
        selected = 'aria-current="page"' in links if current_page else index == 1
        opened = " open" if selected else ""
        current = " is-current" if selected and current_page else ""
        sections.append(
            f'<details class="{prefix} outline-group{current}" name="{prefix}-outline" id="{prefix}-{index}"{opened}>'
            f'<summary><span class="nav-group">{title}</span>'
            f'<span class="course-group-count" aria-label="{label}">{count}</span></summary>'
            f'<div class="course-group-links">{links}</div></details>'
        )
    return "".join(sections)


PROJECT_OUTLINES = {
    "validation": [
        ("范围、成绩与结论", "Scope, scores & findings", ("start","scope","baseline","findings","comparison")),
        ("实验步骤与视频", "Protocol & videos", ("protocol","events","baseline-videos")),
        ("边界与复核", "Limits & verification", ("coverage","limits","records")),
    ],
    "evaluation": [
        ("范围、成绩与结论", "Scope, scores & findings", ("start","scope","baseline","findings","comparison")),
        ("实验步骤与视频", "Protocol & videos", ("protocol","events","baseline-videos")),
        ("边界与复核", "Limits & verification", ("coverage","limits","records")),
    ],
    "index": [
        ("实验主线", "Experiment route", ("overview", "experiment-route", "pathways")),
        (
            "结果与进展",
            "Results & progress",
            ("evidence-summary", "heldout-update", "results", "recovery-results", "independent-cohort", "natural-followup", "next", "runs"),
        ),
        (
            "实现与资料",
            "Implementation & resources",
            ("team-resource-entry", "pipeline", "dataset", "proposal", "resources"),
        ),
    ],
    "runs": [
        ("过程与进展", "Process & progress", ("start", "process")),
        ("已验证记录", "Verified records", ("heldout-update", "baseline", "hr-run", "hr-long-run", "independent-cohort", "natural-followup")),
        ("后续工作", "Next steps", ("pending",)),
    ],
    "results": [
        ("五段基线", "Five-clip baselines", ("start", "viewer", "scores")),
        ("查证与下一步", "Verification & next step", ("revision", "code", "recovery")),
    ],
    "recovery": [
        ("对照与设计", "Controls & design", ("start", "design")),
        ("实测与解释", "Measurements & interpretation", ("rider", "cat", "limits")),
        ("复核与记录", "Verification & records", ("records",)),
    ],
    "recovery-long": [
        ("设计与概念", "Design & concepts", ("start", "design", "mechanisms")),
        ("主实验与机制", "Main study & mechanisms", ("rider", "association", "cat")),
        ("消融与复核", "Ablation & verification", ("refresh", "records", "limits")),
    ],
    "recovery-cohort": [
        ("设计与总览", "Design & overview", ("start", "design", "summary")),
        ("机制与逐段证据", "Mechanisms & event evidence", ("findings", "events")),
        ("代码与边界", "Code & limits", ("code", "verification", "next")),
    ],
    "recovery-natural": [
        ("设计与主要发现", "Design & findings", ("start", "design", "findings", "scores")),
        ("事件与覆盖", "Events & coverage", ("events", "coverage")),
        ("实现与边界", "Implementation & limits", ("code", "limits")),
    ],
    "experiments": [
        ("从基线到纠正", "Baselines to correction", ("start", "terms", "logic", "baselines", "gt-role", "selection")),
        ("配对与真实案例", "Pairs & real cases", ("walkthrough", "matrix", "case-study", "readouts")),
        ("范围与来源", "Scope & sources", ("scope", "sources")),
    ],
    "program": [
        ("程序与调用", "Program & calls", ("start", "calls", "parameters", "map", "steps")),
        ("证据与恢复", "Evidence & recovery", ("evidence", "recovery", "criteria")),
        ("运行与准备", "Running & preparation", ("support", "next")),
    ],
    "dataset": [
        ("数据与样本", "Data & samples", ("start", "samples", "format")),
        ("覆盖与使用", "Coverage & usage", ("coverage", "usage")),
    ],
    "documents": [
        ("研究问题与方案", "Question & proposal", ("start", "approved-design")),
        ("下载与参考", "Downloads & references", ("downloads", "team-assets", "references")),
    ],
}


CURRENT_OUTLINES = {
    "development": [("范围与基线", "Scope & baselines", ("start", "scope", "baseline")), ("视频与事件", "Clips & events", ("baseline-videos", "findings", "events")), ("方法与查证", "Method & verification", ("protocol", "limits", "records"))],
    "recovery": [("范围与对照", "Scope & controls", ("start", "design", "findings")), ("当前事件", "Current events", ("events",)), ("边界与查证", "Limits & verification", ("limits", "records"))],
    "runs": [("范围与运行", "Scope & runs", ("start", "parameters", "process", "baseline", "hr-run")), ("查证与测量", "Verification & measurements", ("records", "pending"))],
}
CURRENT_OUTLINES["validation"] = CURRENT_OUTLINES["development"]
CURRENT_OUTLINES["evaluation"] = CURRENT_OUTLINES["development"]
CURRENT_OUTLINES['yupu'] = [('问题与方法','Question and method',('start','pipeline','scope')),('结果与解释','Results and interpretation',('evidence-summary','recovery-results','next')),('逐段查证与资料','Clip evidence and sources',('experiment-route','review','proposal'))]
CURRENT_OUTLINES['index'] = [('研究设计','Study design',('start','review','method','scope')),('实验证据与结论','Evidence and conclusions',('experiment-route','findings','sources'))]
CURRENT_OUTLINES['jingdi'] = [('过程与结果','Process & results',('start','process','baseline','recovery')),('解释与策略','Findings & policies',('findings','strategies','figure')),('代码与来源','Code & sources',('code','sources'))]
CURRENT_OUTLINES['christina'] = [('过程与评估','Process & evaluation',('start','process','baseline')),('统计与结论','Statistics & findings',('statistics','findings')),('代码与来源','Code & sources',('code','sources'))]
CURRENT_OUTLINES['conclusions'] = [('结果对照','Evidence comparison',('start','evidence','history')),('原则与适用范围','Principles & scope',('principles','limits')),('导出与来源','Export & sources',('download',))]
CURRENT_OUTLINES['costs']=[('AP 与 PR 曲线','AP & PR curves',('start','ap')),('正式计时','Formal timing',('system-cost','correction-cost')),('来源与核验','Sources & verification',('sources',))]
CURRENT_OUTLINES['replication'] = [('事件选择','Event selection',('start','eligibility')),('结果与配对','Results and pairs',('results','events','paired')),('来源','Sources',('records',))]
CURRENT_OUTLINES['replication-baselines'] = [('样本去向','Sample selection',('start','coverage')),('视频与评分','Clips and scores',('viewer','scores','follow-up'))]
CURRENT_OUTLINES['documents'] = [('研究与数据','Study and data',('start','approved-design','downloads')),('方案与证据范围','Proposal and evidence limits',('proposal','team-assets'))]
for _retired in ("recovery-long", "recovery-cohort", "recovery-natural"):
    CURRENT_OUTLINES[_retired] = [("当前入口", "Current entry points", ("start", "current"))]


def fold_course_navigation(text, language, current="handbook", aligned=False):
    """Group a page's outline while retaining every original destination."""
    en = language == "en"

    def render(match):
        if current == "handbook":
            groups = re.findall(
                r'<span class="nav-group">(.*?)</span>(.*?)(?=<span class="nav-group">|$)',
                match[1],
                flags=re.S,
            )
        else:
            links = {
                key: html
                for html, key in re.findall(
                    r'(<a\b[^>]*href="#([^"]+)"[^>]*>.*?</a>)', match[1], re.S
                )
            }
            hero = re.search(r'<main\b.*?<section\b[^>]*\bid="([^"]+)"', text, re.S)
            if hero and hero[1] not in links:
                links = {
                    hero[1]: f'<a href="#{hero[1]}">'
                    + ("Page overview" if en else "页面概览")
                    + "</a>",
                    **links,
                }
            groups = []
            outlines = CURRENT_OUTLINES.get(current) if aligned else None
            for zh, english, keys in (outlines or PROJECT_OUTLINES.get(current, [("内容", "Contents", tuple(links))])):
                content = "".join(links.pop(key, "") for key in keys)
                if content:
                    title = f"{len(groups) + 1} · {english if en else zh}"
                    groups.append((title, content))
            if links:
                groups.append(
                    ("More content" if en else "其他内容", "".join(links.values()))
                )
        return (
            '<nav id="course-nav">'
            + render_navigation_groups(groups, language)
            + "</nav>"
        )

    text = re.sub(
        r'<nav id="course-nav">(.*?)</nav>', render, text, count=1, flags=re.S
    )
    label = "Locate current section" if en else "定位当前章节"
    button = (
        f'<button id="locate-current-section" type="button" aria-label="{label}" hidden>'
        + ("Current section" if en else "定位当前")
        + "</button>"
    )
    return re.sub(
        r'(<p class="nav-label">.*?)(</p>)', r"\1" + button + r"\2", text, count=1
    )


def team_navigation(language, current, output):
    """Keep the shared study outline stable, with evidence filed under its owner."""
    from .current_release import SUPPLEMENT
    from .replication_site import INDEX as replication_index

    en = language == 'en'
    suffix = '.en' if en else ''
    has_replication = (output / replication_index).is_file()
    has_costs = (output / 'current-results' / SUPPLEMENT / 'website-data.json').is_file()
    default_target = {'results': 'results#viewer', 'program': 'program#calls',
                      'recovery': 'recovery#events'}.get(current, current)

    def route(target, zh, english, css='', section_link=False):
        page, _, anchor = target.partition('#')
        url = f'{page}{suffix}.html' + (f'#{anchor}' if anchor else '')
        attrs = f' class="{css}"' if css else ''
        if not section_link:
            attrs += f' data-route-page="{page}"'
            if anchor:
                attrs += f' data-route-section="{anchor}"'
        if target == default_target:
            attrs += ' aria-current="page"'
        return f'<a href="{url}"{attrs}>{escape(english if en else zh)}</a>'

    split_pages = [
        ('development', '开发集', 'Development'),
        ('validation', '验证集', 'Validation'),
        ('evaluation', '保留集复分析', 'Held-out reanalysis'),
    ]
    if has_replication:
        split_pages.extend([
            ('replication', '事件筛选与配对', 'Event selection and pairing'),
            ('replication-baselines', '新增开发视频选样', 'Additional clip selection'),
        ])
    sources = [
        ('dataset', '原始视频与 GT', 'Video and ground truth'),
        ('runs', '运行记录与下载', 'Run records and downloads'),
        ('documents', '方案与资料', 'Proposal and documents'),
    ]
    def subfolder(zh, english, items):
        opened = ' open' if any(current == target.partition('#')[0] for target, *_ in items) else ''
        return (f'<details class="member-folder"{opened}><summary>{english if en else zh}</summary>'
                + ''.join(route(*item) for item in items) + '</details>')

    def member(slug, zh, english, items, folders=()):
        overview = route(slug, zh, english, 'member-home')
        body = ''.join(route(*item, section_link=item[0].startswith(slug+'#')) for item in items)
        body += ''.join(subfolder(*folder) for folder in folders)
        targets = [target for target, *_ in items]
        targets.extend(target for _, _, group in folders for target, *_ in group)
        descendant = default_target in targets
        here = current == slug or descendant
        label = f'{slug.title()} study resources' if en else f'{slug.title()} 的实验资料'
        return (f'<div class="member-entry{" is-current" if here else ""}" data-member="{slug}">{overview}'
                f'<details class="member-resources" name="member-resources"{" open" if descendant else ""}>'
                f'<summary aria-label="{label}" title="{label}"></summary><div class="member-links">{body}</div></details></div>')

    yupu = [('experiments', '实验方法与纠正规则', 'Method and correction protocol'),
            ('results#viewer', '六格视频、曲线与结论', 'Six-panel video, curves and findings'),
            ('recovery#events', '逐事件比较 N/H/R', 'Compare N/H/R by event')]
    if has_costs:
        yupu.append(('costs', '检测精度与运行成本', 'Detection accuracy and cost'))
    members = [
        member('christina', 'Christina · 统计复核', 'Christina · Statistical checks', [
            ('christina#baseline', '39 段留出评估', '39-clip held-out evaluation'),
            ('christina#statistics', '配对统计与不确定性', 'Paired statistics and uncertainty'),
            ('christina#code', '配对统计源码', 'Paired statistics code'),
            ('christina#sources', '评分与复算来源', 'Scores and analysis sources')]),
        member('jingdi', 'Jingdi · 跟踪与策略', 'Jingdi · Tracking policies', [
            ('jingdi#baseline', '完整系统评分', 'Full-system scores'),
            ('jingdi#recovery', '保留与重置结果', 'Retain/reset results'),
            ('jingdi#figure', '纠正曲线', 'Correction curves'),
            ('jingdi#strategies', '三项策略诊断', 'Three policy diagnostics'),
            ('jingdi#code', '跟踪与策略源码', 'Tracking and policy code'),
            ('jingdi#sources', '原始报告', 'Original reports')]),
        member('yupu', 'Yupu · 跟踪与纠正', 'Yupu · Tracking and correction', yupu,
               [('按数据集查结果', 'Results by dataset', split_pages),
                ('数据、运行记录与资料', 'Data, run records and documents', sources)]),
    ]
    return (route('index', '研究问题与实验设计', 'Research question and design', 'study-destination')
            + route('program#calls', '代码入口 · 调用图与源码', 'Code · Call map and source', 'study-destination')
            + route('program#parameters', '实验参数设置', 'Experiment parameters', 'study-destination')
            + '<div class="member-studies"><strong>' + ('Member studies' if en else '三组实验记录')
            + '</strong>' + ''.join(members) + '</div>'
            + route('conclusions', '结果对照与综合结论', 'Comparative results and conclusions', 'study-destination'))


WORKSPACE_ICONS = {
    "project": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
    "learning": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M12 5v15M12 5C9 3 5 3 2.5 4v14c3-1 6.5-1 9.5 2 3-3 6.5-3 9.5-2V4C19 3 15 3 12 5Z"/></svg>',
    "presentation": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2 4h20M4 4v13h16V4M12 17v4m-4 1 4-3 4 3"/></svg>',
}


def workspace_switcher(language, workspace, presentation):
    en = language == "en"
    suffix = ".en" if en else ""
    switcher = (
        '<nav id="workspace-switcher" class="workspace-switcher" aria-label="'
        + ("Switch workspace" if en else "切换区域")
        + '">'
    )
    areas = [
        ("project", "index", "项目", "Project"),
        ("learning", "handbook", "教学", "Learn"),
    ]
    if presentation:
        areas.append(("presentation", "presentation", "演示", "Presentation"))
    for area, slug, zh, english in areas:
        # This is a location switch, so direct links also work offline without JS.
        active = ' aria-current="true"' if area == workspace else ""
        switcher += (
            f'<a href="{slug}{suffix}.html" data-workspace="{area}"{active}>'
            + WORKSPACE_ICONS[area]
            + f"<span>{english if en else zh}</span></a>"
        )
    return switcher + "</nav>"


def decorate_page(text, language, current, output=None):
    current_release = bool(output and (Path(output) / "current-results/manifest.json").is_file())
    from .team_site import INDEX as TEAM_INDEX
    team_release = current_release and (Path(output) / TEAM_INDEX).is_file()
    if 'id="project-navigation"' in text:
        return text
    en = language == "en"
    suffix = ".en" if en else ""
    learning = current in {"handbook", "math", "research"}
    workspace = "learning" if learning else "project"
    switcher = workspace_switcher(language, workspace, team_release)
    text = text.replace(
        '<div class="top-actions">', switcher + '<div class="top-actions">', 1
    )
    text = re.sub(r"<body\b", f'<body data-workspace="{workspace}"', text, count=1)
    text = re.sub(
        r'(<button id="menu-toggle"[^>]*>).*?(</button>)',
        r"\g<1>" + ("Menu" if en else "目录") + r"\2",
        text,
        count=1,
    )
    if learning:
        entries = [
            ("handbook", "课程手册", "Course handbook"),
            ("math", "数学与实现", "Math & implementation"),
            ("research", "技术脉络与来源", "History & sources"),
        ]
        destinations = "".join(
            f'<a href="{journey.href(slug, language)}"'
            + (' aria-current="page"' if current == slug else '')
            + f'>{escape(english if en else zh)}</a>'
            for slug, zh, english in entries
        )
    else:
        def stage_link(slug):
            active = ' aria-current="page"' if current == slug else ""
            # Keep the current-page link at the page root, without a forced scroll.
            target = journey.stage_href(journey.BY_PAGE[slug], language) if slug != "index" and not active else journey.href(slug, language)
            return f'<a href="{target}" data-route-page="{slug}"{active}>{escape(journey.label(slug, language))}</a>'

        if team_release:
            destinations = team_navigation(language, current, Path(output))
        elif current_release:
            current_groups = [
                (("项目与程序", "Project & program"), (("index", "实验总览", "Overview"), ("results#viewer", "六格视频、曲线与结论", "Six-panel video, curves & findings"), ("program#calls", "程序调用关系", "Program calls"), ("program#parameters", "实验参数设置", "Experiment parameters"), ("dataset", "数据与 GT", "Data & GT"), ("documents", "方案与资料", "Design & documents"))),
                (("实验结果", "Experiment results"), (("development", "开发集基线与纠正事件", "Development baselines & events"), ("validation", "验证集基线与纠正事件", "Validation baselines & events"), ("evaluation", "保留集复分析", "Evaluation reanalysis"), ("recovery", "全部事件：保留与重置", "All events: retain & reset"))),
                (("方法与查证", "Method & verification"), (("experiments", "纠正与保留／重置流程", "Correction and retain/reset protocol"), ("costs", "AP 与性能成本", "AP & performance cost"), ("runs", "验收与数据下载", "Verification & downloads"))),
            ]
            from .replication_site import INDEX
            if (Path(output) / INDEX).is_file():
                title, entries = current_groups[1]
                current_groups[1] = (title, (*entries,
                    ("replication", "事件资格与跨模型对照", "Eligibility & cross-model comparison")))
            def destination(target, zh, english):
                page, separator, anchor = target.partition('#')
                selected = current == page and (not separator or anchor != 'parameters')
                section = f' data-route-section="{anchor}"' if separator else ''
                return f'<a href="{page}{suffix}.html' + ('#'+anchor if separator else '') + f'" data-route-page="{page}"' + section + (' aria-current="page"' if selected else '') + f'>{escape(english if en else zh)}</a>'
            destinations = render_navigation_groups([
                (english if en else zh, "".join(destination(slug,z,e) for slug,z,e in entries))
                for (zh, english), entries in current_groups
            ], language, prefix="project-group", current_page=True)
        else:
            destinations = render_navigation_groups(
            [
                (journey.tr(language, title), "".join(stage_link(key) for key in keys))
                for title, keys in journey.GROUPS
            ],
            language,
            prefix="project-group",
            current_page=True,
        )
    title = (
        ("Learning area" if en else "教学区")
        if learning
        else ("Project area" if en else "项目区")
    )
    description = (
        ("Models, lessons & references" if en else "模型原理 · 课程与参考")
        if learning
        else (
            "Experiments, results & implementation" if en else "实验进展 · 结果与实现"
        )
    )
    html = (
        f'<div class="workspace-context">{WORKSPACE_ICONS[workspace]}<div><strong>{title}</strong>'
        + f"<p>{description}</p></div></div>"
        '<nav id="project-navigation" class="project-navigation" aria-label="'
        + title
        + '">'
        + destinations
        + "</nav>"
    )
    # The workspace selector replaces the old folded global page list.
    text = re.sub(r'<a class="reader-back"[^>]*>.*?</a>', "", text, count=1)
    text = re.sub(
        r'(<p class="nav-label">).*?(</p>)',
        r"\g<1>"
        + (
            ("Course contents" if en else "课程目录")
            if current == "handbook"
            else ("On this page" if en else "本页目录")
        )
        + r"\2",
        text,
        count=1,
    )
    if current == "handbook":
        # Keep experiment destinations in the project area, outside the course menu.
        text = re.sub(
            r'<a id="(?:experiment|dataset|results)-nav-link"[^>]*>.*?</a>', "", text
        )
        text = text.replace(
            'href="#overview"><span class="brand-mark">',
            f'href="index{suffix}.html"><span class="brand-mark">',
            1,
        )
    text = text.replace(
        '<div class="sidebar-inner">', '<div class="sidebar-inner">' + html, 1
    )
    text = text.replace(
        "</style>", (WEB / "navigation.css").read_text(encoding="utf-8") + "</style>", 1
    )
    if current == "index":
        text = re.sub(r'<a class="reader-back"[^>]*>.*?</a>', "", text, count=1)
    if current == "handbook":
        text = connect_lessons(text, language)
        text = re.sub(
            r'(<section id="chapter-7".*?</section>)(\s*)(<section id="chapter-6".*?</section>)',
            r"\3\2\1",
            text,
            count=1,
            flags=re.S,
        )
        # Make the local menu follow the same model -> scoring -> study sequence.
        text = re.sub(
            r'(<a href="#chapter-7">.*?</a>)(<a href="#chapter-6">.*?</a>)',
            r"\2\1",
            text,
            count=1,
        )
        text = fold_course_navigation(text, language)
    else:
        if current in journey.BY_PAGE and not current_release:
            text = text.replace("</section>", journey.stage_brief(current, output, language) + "</section>", 1)
            text = text.replace("<footer>", journey.stage_turns(current, language) + "<footer>", 1)
        text = text.replace(
            "</section>", contextual_links(language, current) + "</section>", 1
        )
        if not learning:
            outline = 'yupu' if current_release and not team_release and current == 'index' else current
            text = fold_course_navigation(text, language, outline, aligned=current_release)
    text = text.replace(
        "</body>",
        "<script>"
        + (WEB / "reading-position.js").read_text(encoding="utf-8")
        + "</script><script>"
        + (WEB / "navigation.js").read_text(encoding="utf-8")
        + "</script></body>",
        1,
    )
    if not learning and 'class="project-video-player"' in text:
        text = text.replace(
            "</body>",
            "<script>" + (WEB / "project-video.js").read_text(encoding="utf-8") + "</script></body>",
            1,
        )
    return text.replace("← 返回学习主线", "← 项目总览").replace(
        "← Back to the handbook", "← Project overview"
    )
