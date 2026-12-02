"""Readable call relationships for an existing baseline's verified source snapshot.

Parse source as text; never import or execute the experiment package.
"""
import ast
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re

WEB = Path(__file__).with_name("web")


def read_source(raw, expected, name):
    digest = sha256(raw).hexdigest()
    if digest != expected:
        raise ValueError(f"Snapshot fingerprint differs: {name}")
    text = raw.decode("utf-8-sig")
    definitions = {}
    calls = {}

    def collect(nodes, parent=""):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qualified = parent + node.name
                definitions[qualified] = node.lineno
                if not isinstance(node, ast.ClassDef):
                    calls[qualified] = {ast.unparse(c.func): c.lineno for c in ast.walk(node)
                                        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                                        and isinstance(c.func.value, ast.Name)}
                collect(node.body, qualified + ".")

    collect(ast.parse(text).body)
    return {"sha256": digest, "definitions": definitions, "calls": calls, "text": text}


def snapshot_catalog(output, manifest):
    """Create derived, line-linked reading views without altering frozen sources."""
    if not manifest:
        return {}
    prefix = manifest["prefix"]
    if not re.fullmatch(r"pilot-results/[A-Za-z0-9_-]+/", prefix):
        raise ValueError("Unsafe snapshot prefix")
    output = Path(output)
    catalog = {}
    for name, expected in manifest["summary"]["source_files"].items():
        if not re.fullmatch(r"[a-z_][a-z0-9_]*\.py", name):
            raise ValueError("Unsafe snapshot source name")
        raw = (output / prefix / "code" / (name + ".txt")).read_bytes()
        catalog[name] = read_source(raw, expected, name)
    destination = output / "baseline-code"
    destination.mkdir(exist_ok=True)
    back = ("program", "calls") if (output / "current-results/manifest.json").is_file() else ("results", "code")
    for name, item in catalog.items():
        write_source_views(destination, name, item, prefix + "code/" + name + ".txt",
                           ("本次基线源码", "Baseline snapshot"), manifest["run"], back)
    (destination / "manifest.json").write_text(json.dumps({
        "kind": "derived-reading-views-of-frozen-baseline-source",
        "run": manifest["run"],
        "files": {name: {k: item[k] for k in ("sha256", "definitions")} for name, item in catalog.items()},
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return catalog


def write_source_views(destination, name, item, raw_path, titles, version, back):
    css = (WEB / "tutorial.css").read_text(encoding="utf-8")
    lines = "".join(
        f'<span class="snapshot-source-line" id="L{n}"><a href="#L{n}">{n}</a> {escape(line)}\n</span>'
        for n, line in enumerate(item["text"].splitlines(), 1)
    )
    for language in ("zh", "en"):
        en = language == "en"
        suffix, other = (".en", "") if en else ("", ".en")
        t = lambda zh, english: english if en else zh
        options = "".join(
            f'<li><a href="#L{line}"><code>{escape(function)}</code> · L{line}</a></li>'
            for function, line in item["definitions"].items()
        )
        page = f'''<!doctype html><html lang="{t('zh-CN','en')}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name} · {escape(t(*titles))} · CS550</title><style>{css}
body{{padding:24px;max-width:1200px;margin:auto}}h1{{font-size:28px}}pre{{overflow:auto;white-space:pre}}.snapshot-source-line{{scroll-margin-top:20px}}.snapshot-source-line:target{{background:#25453a;color:#fff}}.snapshot-source-line>a{{display:inline-block;min-width:4ch;text-align:right;user-select:none}}.snapshot-functions{{columns:2;list-style:none;padding:0}}.snapshot-functions li{{break-inside:avoid}}@media(max-width:600px){{.snapshot-functions{{columns:1}}body{{padding:16px}}}}
</style></head><body><nav><a href="../{back[0]}{suffix}.html#{back[1]}">{t('← 返回代码导读','← Back to the code guide')}</a> · <a id="snapshot-language" href="{name}{other}.html">{t('English','中文')}</a> · <a href="../{escape(raw_path)}">{t('原始源码文本','Original source text')}</a></nav><h1>{name}</h1><p>{escape(t(*titles))} · <code>{escape(version)}</code></p><p class="small">SHA-256: {item['sha256']}</p><details><summary>{t('按函数定位','Find a function')}</summary><ul class="snapshot-functions">{options}</ul></details><pre><code>{lines}</code></pre><script>document.getElementById('snapshot-language').addEventListener('click',event=>{{if(/^#L[0-9]+$/.test(location.hash))event.currentTarget.hash=location.hash;}});</script></body></html>'''
        (destination / (name + suffix + ".html")).write_text(page, encoding="utf-8")


def call_map(manifest, catalog, language):
    en = language == "en"
    t = lambda zh, english: english if en else zh
    suffix = ".en" if en else ""

    def ref(name, function=None, description=""):
        item = catalog.get(name)
        line = item and item["definitions"].get(function)
        title = name.removesuffix(".py") + "." + function + "()" if function else name
        if not item or (function and line is None):
            return ""
        href = "baseline-code/" + name + suffix + ".html" + (f"#L{line}" if line else "")
        return f'<a class="snapshot-call-node" href="{href}"><code>{escape(title)}</code><small>{escape(description)}{f" · L{line}" if line else ""}</small></a>'

    def branch(name, function, description, children=()):
        content = ref(name, function, description)
        if not content:
            return ""
        return '<li>' + content + ('<ul>' + "".join(children) + '</ul>' if children else '') + '</li>'

    def external(name, caller, api, description):
        line = catalog[name]["calls"].get(caller, {}).get(api)
        if line is None:
            return ""
        href = f"baseline-code/{name}{suffix}.html#L{line}"
        action = t("查看调用处", "View call site")
        return (f'<li><a class="snapshot-call-node snapshot-external" href="{href}"><code>{escape(api)}()</code>'
                f'<small>{escape(description)}</small><small>{action} · {name} L{line}</small></a></li>')

    def stage(number, title, description, body, opened=False):
        return f'<details class="snapshot-call-stage"{" open" if opened else ""}><summary><span class="snapshot-step">{number:02d}</span><span><strong>{title}</strong><small>{description}</small></span><span class="snapshot-expand" aria-hidden="true">+</span></summary><div class="snapshot-stage-body">{body}</div></details>'

    archive_groups = [
        (t("运行与模型", "Coordinator and models"), ("run.py", "detector.py", "bytetrack.py", "sam_baseline.py", "sam_io.py")),
        (t("数据与通用支持", "Data and shared support"), ("dataset.py", "common.py", "runtime.py", "__init__.py")),
        (t("评分、报告与复核", "Scoring, reports and verification"), ("evaluate.py", "diagnose.py", "report.py", "render.py", "verify.py")),
        (t("独立 H/R 流程", "Separate H/R workflow"), ("recovery.py", "recovery_events.py", "recovery_engines.py", "recovery_state.py", "recovery_metrics.py", "recovery_repeat.py", "recovery_report.py")),
        (t("准备、审计与浏览服务", "Preparation, audit and preview server"), ("prepare.py", "audit.py", "serve.py")),
    ]
    grouped = []
    covered = set()
    for label, names in archive_groups:
        existing = [name for name in names if name in catalog]
        if existing:
            covered.update(existing)
            grouped.append('<div><h4>' + label + '</h4><div class="snapshot-file-links">' + ''.join(ref(name) for name in existing) + '</div></div>')
    rest = set(catalog) - covered
    if rest:
        grouped.append('<div><h4>' + t('其他已保存文件', 'Other saved files') + '</h4>' + ''.join(ref(name) for name in sorted(rest)) + '</div>')
    archive = '<details class="snapshot-archive"><summary>' + t(f'全部 {len(catalog)} 个源码文件 · 按职责查找', f'All {len(catalog)} source files · browse by responsibility') + '</summary><div class="snapshot-file-groups">' + ''.join(grouped) + '</div></details>'
    required = {"run.py": ("main", "execute"), "detector.py": ("detect_video",), "bytetrack.py": ("run_bytetrack",), "sam_baseline.py": ("run_sam", "_run_sam"), "evaluate.py": ("evaluate_all",), "dataset.py": ("read_manifest", "load_ground_truth"), "diagnose.py": ("diagnose",)}
    if any(function not in catalog.get(name, {}).get("definitions", {}) for name, functions in required.items() for function in functions):
        return '<p>' + t('这份快照没有包含完整的基线调用入口，可按职责查看实际保存的文件。', 'This snapshot does not include the full baseline entry points. Browse the files actually saved below.') + '</p>' + archive

    checks = '<ul class="snapshot-call-tree snapshot-columns">' + ''.join([
        branch('__init__.py', 'configure_runtime', t('配置运行环境', 'Configure runtime')),
        branch('runtime.py', 'environment', t('记录设备、依赖与随机种子', 'Record device, dependencies and seed')),
        branch('runtime.py', 'checked_weight', t('校验固定权重与哈希', 'Check fixed weights and hashes')),
        branch('evaluate.py', 'metric_objects', t('加载固定版本 TrackEval', 'Load pinned TrackEval')),
        branch('evaluate.py', 'self_checks', t('评分器自检', 'Evaluator self-checks')),
        branch('dataset.py', 'read_manifest', t('读取有序原图路径与样本信息', 'Read ordered RGB paths and sample metadata')),
    ]) + '</ul>'
    a0 = '<ul class="snapshot-call-tree">' + branch('detector.py', 'detect_video', t('每段视频先生成共享 YOLO 缓存', 'Build the shared YOLO cache for each video'), [external('detector.py', 'detect_video', 'model.predict', t('Ultralytics · 框、类别、分数、mask', 'Ultralytics · boxes, classes, scores and masks'))]) + '</ul><div class="snapshot-data-edge">↓ ' + t('缓存 observations → A0 每帧使用；B0 在提示时刻取框', 'Cached observations → A0 every frame; B0 boxes at prompt steps') + '</div><ul class="snapshot-call-tree">' + branch('bytetrack.py', 'run_bytetrack', t('A0：框关联得到 ID，最终 mask 沿用 YOLO', 'A0: associate boxes into IDs; final masks remain YOLO masks'), [external('bytetrack.py', 'run_bytetrack', 'tracker.update', t('ByteTrack · 运动预测、两阶段关联、轨迹管理', 'ByteTrack · motion, two-stage association and lifecycle'))]) + '</ul>'
    sam = '<ul class="snapshot-call-tree">' + branch('sam_baseline.py', 'run_sam', t('B0 入口：RGB ＋缓存中的周期性 YOLO 框', 'B0 entry: RGB + periodic boxes from the YOLO cache'), [branch('sam_io.py', 'synchronized_sam_offload', t('CPU 卸载时的 CUDA 同步保护', 'CUDA synchronization for CPU offload')), branch('sam_baseline.py', '_run_sam', t('管理每一帧的传播、刷新与旧目标删除', 'Manage propagation, refresh and retirement'), [branch('sam_baseline.py', 'init_png_state', t('初始化视频状态与原图加载器', 'Initialize video state and RGB loader'), [external('sam_baseline.py', 'init_png_state', 'predictor.init_state', t('SAM 视频状态', 'SAM video state'))]), branch('sam_baseline.py', 'propagate_one', t('逐帧传播已有目标', 'Propagate existing objects one frame'), [external('sam_baseline.py', 'propagate_one', 'predictor.propagate_in_video', t('SAM 生成当前 mask', 'SAM generates the current mask'))]), external('sam_baseline.py', '_run_sam', 'predictor.add_new_points_or_box', t('首帧／刷新帧：将 YOLO 框作为提示，仍由 SAM 生成 mask', 'First/refresh frames: YOLO boxes prompt SAM-generated masks')), external('sam_baseline.py', '_run_sam', 'predictor.propagate_in_video_preflight', t('将提示帧的输出编码到后续记忆', 'Encode prompted outputs for subsequent memory'))])]) + '</ul>'
    scoring = '<div class="snapshot-gt-gate">' + ref('dataset.py', 'load_ground_truth', t('本自动基线：A0/B0 推理完成后才读取 GT', 'Automatic baseline: load GT after A0/B0 inference')) + '</div><div class="snapshot-data-edge">↓ ' + t('同一 GT 与各自预测交给以下两个函数', 'The same GT and each pipeline’s predictions feed both calls') + '</div><ul class="snapshot-call-tree snapshot-columns">' + branch('diagnose.py', 'diagnose', t('逐帧匹配、漏检／误检与错误线索', 'Frame matches, FP/FN and diagnostic clues'), [branch('common.py', 'mask_iou', t('像素交并比', 'Mask intersection-over-union'))]) + branch('evaluate.py', 'evaluate_all', t('分视频／类别评分后汇总', 'Score and combine videos/classes'), [branch('evaluate.py', 'similarity_data', t('构造 mask IoU 与身份输入', 'Construct mask-IoU and identity inputs')), external('evaluate.py', 'evaluate_all', 'metric.eval_sequence', t('TrackEval · HOTA、IDF1、CLEAR', 'TrackEval · HOTA, IDF1 and CLEAR'))]) + '</ul>'
    main = '<div class="snapshot-entry">' + ref('run.py', 'main', t('解析参数', 'Parse arguments')) + '<span aria-hidden="true">→</span>' + ref('run.py', 'execute', t('总调度：依次调用下方四个阶段', 'Coordinator: call the four stages below in order')) + '</div><div class="snapshot-call-sequence">' + stage(1, t('检查环境与输入', 'Check runtime and inputs'), t('先校验，再开始本次基线', 'Validate before inference'), checks) + stage(2, t('YOLO → A0 / ByteTrack', 'YOLO → A0 / ByteTrack'), t('逐段执行：检测缓存 → 身份关联', 'Per video: detector cache → identity association'), a0, True) + stage(3, t('B0 / SAM 2.1', 'B0 / SAM 2.1'), t('完成各视频 A0 后，再逐段运行 B0', 'After A0 for all videos, run B0 for each video'), sam, True) + stage(4, t('GT → 诊断与评分', 'GT → diagnostics and scores'), t('诊断和评分分别由 execute() 调用', 'execute() calls diagnostics and scoring separately'), scoring, True) + '</div>'

    post = '<div class="snapshot-command-grid"><article><h4>' + t('生成报告与视频', 'Build reports and videos') + '</h4><ul class="snapshot-call-tree">' + branch('report.py', 'main', '', [branch('report.py', 'build', t('读取已保存预测、GT 与评分', 'Read saved predictions, GT and scores'), [branch('render.py', 'comparison', t('绘制六格对比帧', 'Render six-panel comparison frames')), branch('render.py', 'VideoWriter', t('写入浏览视频', 'Write browsing videos'))])]) + '</ul></article><article><h4>' + t('复核已保存结果', 'Verify saved results') + '</h4><ul class="snapshot-call-tree">' + branch('verify.py', 'main', '', [branch('verify.py', 'verify', t('读取保存的预测与来源记录', 'Read saved predictions and provenance'), [branch('bytetrack.py', 'run_bytetrack', t('从 YOLO 缓存重放 A0 关联', 'Replay A0 association from cached YOLO outputs')), branch('evaluate.py', 'evaluate_all', t('重算评分并核对', 'Recompute and compare scores'))])]) + '</ul></article></div>'
    hr = '<ul class="snapshot-call-tree">' + branch('recovery.py', 'main', '', [branch('recovery.py', 'execute', t('独立的受控纠正实验入口', 'Separate controlled-correction entry point'), [branch('recovery_events.py', 'resolve_events', t('解析事件、纠正框与指定旧 ID', 'Resolve events, boxes and designated old IDs')), branch('recovery_engines.py', 'ByteEngine', t('A 的重放、状态复制与单次纠正', 'A replay, state forks and one correction')), branch('recovery_engines.py', 'SamEngine', t('B 的重放、状态复制与单次纠正', 'B replay, state forks and one correction')), branch('recovery_state.py', 'state_digest', t('核对分支状态', 'Check branch state')), branch('recovery_metrics.py', 'evaluate_recovery', t('使用 GT 评估纠正后的轨迹', 'Score corrected trajectories with GT'))])]) + '</ul><p class="small">' + t('此处仅说明同一归档中的独立 H/R 入口；它不属于本页五段自动基线的执行链。', 'This identifies the separate H/R entry in the same archive; it is outside this page’s five-clip automatic baseline chain.') + '</p><p><a href="experiments' + suffix + '.html#walkthrough">' + t('继续看 H/R 的 N / H / R 完整流程 →', 'Continue to the complete N / H / R workflow →') + '</a></p>'
    preparation = '<ul class="snapshot-call-tree snapshot-columns">' + branch('audit.py', 'main', t('独立命令：审计原始数据包', 'Separate command: audit source archives')) + branch('prepare.py', 'main', t('独立命令：导出 RGB 与 GT 样本', 'Separate command: export RGB and GT samples'), [branch('prepare.py', 'prepare', '', [branch('prepare.py', 'export_sample', t('写出样本文件与清单', 'Write sample files and manifest'))])]) + branch('serve.py', 'Handler', t('本归档的浏览服务处理器', 'Preview handler in this archive')) + '</ul>'
    return '<div class="snapshot-call-map" aria-label="' + t('本次基线源码调用关系', 'Call relationships in this baseline snapshot') + '"><p class="small snapshot-map-legend">' + t('点击项目函数查看定义。虚线框是第三方库接口，点击可查看本项目调用它的那一行。带加减号的阶段标题可展开或收起。', 'Open a project function to see its definition. Dashed boxes open the line where the project calls a third-party library. Expand or collapse stages with the + or − control.') + '</p>' + main + '<h3>' + t('独立入口：报告与复核', 'Separate entry points: reports and verification') + '</h3><p class="small">' + t('以下命令各自启动，不由 run.execute() 自动触发。', 'These commands start separately from run.execute().') + '</p>' + post + '<details class="snapshot-auxiliary"><summary>' + t('H/R 调用关系 · 另一条实验链', 'H/R calls · a separate experiment chain') + '</summary>' + hr + '</details><details class="snapshot-auxiliary"><summary>' + t('数据准备、审计与浏览服务', 'Data preparation, audit and preview service') + '</summary>' + preparation + '</details>' + archive + '</div>'
