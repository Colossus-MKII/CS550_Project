"""Read-only member evidence import and bilingual cross-member reporting."""
import argparse
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from .comparison_chart import baseline_error_chart
from .current_release import MARKER, public, read, write_json

ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'current-results/team/'
INDEX = PREFIX + 'manifest.json'
COMMITS = {'jingdi': '79727bf3014c64375265a083c9dc3a1962543db4',
           'christina': 'ee8393c77bfe562afc805cb23a72d4be684679de'}
BRANCHES = {'jingdi': 'JD-branch', 'christina': 'christina-branch'}
SLUGS = ('christina', 'jingdi', 'yupu', 'conclusions')
CHRISTINA_ROOT = 'experiments/runs/heldout-eval-kill-20261116-c/'
CHRISTINA_ANALYSIS = 'experiments/analysis/heldout_39/'
SOURCES = {
    'jingdi': {
        'report.en.html.txt': 'output/html/cs550-tracking-report-en.html',
        'report.zh.html.txt': 'output/html/cs550-tracking-report-zh.html',
        'report.en.tex.txt': 'docs/report/report.tex',
        'report.zh.tex.txt': 'docs/report/report_zh.tex',
        'tables.tex.txt': 'docs/report/tables.tex',
        'report.en.pdf': 'docs/report/report.pdf',
        'report.zh.pdf': 'docs/report/report_zh.pdf',
        'heldout.en.png': 'docs/report/figures/heldout-yolo-en.png',
        'heldout.zh.png': 'docs/report/figures/heldout-yolo-zh.png',
        'cat-2689.png': 'experiments/results/sam-output-gate-20261129/cat-2689.png',
        'strategies.zh.txt': 'experiments/results/sam-output-gate-20261129/RESULTS_ZH.txt',
        'strategy-plan.json': 'experiments/results/sam-output-gate-20261129/plan.json',
        'relink-plan.json': 'experiments/results/sam-output-gate-20261129/relink-plan.json',
        'choice-plan.json': 'experiments/results/sam-output-gate-20261129/recovery-choice-plan.json',
        'config.json': 'experiments/tracking_lab/defaults/stage1.json',
        'split.json': 'experiments/manifests/ytvis2021-200-seed550-v1.json',
        'relink.py.txt': 'experiments/scripts/evaluate_sam_relink.py',
        'output-gate.py.txt': 'experiments/scripts/evaluate_sam_output_gate.py',
        'recovery-choice.py.txt': 'experiments/scripts/evaluate_sam_recovery_choice.py',
        **{name+'.txt': 'experiments/tracking_lab/'+name for name in (
            'run.py', 'detector.py', 'bytetrack.py', 'sam_baseline.py', 'evaluate.py',
            'recovery.py', 'recovery_engines.py', 'sam_relink.py', 'sam_output.py')},
    },
    'christina': {
        'metrics.json': CHRISTINA_ROOT + 'metrics.json',
        'config.json': CHRISTINA_ROOT + 'config.json',
        'verification.json': CHRISTINA_ROOT + 'verification.json',
        'scores.txt': CHRISTINA_ROOT + 'scores-readable.txt',
        'selection.json': 'experiments/runs/heldout-inputs/eval-selection-39.json',
        'exclusion.json': 'experiments/runs/heldout-inputs/exclusion-2981.json',
        'statistics-readme.txt': CHRISTINA_ANALYSIS + 'README.md',
        '_common.py.txt': CHRISTINA_ANALYSIS + '_common.py',
        'bootstrap.py.txt': CHRISTINA_ANALYSIS + 'bootstrap.py',
        'sign_test.py.txt': CHRISTINA_ANALYSIS + 'sign_test.py',
    },
}


class Tables(HTMLParser):
    """Extract published cells, retaining their reported precision."""
    def __init__(self, text):
        super().__init__(); self.tables=[]; self.table=None; self.row=None; self.cell=None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == 'table': self.table=[]; self.tables.append(self.table)
        elif tag == 'tr': self.row=[]
        elif tag in ('th','td'): self.cell=[]

    def handle_data(self, data):
        if self.cell is not None: self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ('th','td') and self.cell is not None:
            self.row.append(' '.join(''.join(self.cell).split())); self.cell=None
        elif tag == 'tr' and self.row is not None and self.table is not None:
            self.table.append(self.row); self.row=None
        elif tag == 'table': self.table=None


def import_source(output, member, commit, name, source):
    raw = subprocess.check_output(['git','show',commit+':'+source], cwd=ROOT)
    path = output/PREFIX/member/name
    path.parent.mkdir(parents=True, exist_ok=True)
    if name.endswith('.json'):
        write_json(path, public(json.loads(raw)))
    else:
        path.write_bytes(raw)
    return {'source':source, 'source_sha256':sha256(raw).hexdigest(),
            'file':path.relative_to(output).as_posix(), 'file_sha256':sha256(path.read_bytes()).hexdigest()}


def import_members(output, verify_statistics=False):
    """Snapshot only explicitly selected saved reports, never branches or models."""
    output=Path(output)
    files={}; members={}
    for member, sources in SOURCES.items():
        records=[]
        for name, source in sources.items():
            record=import_source(output,member,COMMITS[member],name,source)
            files[record['file']]=record['file_sha256']
            records.append(record)
        members[member]={'branch':BRANCHES[member],'commit':COMMITS[member],
                         'github_ref':'Colossus-MKII/CS550_Project/tree/'+COMMITS[member],
                         'sources':records}
    tables=Tables((output/PREFIX/'jingdi/report.en.html.txt').read_text(encoding='utf-8')).tables
    if not tables or tables[0][0] != ['Split','Pipeline','HOTA','DetA','AssA','IDF1','FP','FN','IDSW']:
        raise ValueError('Unexpected Jingdi report structure')
    parsed=output/PREFIX/'jingdi/tables.json'; write_json(parsed,{'tables':tables})
    files[parsed.relative_to(output).as_posix()]=sha256(parsed.read_bytes()).hexdigest()
    m=read(output/MARKER)
    members['yupu']={'branch':'main','run':m['run'],'additional_run':m.get('replication',{}).get('run'),
                     'source_manifest':MARKER,'scientific_manifests_modified':False}
    proof={'status':'sources_imported','members':members,'files':files,
           'scope':'Existing saved results only; no model inference, training or new experimental condition.'}
    if verify_statistics:
        proof['statistics']=verify_christina(output)
        for name in ('bootstrap-recomputed.json','sign-test-recomputed.json'):
            path=output/PREFIX/'christina'/name
            files[path.relative_to(output).as_posix()]=sha256(path.read_bytes()).hexdigest()
        proof['status']='passed'
    write_json(output/INDEX,proof)
    return proof


def verify_christina(output):
    """Recompute the already-published statistical analysis on saved score arrays."""
    folder=Path(output)/PREFIX/'christina'
    before={name:sha256((folder/name).read_bytes()).hexdigest() for name in ('metrics.json','selection.json')}
    result={}
    with tempfile.TemporaryDirectory(prefix='cs550-member-statistics-') as tmp:
        temp=Path(tmp)
        for name in ('_common','bootstrap','sign_test'):
            (temp/(name+'.py')).write_bytes((folder/(name+'.py.txt')).read_bytes())
        env={**os.environ,'PYTHONPATH':str(ROOT/'experiments'),'PYTHONIOENCODING':'utf-8'}
        for script,destination in [('sign_test','sign-test-recomputed.json'),('bootstrap','bootstrap-recomputed.json')]:
            run=subprocess.run([sys.executable,str(temp/(script+'.py')),'--metrics',str((folder/'metrics.json').resolve()),'--selection',str((folder/'selection.json').resolve())],env=env,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',check=True)
            data=json.loads(run.stdout); write_json(folder/destination,data); result[script]=data
    if before != {name:sha256((folder/name).read_bytes()).hexdigest() for name in before}:
        raise ValueError('Statistics verification changed input bytes')
    sign=result['sign_test']; boot=result['bootstrap']
    if (sign['wins'],sign['losses'],sign['ties_excluded_from_test']) != (31,7,1):
        raise ValueError('Christina sign test does not match the latest documented reconstruction')
    if boot['resamples'] != 5000 or boot['seed'] != 550 or boot['video_count'] != 39:
        raise ValueError('Incorrect published bootstrap settings')
    expected={'HOTA':(.015181,-.084274,.091070),'DetA':(-.053552,-.147886,.036000),'AssA':(.122865,-.003464,.214475)}
    for metric, values in expected.items():
        actual=boot['results'][metric]
        if any(abs(a-b)>1e-6 for a,b in zip([actual['bootstrap_mean'],*actual['ci_95_percentile']],values)):
            raise ValueError('Bootstrap reconstruction differs: '+metric)
    return {'status':'passed','sign_test_wins_losses_ties':[31,7,1],
            'bootstrap_resamples':5000,'seed':550,'inputs_unchanged':True,
            'method':'Latest committed reconstruction, not a recovery of the unavailable original statistics scripts.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--verify-statistics',action='store_true')
    args=parser.parse_args()
    result=import_members(args.output,args.verify_statistics)
    print(json.dumps({'status':result['status'],'files':len(result['files']),'statistics':result.get('statistics')},ensure_ascii=False))


def html_table(headers, rows):
    return '<div class="table-wrap"><table><thead><tr>' + ''.join('<th scope="col">'+escape(str(h))+'</th>' for h in headers) + '</tr></thead><tbody>' + ''.join('<tr>'+''.join('<td>'+str(v)+'</td>' for v in row)+'</tr>' for row in rows) + '</tbody></table></div>'


def summary_metrics(output, manifest):
    """Each owner keeps the evaluated cohort and its saved aggregation."""
    output=Path(output)
    yupu=next(b['metrics'] for b in manifest['batches'] if b['label']=='evaluation')
    christina=read(output/PREFIX/'christina/metrics.json')
    tables=read(output/PREFIX/'jingdi/tables.json')['tables']
    jingdi={}
    for row in tables[0][1:]:
        if row[0]=='Held-out evaluation':
            jingdi[row[1]]={k:float(v.rstrip('%'))/100 if k in ('HOTA','DetA','AssA','IDF1') else int(v) for k,v in zip(tables[0][0][2:],row[2:])}
    return [('Christina',39,{k:v['macro'] for k,v in christina.items()},2),
            ('Jingdi',40,jingdi,1),('Yupu',40,{k:v['macro'] for k,v in yupu.items()},2)]


def comparison_table(cohorts, language):
    from .current_site import tr
    t=tr(language); rows=[]
    for member,count,systems,precision in cohorts:
        for method in ('A0','B0'):
            score=systems[method]
            rows.append([member,str(count),method,*[f'{score[k]*100:.{precision}f}' for k in ('HOTA','DetA','AssA','IDF1')],*[str(score[k]) for k in ('FP','FN','IDSW')]])
    return html_table([t('成员','Member'),t('评估视频','Evaluation clips'),t('系统','System'),'HOTA','DetA','AssA','IDF1','FP','FN','IDSW'],rows)


def source_links(team, member, language):
    from .current_site import tr
    from .study import link
    t=tr(language); m=team['members'][member]
    primary = (link(PREFIX+f'jingdi/report.{language}.pdf', t('阅读 Jingdi 的原始报告','Read Jingdi’s original report'))
               if member == 'jingdi' else link(PREFIX+'christina/metrics.json', t('查看 Christina 的原始评分','Inspect Christina’s original scores')))
    return ('<p>'+primary+' · '+link('https://github.com/'+m['github_ref'],t('查看固定提交','Open pinned commit'))+' · <code>'+m['commit'][:7]+'</code></p>'
            +'<details><summary>'+t('展开源文件与核验清单','Inspect source files and verification records')+'</summary><ul>'
            +''.join('<li>'+link(r['file'],r['source'])+'</li>' for r in m['sources'])+'</ul>'
            +link(INDEX,t('来源版本、SHA-256 与复算记录','Source versions, SHA-256 and recomputation records'))+'</details>')


def next_study(page, language):
    from .current_site import href, tr
    t = tr(language)
    turns = {
        'christina': ('从 Christina 的评估开始', 'Start with Christina’s evaluation',
                      '从 39 段视频的配对评分开始。把跟踪器用在同一段视频上，漏检、误报和换号分别怎样变化？',
                      'Start with 39 paired clips. How do misses, false positives and ID switches change when both trackers see the same video?'),
        'jingdi': ('接着读 Jingdi 的实验', 'Continue to Jingdi’s study',
                   '看过整段跟踪的误差后，再看一次纠正。给同一个目标同一个框，保留还是重置历史更容易跟住它？',
                   'After comparing errors across full clips, zoom in on one correction. Given the same target and box, does keeping or resetting history help the tracker stay on target?'),
        'yupu': ('接着读 Yupu 的实验', 'Continue to Yupu’s study',
                 '在 Jingdi 的 M4 实验里，重置让 SAM 多跟对这只狗 5 步。Yupu 在视频 2909 的同一帧纠正同一目标，结果怎样？',
                 'In Jingdi’s M4 run, resetting helped SAM track the dog for five more steps. What happened when Yupu corrected the same target at the same frame in clip 2909?'),
        'conclusions': ('合起来看三组证据', 'Read the cross-study conclusions',
                        '三组都观察到了哪些跟踪取舍？把两组纠正实验的目标、时刻和框对齐后，哪些结论仍然成立？',
                        'Which tracking trade-offs did all three studies observe? Which correction findings held when the target, frame and box were matched?'),
    }
    route = ('index', *SLUGS)
    destination = route[route.index(page) + 1]
    zh, en, question_zh, question_en = turns[destination]
    return (f'<nav class="study-next" aria-label="{t("继续阅读", "Continue reading")}">'
            + f'<p>{t(question_zh, question_en)}</p><a rel="next" href="{href(destination, language)}">'
            + t(zh, en) + ' →</a></nav>')


def development_dog(manifest):
    return next(e for e in manifest['events'] if e['stage'] == 'development' and
                (e['event']['video_id'], e['event']['gt_id'], e['event']['frame']) == (2909, 1, 20))


def yupu_example(manifest, language):
    from .current_site import href, tr
    from .study import link
    t = tr(language)
    event = development_dog(manifest)
    checkpoints = event['conditions']['yolo']['checkpoints']
    a, b = [[checkpoints[f'{model}-{g}']['30']['correct_visible_steps'] for g in 'NHR'] for model in 'AB']
    anchor = f'?video=2909&frame=20&hrEvent={event["job"]}&hrBox=yolo&hrWindow=30#events'
    return ('<article class="reading-example"><h3>' + t('跟一只狗看懂三条分支', 'Follow one dog through three branches') + '</h3>'
            + '<p>' + t('开发视频 2909 的第 20 个导出步（从 0 计），人工标注的狗是 GT1。ByteTrack 的原 ID 此时已持续跟错，SAM 的原 ID 仍跟对。分别在每个模型里比较后续 30 个可见步。',
                        'At exported step 20 (zero-based) of development clip 2909, the annotated dog is GT1. ByteTrack’s original ID is in persistent failure while SAM’s original ID is still tracking the dog. Compare the next 30 visible steps within each model.') + '</p>'
            + '<p>' + t(f'ByteTrack 不纠正跟对 {a[0]} 步，同一 YOLO 框纠正并保留历史跟对 {a[1]} 步，改为重置跟对 {a[2]} 步。加一次纠正带来 {a[1]-a[0]} 步，进一步重置只多 {a[2]-a[1]} 步。SAM 三种条件都跟对 {b[0]} 步，原轨迹已达到这个读数的上限。',
                        f'ByteTrack tracks correctly for {a[0]} steps without correction, {a[1]} after correction with history retained, and {a[2]} with the same YOLO box and a reset. Adding the correction gains {a[1]-a[0]} steps. Resetting adds only {a[2]-a[1]} more. SAM tracks correctly for all {b[0]} steps in each branch, reaching the ceiling even without correction.') + '</p>'
            + link(href('development', language, anchor), t('查看 2909 的视频、曲线和逐步评分', 'Inspect clip 2909, its curves and step scores')) + '</article>')


def synthesis(language, sign, bootstrap):
    from .current_site import tr
    t=tr(language)
    return [
        (t('共同观察：身份稳定性与误报需要一起衡量','Shared observation: identity continuity and false positives belong together'),
         t('在三人的评估批次中，SAM 都减少了漏检和身份切换，提高了关联准确性，同时产生更多误报。评估视频和协议有差异，HOTA 的领先方向没有在三组中保持一致。完整系统应同时报告定位、关联、漏检、误报和速度。', 'Across the three evaluation cohorts, SAM reduces misses and identity switches and improves association accuracy, while producing more false positives. Cohorts and protocols differ, and HOTA does not favor the same system in all three. Evaluate localization, association, misses, false positives and speed together.')),
        (t('逐段胜率与总体差值回答不同问题','Per-clip wins and the aggregate difference answer different questions'),
         paired_finding(language, sign, bootstrap)),
        (t('纠正收益和重置收益分别判断','Assess correction benefit and reset benefit separately'),
         t('Yupu 和 Jingdi 在各自实验内，把同一模型、同一目标、同一时刻的历史复制给两个分支。H−N 衡量加入一次纠正后的变化，R−H 衡量用同一框纠正时重置历史的额外变化。匹配时固定视频、目标、纠正步与框来源。先在每个事件数后续可见步中跟对的比例，同视频内取平均，再给视频等权。纠正后各分支继续自主跟踪，30 步差值包含后续关联和刷新带来的影响。',
           'Within each study, Yupu and Jingdi copied the history of the same model and target at the same step into two branches. H−N measures the change after adding one correction. R−H measures the extra change from resetting history with the same corrective box. Match the clip, target, correction step and box source. Compute the fraction of correct visible steps per event, average within video, then weight videos equally. Each branch resumes autonomous tracking, so the 30-step difference includes subsequent association and refresh.')),
        (t('先诊断观测、身份和状态，再解释历史作用','Diagnose observations, identity and state before interpreting history'),
         t('准确框、像素 mask、外部 ID 和内部历史是不同对象。缺少检测、分配竞争、状态超时和错误传播需要分别检查。Jingdi 的重接只改变输出编号，输出门控只暂时隐藏 mask，均不能等同于清空 SAM 历史；简单门控降低误报时也增加了漏检。', 'A box, pixel mask, external ID and internal history are distinct. Inspect missing detections, assignment competition, state expiry and propagation separately. Jingdi’s relinking changes only output IDs, while output gating temporarily hides masks; neither is equivalent to clearing SAM history. Simple gating reduces false positives while increasing misses.')),
        (t('综合结论','Synthesis'),
         t('用 YOLO 框纠正时，保留历史是两套跟踪器的默认选择。共同开发事件中，保留的平均正确率更高。换成人工参考框，新增事件 2717 上 ByteTrack 重置多跟对 28 步；扩大事件范围会改变参考框的平均效果。', 'Retain history by default after a YOLO correction. Both trackers have higher average accuracy with retention on the matched development events. With a GT reference box, ByteTrack reset gains 28 correct steps on additional event 2717. Expanding the cohort changes the average reference-box effect.')),
    ]


def paired_finding(language, sign, bootstrap):
    from .current_site import tr
    t = tr(language)
    scores = bootstrap['results']['HOTA']
    difference = f'{100*scores["full_sample_difference"]:+.2f}'
    lower, upper = [f'{100*x:+.2f}' for x in scores['ci_95_percentile']]
    wins, losses, ties = (sign[k] for k in ('wins','losses','ties_excluded_from_test'))
    return t(f'Christina 在相同的 39 段视频内逐段配对，SAM 的 HOTA 有 {wins} 胜、{losses} 负、{ties} 平。按类别等权汇总，SAM 比 ByteTrack 高 {difference} 个百分点。成对重抽视频得到的 95% 区间为 {lower} 到 {upper} 个百分点，包含零。多数视频上胜出，与总体平均优势仍有不确定性，可以同时成立。这一区间只适用于 Christina 的这批视频与协议。',
             f'Christina compared the two systems on each of the same 39 clips. SAM had {wins} HOTA wins, {losses} losses and {ties} tie. The full-sample, equal-class difference was {difference} percentage points in SAM’s favor. Paired resampling of videos gave a 95% interval from {lower} to {upper} points, spanning zero. SAM can win on most clips while its average advantage remains uncertain. This interval applies to Christina’s cohort and protocol.')


def render_members(output, manifest):
    from .current_site import block, href, render, tr
    from .member_code import member_catalogs, member_code_map
    from .study import link
    output=Path(output); team=read(output/INDEX)
    if team['status']!='passed': raise ValueError('Member evidence must pass statistics verification')
    # Older website imports saved the policy drivers but omitted the modules they call.
    added = False
    for member, sources in SOURCES.items():
        info = team['members'][member]
        saved = {r['source'] for r in info['sources']}
        for name, source in sources.items():
            if source.endswith('.py') and source not in saved:
                record = import_source(output,member,info['commit'],name,source)
                info['sources'].append(record)
                team['files'][record['file']] = record['file_sha256']
                added = True
    if added:
        write_json(output/INDEX,team)
    code = member_catalogs(output, team)
    tables=read(output/PREFIX/'jingdi/tables.json')['tables']
    cohorts = summary_metrics(output, manifest)
    cm=read(output/PREFIX/'christina/metrics.json')
    bootstrap=read(output/PREFIX/'christina/bootstrap-recomputed.json')
    sign=read(output/PREFIX/'christina/sign-test-recomputed.json')
    for language in ('zh','en'):
        t=tr(language)
        errors = {member: baseline_error_chart(scores, language, count, member=member, minimum_limit=2000)
                  for member, count, scores, _ in cohorts if member in ('Jingdi', 'Christina')}
        people=[('christina','Christina',t('最新分支 · 39 段评估与不确定性复核','Latest branch · 39-clip evaluation and uncertainty checks'),t('39 段成对评分，5,000 次视频 bootstrap；最新统计脚本已复算。','39 paired scores and 5,000 video bootstrap replicates; latest analysis scripts recomputed.')),
                ('jingdi','Jingdi',t('Apple M4 · 全量系统、纠正与三项策略诊断','Apple M4 · full study, corrections and three policy diagnostics'),t('200 段自动基线，56 个纠正事件；SAM 失联时钟为 15 步。','200 automatic baseline clips and 56 events; SAM retention is 15 steps.')),
                ('yupu','Yupu',t('RTX 3080 · 完整系统、纠正机制与成本','RTX 3080 · full systems, correction mechanisms and costs'),t('143 段完整基线、53 个纠正事件。开发63段、41个事件；验证与保留各40段、各6个事件。','143 completed clips and 53 events: 63 development clips/41 events; 40 validation and 40 evaluation clips, each with six events.'))]
        evidence_links = {
            'yupu': [('results', '#viewer', t('六格视频、曲线与结论', 'Six-panel video and findings')),
                     ('program', '#calls', t('程序调用关系', 'Program call map')),
                     ('program', '#parameters', t('实验参数', 'Experiment parameters'))],
            'jingdi': [('jingdi', '#figure', t('纠正曲线', 'Correction curves')),
                      ('jingdi', '#code', t('跟踪与策略源码', 'Tracking and policy code')),
                      ('jingdi', '#strategies', t('策略诊断', 'Policy diagnostics')),
                      ('jingdi', '#sources', t('原始报告', 'Original reports'))],
            'christina': [('christina', '#baseline', t('39 段评分', '39-clip scores')),
                         ('christina', '#code', t('配对统计源码', 'Paired statistics code')),
                         ('christina', '#statistics', t('配对统计', 'Paired statistics')),
                         ('christina', '#sources', t('复算来源', 'Analysis sources'))],
        }
        cards = '<div class="study-cards">'
        for slug, name, role, description in people:
            refs = ' · '.join(link(href(page, language, anchor), label) for page, anchor, label in evidence_links[slug])
            cards += (f'<article data-study="{slug}"><h3>' + link(href(slug,language), name)
                      + f'</h3><p>{role}</p><p>{description}</p><div>{refs}</div></article>')
        cards += '</div>'
        protocol_rows=[['Christina','30 / 15',t('39 段评估；2981 资源退出','39 evaluation clips; 2981 resource exclusion'),t('最新提交提供自动基线与统计，未附独立 H/R 原始结果','Latest commit supplies baselines/statistics, without independent raw H/R results'),t('32 槽上限；对两模型共同排除 2981','32-slot limit; 2981 excluded from both systems')],
                       ['Jingdi','30 / 15',t('开发 120、验证 40、留出 40','Development 120, validation 40, held-out 40'),t('56 个事件，每视频最多 1 个；场景与资格规则','56 events, at most one per video; scene and eligibility rules'),t('全量研究允许超过 32 槽，2975 峰值 34','Full study allows over 32 slots; peak 34 on 2975')],
                       ['Yupu','30 / 30',t('开发 63、验证 40、保留 40','Development 63, validation 40, evaluation 40'),t('53 个事件；原坐标复核及新增视频首个合格事件','53 events; reviewed original locations plus first eligible additional-video events'),t('32 槽；2981、2782 单列 64 槽','32 slots; separately approved 64-slot exceptions for 2981 and 2782')]]
        scope='<p>'+t('先看失联时钟：它规定一个目标没有获配检测后，系统还能保留它多少步。纠正后的观察窗口是另一个量，Yupu 和 Jingdi 都在同一条后续轨迹上读取 8、20、30 步。','The retention clock specifies how many steps a target can stay in the system without an assigned detection. The follow-up window after correction is a separate quantity. Yupu and Jingdi read steps 8, 20 and 30 from the same follow-up trajectory.')+'</p>'+html_table([t('成员','Member'),t('A/B 失联步数','A/B retention steps'),t('数据范围','Data coverage'),t('纠正事件','Correction events'),t('资源处理','Resource policy')],protocol_rows)
        scope+='<p>'+t('三人来自同一套视频库，视频和部分事件重叠，人数与运行批次不会增加独立样本数。Yupu 的 143 段均在 Jingdi 的 200 段划分内，Christina 的 39 段是该保留集去掉 2981。硬件、数值路径、生命周期和容量共同变化，跨人差异不能单独归因于设备或时钟。','The studies share a video pool and overlapping events; people and runs do not add independent samples. Yupu’s 143 clips are within Jingdi’s 200-clip split; Christina’s 39 are the evaluation split minus 2981. Hardware, numerical paths, lifecycle and capacity vary together, so cross-member differences do not isolate a device or retention effect.')+'</p>'
        review = ('<p>'+t('第一次看这个项目，从 Christina 的 39 段视频开始。每页末尾都可以接着读下一项实验，最后把三组结果放在一起比较。',
                           'Start with Christina’s 39 clips. Follow the link at the end of each study to the next one, then compare the findings across all three.')+'</p>'
                  + '<ol class="study-route">' + ''.join('<li>'+link(href(slug, language), label)+'</li>' for slug, label in [
                      ('christina', t('Christina · 比较 39 段视频的自动跟踪结果', 'Christina · Compare automatic tracking on 39 paired clips')),
                      ('jingdi', t('Jingdi · 在 M4 上比较一次纠正后保留或重置历史的效果', 'Jingdi · Compare keeping and resetting history after a correction on M4')),
                      ('yupu', t('Yupu · 对齐纠正事件，再看两种框下的完整结果', 'Yupu · Match correction events and compare the two box sources')),
                      ('conclusions', t('综合结论 · 哪些结果在不同实验中都成立？', 'Synthesis · Which findings hold across studies?')),
                  ]) + '</ol><p>' + link(href('program',language,'#calls'), t('代码入口 · 调用图与源码', 'Code · Call map and source'))
                  + ' · ' + link(href('program',language,'#parameters'), t('实验参数设置','Experiment parameters')) + '</p>')
        common = '<h3>'+t('整段视频里，谁更容易漏掉目标或认错身份？', 'Over a whole clip, which system misses objects or loses their identity?')+'</h3><p>'+t(
            '三人都比较了两套自动系统。A0 用 YOLO 找出属于每个目标的像素（mask），用 ByteTrack 给连续帧里的同一目标关联编号（ID）。B0 用 YOLO 的矩形框提示 SAM，由 SAM 画出目标并向后跟踪。两套系统先自动运行，再用人工标注（GT）评分。HOTA 综合检测与身份关联表现，读它时也要看误报、漏检和换号分别怎样变化。',
            'All three studies compare two automatic systems. A0 uses YOLO to mark each object’s pixels (a mask) and ByteTrack to associate its identity (ID) across frames. B0 gives YOLO boxes to SAM, which produces and tracks the masks. Both run autonomously before scoring against human annotations (ground truth, or GT). HOTA summarizes detection and association accuracy. Read it alongside false positives, misses and identity switches.')+'</p><h3>'+t(
            '同一个目标收到一次纠正后，历史有帮助吗？', 'After one correction to the same target, does history help?')+'</h3><p>'+t(
            'Yupu 和 Jingdi 才做了这一步。先用标注离线确定视频、目标和纠正时刻，再重放到纠正前。每个模型复制自己的前史，比较不纠正（N）、给框并保留历史（H）、给同一框并重置目标历史（R）。纠正当步不计。从下一步起，只有原编号输出的 mask 与人工标注重叠达标（交并比 IoU ≥ 0.5），才记一个正确可见步。H−N 看一次纠正的收益，R−H 看重置的额外收益。有些目标纠正前仍然跟对，这些事件检验能否维持跟踪。',
            'Yupu and Jingdi also studied individual interventions. They used annotations offline to identify a clip, target and correction time, then replayed up to the intervention. Each model supplied its own history. N continues without correction, H receives one box and keeps history, and R receives the same box and resets the target’s history. Exclude the correction step. A later visible step counts as correct when the original ID’s mask overlaps the annotated target with intersection over union (IoU) of at least 0.5. H−N measures the gain from a correction. R−H measures the extra gain from resetting. Intervening on an already correct target tests continued tracking.')+'</p>'
        points=synthesis(language, sign, bootstrap)
        baseline_point, uncertainty_point, history_point, diagnosis_point, conclusion_point = points
        render(output,language,'index',t('视频跟踪出错后，该保留还是重置历史？','After a tracking error, should the tracker retain or reset its history?'),'<p class="lead">'+t('先比较 ByteTrack 和 SAM 在整段视频里如何跟踪同一目标，再看一次外部纠正后，两种历史处理方式如何影响后续帧。三组实验提供了不同范围的证据。','First compare how ByteTrack and SAM track an object across a clip. Then examine how keeping or resetting its history after one external correction affects subsequent frames. The three studies cover different parts of these questions.')+'</p>',[
            block('review',t('阅读顺序','Reading order'),review),
            block('method',t('共同问题与比较单位','Shared question and comparison units'),common),
            block('scope',t('三套协议与样本范围','Protocols and sample coverage'),scope),
            block('experiment-route',t('三组实验记录','Member studies'),cards),
            block('findings',t('三组结果能支持哪些判断？','What do the three studies establish?'),'<p>'+baseline_point[1]+'</p><p>'+conclusion_point[1]+'</p><p>'+link(href('conclusions',language,'#evidence'),t('对照三组自动跟踪结果','Compare the three baseline evaluations'))+' · '+link(href('conclusions',language,'#history'),t('对照纠正与重置的效果','Compare correction and reset effects'))+' · '+link(href('conclusions',language,'#limits'),t('查看适用范围','Review the limits'))+'</p>'),
            block('sources',t('来源与核验','Sources and verification'),'<p>'+link(INDEX,t('三人来源与复算清单','Member provenance and recomputation manifest'))+' · '+link('current-results/site-audit.json',t('全站核对报告','Site audit report'))+'</p>')],owner='team')

        split_labels={'Development':t('开发集','Development'),'Validation':t('验证集','Validation'),'Held-out evaluation':t('留出评估集','Held-out evaluation')}
        m4_baseline=html_table([t('集合','Split'),t('系统','System'),*tables[0][0][2:]],[[split_labels[row[0]],*row[1:]] for row in tables[0][1:]])
        hr_rows=[]
        for stage,index in [('development',7),('validation',14),('evaluation',21)]:
            stage_name={'development':t('开发集','Development'),'validation':t('验证集','Validation'),'evaluation':t('留出评估集','Held-out evaluation')}[stage]
            for row in tables[index][1:]:
                cohort=t('按预先规则选样','Prospective operational selection') if row[0]=='prospective operational selection' else t('已审阅开发事件','Reviewed development anchors')
                box='YOLO' if row[2]=='yolo' else t('GT参考框','GT reference')
                hr_rows.append([stage_name,cohort,box,row[3],row[4],row[5],row[6],row[7],row[8]])
        m4_hr=html_table([t('集合','Split'),t('选样来源','Selection cohort'),t('框','Box'),t('模型','Model'),t('事件','Events'),'N','H','R',t('R−H（百分点）','R−H (pp)')],hr_rows)
        system_definition='<p>'+t('A0=YOLO+ByteTrack：像素mask来自YOLO，ByteTrack关联身份。B0=YOLO框辅助SAM：SAM生成最终mask并维护视觉历史；首帧与刷新帧也由SAM输出。','A0=YOLO+ByteTrack: pixel masks come from YOLO and ByteTrack associates identities. B0=YOLO-box-assisted SAM: SAM produces final masks and maintains visual history, including initial and refresh frames.')+'</p>'
        process=system_definition+'<ol class="release-steps">'+''.join('<li>'+p+'</li>' for p in [
            t('按冻结的 120／40／40 视频划分运行 A0/B0，检查 7,238 个 RGB 步和源标注。','Run A0/B0 on the frozen 120/40/40 split and check 7,238 RGB steps and source annotations.'),
            t('固定 YOLO11s-seg 和 SAM 2.1 Hiera Tiny 权重，首帧及每五步用 YOLO 刷新 SAM；SAM 失联超过 15 步退场。','Fix YOLO11s-seg and SAM 2.1 Hiera Tiny weights. Refresh SAM with YOLO initially and every five steps; SAM expires after more than 15 unassigned steps.'),
            t('按预先声明的场景和资格规则，每视频至多选一个纠正事件；开发 35、验证 9、留出 12。验证中 2 个事件仅参考框合格。','Use declared scene and eligibility rules, with at most one event per video: 35 development, nine validation, 12 held-out. Two validation events are reference-only.'),
            t('各模型在同一时刻复制自己的状态，运行 N、H、R；H/R 接收同框一次纠正，后续按原生规则继续。','Fork each model’s own state at the correction time into N/H/R. H/R receive one same-box correction, then resume native rules.'),
            t('按原 ID 和 mask IoU≥0.5 读 8／20／30 步；再测独立 AP、三次预热同步系统速度及局部纠正成本。','Score the original ID at mask IoU≥0.5 over 8/20/30 steps; measure independent AP, three warmed/synchronized system passes and local correction cost.')])+'</ol>'
        strategies=html_table([t('已完成诊断','Completed diagnostic'),t('方法与结果','Method and result'),t('支持范围','Scope')],[
            [t('旧 ID 重接','ID relinking'),t('15 步内，同类、框 IoU≥0.5、双向唯一且编号空闲时复用旧编号；2689 猫 IDF1 从72.73到90.91，2972另修复一次换号。','Within 15 steps, reuse an unoccupied old ID for a same-class, mutually unique box match at IoU≥0.5. Cat 2689 IDF1 rises 72.73 to 90.91; one switch is also fixed on 2972.'),t('只修复输出编号；消失期间不补 mask，验证集整体未见增益。','Changes output IDs only; no masks are filled during absence and no overall validation gain is shown.')],
            [t('漏两次刷新后隐藏输出','Hide output after two missed refreshes'),t('验证 FP 2368→2065，FN 541→591，IDSW 10→13，HOTA 51.30→49.53。','Validation FP 2368→2065, FN 541→591, IDSW 10→13, HOTA 51.30→49.53.'),t('降低误报伴随漏检增加；该规则未采纳。','Fewer false positives accompany more misses; the rule was not adopted.')],
            [t('按获配间隔选择 H/R','Choose H/R by assignment gap'),t('已提供目标和时刻，间隔≥10步选 R。开发35个YOLO事件触发1次，975/1020正确步增至980/1020；验证7事件触发0次。','Given target/time, choose R after an assignment gap≥10. One trigger in 35 development YOLO events raises 975/1020 correct steps to 980/1020; zero triggers in seven validation events.'),t('验证中无重置触发，不能据此确认自动纠正策略；可见步池化分母与按视频等权均值不同。','No validation reset trigger establishes a correction policy. Pooled visible-step totals differ from video-weighted averages.')]])
        m4_findings='<p>'+t('SAM 在40段留出集的 HOTA 为65.3、ByteTrack为63.2；SAM漏检和换号更少，误报更多。12个留出SAM目标在纠正时均属维持。YOLO框下 H/R=98.9%/84.4%，参考框下为98.9%/99.2%；两个干扰事件解释了YOLO框下的大部分重置损失。','On 40 held-out clips, SAM HOTA is 65.3 versus ByteTrack 63.2, with fewer misses/switches and more false positives. All 12 held-out SAM targets are maintenance cases. H/R is 98.9%/84.4% with YOLO and 98.9%/99.2% with reference boxes; two distractor events explain most YOLO reset losses.')+'</p><p>'+t('M4 留出集正式中位速度 A0/B0 为22.38/0.42导出步/秒；每遍检测调用1425/296。Metal资源分配峰值为1.20/29.60 GiB，包含驱动缓存，不能当作物理内存占用或与CUDA allocated直接相比。','Formal held-out median A0/B0 throughput is 22.38/0.42 exported steps/s, with 1425/296 detector calls per pass. Sampled Metal allocation peaks are 1.20/29.60 GiB and include driver caches; they are not physical-memory usage or directly comparable to CUDA allocated memory.')+'</p>'
        m4_baseline = '<p>'+t('Christina 对 39 段留出视频做了配对评估，Jingdi 的 M4 评估覆盖完整的 40 段。两个批次都观察到 SAM 漏检和换号更少、误报更多。下面的图表只展示 M4 这 40 段的结果。',
                              'Christina paired 39 held-out clips. Jingdi evaluated the full set of 40 on M4. Both studies found that SAM missed fewer targets and switched IDs less often, while producing more false positives. The chart and table below cover Jingdi’s 40 clips.')+'</p>'+errors['Jingdi']+m4_baseline
        strategies += '<p>'+link(PREFIX+'jingdi/cat-2689.png',t('查看 M4 原始案例图：猫 2689 的第 35、40、45 步',
                                                                 'View the original M4 figure for cat 2689 at steps 35, 40 and 45'))+'</p>'
        m4_case = ('<article class="reading-example"><h3>'+t('开发视频 2909 中的狗', 'The dog in development clip 2909')+'</h3><p>'+t(
            '第 20 步，Jingdi 给 SAM 跟踪的狗一个 YOLO 纠正框。随后 30 步中，保留历史跟对 25 步，重置跟对 30 步。Jingdi 据此尝试了一条规则：若连续 10 步未获配检测，给框时就重置。7 个合格的验证事件都没有触发重置。',
            'At step 20, Jingdi gave SAM a YOLO correction box for the dog. Over the next 30 steps, keeping history tracked it correctly for 25 steps and resetting did so for all 30. Jingdi tried resetting at correction time after a gap of ten steps without an assigned detection. The rule triggered no resets in the seven eligible validation events.')+'</p>'
            +link(href('yupu',language,'#recovery-results'),t('对照 Yupu 在同一帧的结果','Compare Yupu’s results at the same frame'))+' · '
            +link(PREFIX+'jingdi/strategies.zh.txt',t('核对 Jingdi 的策略记录','Check Jingdi’s original strategy record (Chinese)'))+'</article>')
        render(output,language,'jingdi',t('Jingdi 的实验过程与结果','Jingdi’s methods and results'),'<p class="lead">'+t(
            'Christina 的评估告诉我们两套系统在整段视频里各会犯哪些错。Jingdi 进一步问：给目标一次纠正后，保留还是重置历史更好？他在 Apple M4 上运行了 200 段自动基线，并在 56 个选定事件上比较两种处理方式。',
            'Christina’s evaluation showed which errors each system makes over a full clip. Jingdi then asked what happens after one target receives a correction. He ran both trackers on 200 clips on Apple M4 and compared keeping and resetting history on 56 selected events.')+'</p>',[
            block('process',t('实验如何完成','Experimental process'),process),block('baseline',t('完整系统结果','Full-system results'),m4_baseline),
            block('recovery',t('N/H/R 与框来源','N/H/R and box sources'),m4_case+'<p>'+t('表中每行固定数据集、框来源和模型，N/H/R 是按视频等权的后续可见步正确率。先横向读同一行，再看换用 GT 外接参考框后方向是否改变。','Each row fixes the split, box source and model. N/H/R are percentages of subsequent visible steps tracked correctly, weighted equally by video. Read across a row first, then check whether the direction changes with a reference box drawn from GT.')+'</p>'+m4_hr+'<p class="small">'+t('R−H沿用原报告未取整配对差值；显示的四舍五入百分数相减可能相差0.1个百分点。维持事件不等于失败恢复。','R−H retains the report’s unrounded paired difference; subtracting displayed percentages may differ by 0.1 pp. Maintenance events are not failure recovery.')+'</p>'),
            block('findings',t('结果说明了什么','Interpretation'),m4_findings),block('strategies',t('三项策略诊断','Three policy diagnostics'),strategies),
            block('figure',t('原报告的纠正曲线','Correction curves from the report'),'<figure><img src="'+PREFIX+'jingdi/heldout.'+('en' if language=='en' else 'zh')+'.png" style="width:100%;height:auto" alt="'+t('Jingdi 留出集 YOLO 纠正结果曲线','Jingdi held-out YOLO correction curves')+'"><figcaption>'+t('保留Jingdi原始图例和坐标。提交包含报告曲线，未附M4逐帧预测与视频，网站不重建缺失媒体。','Retains Jingdi’s original legend/axes. The commit includes report figures but not raw M4 predictions/videos; missing media are not reconstructed.')+'</figcaption></figure>'),
            block('code',t('Jingdi 的代码 · 跟踪、纠正与三项策略','Jingdi’s code · tracking, correction and three policy checks'),member_code_map('jingdi',code['jingdi'],language)),
            block('sources',t('提交与原始报告','Commit and original reports'),source_links(team,'jingdi',language))],owner='Jingdi')

        christina_baseline=[]
        for method in ('A0','B0'):
            score=cm[method]['macro']
            christina_baseline.append([method,*[f'{score[k]*100:.2f}' for k in ('HOTA','DetA','AssA','IDF1')],*[str(score[k]) for k in ('TP','FP','FN','IDSW')]])
        statistics=[]
        for metric, values in bootstrap['results'].items():
            lo,hi=values['ci_95_percentile']
            statistics.append([metric,f'{values["bootstrap_mean"]*100:+.4f}',f'[{lo*100:+.4f}, {hi*100:+.4f}]'])
        c_process=system_definition+'<ol class="release-steps">'+''.join('<li>'+p+'</li>' for p in [
            t('从冻结保留集40段中，按既有32预测槽上限排除资源失败的2981；两模型使用相同39段、1389个导出步。','From the frozen 40-clip evaluation split, exclude resource-failed 2981 under the existing 32-prediction-slot limit. Both systems use the same 39 clips and 1389 exported steps.'),
            t('使用固定模型、SAM15步失联时钟与五步刷新；保存逐视频、逐类别、逐IoU门限的TrackEval原始统计。','Use fixed models, 15-step SAM retention and five-step refresh, saving raw per-video/class/IoU-threshold TrackEval statistics.'),
            t('先按类别合并视频，再等权平均类别；验收记录注明ByteTrack精确回放，逐视频／类别／门限评分匹配。','Combine videos within each class, then weight classes equally. Verification records exact ByteTrack replay and matching per-video/class/threshold scores.'),
            t('最新提交重建统计脚本：用种子550做5000次成对视频bootstrap，并用共同类别集合、未取整HOTA做精确双侧符号检验。','The latest commit reconstructs the analysis scripts: 5000 paired video bootstrap replicates with seed 550, plus an exact two-sided sign test using shared class sets and unrounded HOTA.'),
            t('网站仅复算已保存评分数组，不运行模型；六个全样本HOTA／DetA／AssA值精确复现，bootstrap与最新README一致。','The website verification recomputes saved score arrays only, without model inference. All six full-sample HOTA/DetA/AssA values reproduce exactly, and bootstrap results match the latest README.')])+'</ol>'
        c_stats=html_table([t('指标','Metric'),t('B0−A0均值（百分点）','Mean B0−A0 (pp)'),t('95%百分位区间（百分点）','95% percentile interval (pp)')],statistics)
        c_stats+='<p>'+t(f'表中均值取自 5,000 次成对重抽样，整批观测差值则用原来的 39 段计算。逐段胜负另做精确双侧符号检验，排除平局后 p={sign["two_sided_exact_binomial_p_value"]:.10f}。统计脚本为最新提交中按已记录口径重建的版本。', f'The table reports means across 5,000 paired resamples. The observed full-cohort difference uses the original 39 clips. The separate exact two-sided sign test of clip wins excludes ties and gives p={sign["two_sided_exact_binomial_p_value"]:.10f}. The latest commit reconstructs the analysis scripts from the documented procedure.')+'</p>'
        c_limits='<p>'+t('Christina 为三组对照提供了 39 段自动基线和这批视频的不确定性估计。她的最新提交没有独立的 H/R 逐帧记录，因此综合页的纠正比较只引用 Yupu 和 Jingdi。','Christina contributes 39 paired automatic baselines and uncertainty estimates for this cohort. Her latest commit supplies no separate frame-level H/R record, so the synthesis draws its correction comparison from Yupu and Jingdi.')+'</p><p>'+t('2981实际是骑手／马视频；资源上限针对活跃预测轨迹，不表示有32个真实GT目标。最新提交给出排除记录，未附完整环境summary或原始mask；GPU环境说明不能替代正式在线FPS/AP测量。','Video 2981 depicts a rider/horse. The resource limit counts active predicted tracks, not 32 real GT objects. The latest commit includes the exclusion record, without the complete environment summary or raw masks; a GPU description is not a formal online FPS/AP measurement.')+'</p>'
        c_sources=source_links(team,'christina',language)+'<p>'+link(PREFIX+'christina/bootstrap-recomputed.json',t('网站复算的bootstrap结果','Recomputed bootstrap'))+' · '+link(PREFIX+'christina/sign-test-recomputed.json',t('网站复算的逐视频符号检验','Recomputed per-video sign test'))+'</p>'
        render(output,language,'christina',t('Christina 的最新评估与统计复核','Christina’s latest evaluation and statistical checks'),'<p class="lead">'+t(
            '先看两套系统在同一段视频上的表现。Christina 在 39 段留出视频上逐段配对比较 ByteTrack 和 SAM：哪套系统漏检更少、换号更少？SAM 的 HOTA 在多少段视频上更高？她再用这些配对分数估计整体差值的不确定性。',
            'Start with both systems tracking the same clips. Christina paired ByteTrack and SAM on 39 held-out videos. Which system missed fewer objects or switched IDs less often? On how many clips did SAM earn a higher HOTA score? She used the paired scores to estimate uncertainty in the overall difference.')+'</p>',[
            block('process',t('实验与复核过程','Experiment and verification process'),c_process),
            block('baseline',t('39段自动系统结果','39-clip full-system results'),errors['Christina']+html_table([t('系统','System'),'HOTA','DetA','AssA','IDF1','TP','FP','FN','IDSW'],christina_baseline)),
            block('statistics',t('赢了多少段？整体优势有多确定？','How often does SAM win, and how certain is its overall advantage?'),'<p>'+paired_finding(language, sign, bootstrap)+'</p>'+c_stats),
            block('findings',t('结论与证据范围','Findings and evidence scope'),'<p>'+t('SAM的关联、漏检与身份连续性更好，同时误报明显增多；整体HOTA提高是描述性观察。显著性和区间的结论分别按各自问题解释。','SAM improves association, misses and identity continuity while producing substantially more false positives. Its higher overall HOTA is descriptive; significance and intervals address their respective questions.')+'</p>'+c_limits),
            block('code',t('Christina 的代码 · 配对统计','Christina’s code · paired statistics'),member_code_map('christina',code['christina'],language)),
            block('sources',t('最新提交与可复算来源','Latest commit and reproducible sources'),c_sources)],owner='Christina')

        hr_comparison=[]
        for row in tables[21][1:]: hr_comparison.append(['Jingdi','12',row[3],row[2],row[5],row[6],row[7],row[8]])
        from .current_release import rows as csv_rows
        for row in csv_rows(output/manifest['prefix']/'records/hr-video-weighted.csv'):
            if row['stage']=='evaluation' and row['window']=='30' and row['stratum_by_new_native_label']=='all_eligible':
                n,h,r=[100*float(row[f'new_{g}_correct_visible_fraction']) for g in 'NHR']
                hr_comparison.append(['Yupu',row['event_count'],row['model']+'0',row['box'],f'{n:.2f}%',f'{h:.2f}%',f'{r:.2f}%',f'{r-h:+.2f} pp'])
        hr_table=html_table([t('成员','Member'),t('事件','Events'),t('模型','Model'),t('框','Box'),'N','H','R',t('R−H（百分点）','R−H (pp)')],hr_comparison)
        dog=development_dog(manifest)
        dog_values=[dog['conditions']['yolo']['checkpoints']['B-'+g]['30']['correct_visible_steps'] for g in 'NHR']
        counts = '/'.join(map(str, dog_values))
        example = t(f'回到开发视频 2909，用 YOLO 框纠正 SAM。Yupu 的狗 GT1 在第 20 步接受纠正，随后 N/H/R 正确步数为 {counts}。Jingdi 在该开发案例中保留历史跟对 25/30 步，重置跟对 30/30 步。同一案例在两个协议中给出的重置增量分别是 0 步和 5 步。',
                    f'Return to development clip 2909 and SAM with a YOLO correction. Yupu’s dog GT1 received the correction at step 20, with {counts} correct steps for N/H/R afterward. Jingdi recorded 25/30 correct steps with retention and 30/30 with reset on this development case. The reset increment was zero steps in one setup and five in the other.')
        heldout = t('留出集按各自协议另选事件。Yupu 有 6 个，Jingdi 有 12 个，两组没有完全相同的视频、目标和纠正时刻组合。表中每行固定成员、模型、框来源和 30 步窗口，N/H/R 是按视频等权的可见步正确率。只能在行内计算效应，再看各协议下方向是否一致。两组留出集都没有 SAM 持续失败后的恢复证据。Christina 的 39 段只进入上方的自动基线比较。',
                    'Held-out events were selected separately. Yupu has six and Jingdi has twelve, with no exact match of clip, target and correction step between them. Each row fixes the study, model, box source and 30-step window. N/H/R give the percentage of visible steps tracked correctly, weighted equally by video. Estimate effects within a row, then compare their direction across protocols. Neither held-out cohort establishes SAM recovery after persistent failure. Christina’s 39 clips contribute to the automatic baseline comparison above.')
        cohort_guide = t('先在每位成员的两行之间比较 A0 与 B0，再看变化方向是否一致。Yupu 和 Jingdi 评估同一批 40 段留出视频，Christina 从中为两个系统共同剔除资源超限的 2981，剩 39 段。视频重叠，三批不能相加。三者都看到 SAM 漏检更少、换号更少、误报更多，但 HOTA 在 Yupu 组略低，在另两组较高。',
                         'Compare A0 with B0 in each member’s two rows first, then compare the directions of change. Yupu and Jingdi evaluated the same 40 held-out clips. Christina excluded resource-limited clip 2981 from both systems, leaving 39 of those clips. The cohorts overlap and cannot be added. All three saw fewer misses and identity switches but more false positives with SAM. HOTA was slightly lower for SAM in Yupu’s study and higher in the other two.')
        cost_limit = t('速度和资源用量在各自设备与计时边界内解释。Yupu 的 CUDA allocated 与 Jingdi 的 Metal 分配量统计不同。Christina 的置信区间只描述 39 段评估，不能转用到另两组的 40 段上。',
                       'Interpret throughput and resource use within the device and timing boundary of each study. Yupu’s CUDA allocated memory and Jingdi’s Metal allocations count different resources. Christina’s uncertainty interval applies to the 39-clip evaluation only.')
        case_links = ' · '.join(link(href(slug, language, anchor), label) for slug, anchor, label in [
            ('yupu','#recovery-results',t('核对 Yupu 的 2909 逐步读数','Check Yupu’s clip 2909 readouts')),
            ('jingdi','#recovery',t('核对 Jingdi 的 2909 记录','Check Jingdi’s clip 2909 record'))])
        read_heldout = t('读 B0 的 YOLO 框行：Yupu 的六个事件里 N、H、R 均为 100%，原轨迹已经跟对全部可见步。Jingdi 的十二个事件里 H 为 98.9%、R 为 84.4%；换用 GT 参考框时，H 为 98.9%、R 为 99.2%。这说明解释重置效果时要同时说明纠正前的状态和给了什么框。',
                         'Read the B0 rows with YOLO boxes. On Yupu’s six events N, H and R all reach 100%: the uncorrected tracks already cover every visible step correctly. On Jingdi’s twelve events H reaches 98.9% and R 84.4%. With GT reference boxes, H reaches 98.9% and R 99.2%. Interpreting a reset therefore requires both the target’s pre-correction state and the source of the box.')
        from .matched_results import accuracy_lead, matched_table, reset_difference
        matched = manifest['matched_results']
        ref_delta = reset_difference(manifest['events'], 'A', 'reference')
        matched_text = t(
            f'在共同的 {matched[0]} 个开发事件上，ByteTrack 使用人工参考框时，保留历史在两组实验中都领先 4.4 个百分点。扩大到 Yupu 的全部 53 个参考框事件后，{accuracy_lead(language, ref_delta)}。其中，新增事件 2717 保留跟对 2/30 步，重置跟对 30/30 步。',
            f'On the {matched[0]} matched development events, ByteTrack retention led by 4.4 percentage points with a GT reference box in both studies. {accuracy_lead(language, ref_delta)} across all 53 Yupu reference-box events. On additional event 2717, retention tracked correctly for 2/30 steps and reset for 30/30.')
        narrative='\n\n'.join([t('三人实验综合结论与适用范围','Cross-member synthesis and scope'),cohort_guide,
                              *[title+'\n'+body for title,body in points],matched_text,example,heldout,read_heldout,cost_limit,
                              t('来源：Yupu合并后的已验收结果；Jingdi提交79727bf；Christina最新提交ee8393c及网站对其统计脚本的复算。三人的重叠样本不相加，所有结论保留协议与样本边界。','Sources: Yupu’s verified combined results; Jingdi commit 79727bf; Christina latest commit ee8393c and recomputation of its statistics. Overlapping samples are not added and protocol/sample boundaries remain explicit.')])+'\n'
        export=PREFIX+'conclusions.'+language+'.txt'; (output/export).write_text(narrative,encoding='utf-8'); team['files'][export]=sha256((output/export).read_bytes()).hexdigest()
        render(output,language,'conclusions',t('三人对照与综合结论','Cross-member comparison and synthesis'),'<p class="lead">'+t('三组都观察到，SAM 能少漏一些目标、更常保持身份，代价是更多误报。双方对齐的 16 个开发事件里，两种模型收到同框纠正后，保留历史的平均正确率都更高。','All three studies found that SAM misses fewer objects and switches identities less often, at the cost of more false positives. On the same 16 development events, both trackers followed the original ID more accurately on average with history retained after a same-box correction.')+'</p>',[
            block('evidence',t('三组都能比较的结果：自动跟踪', 'Across all three studies: automatic tracking'),'<p>'+cohort_guide+'</p>'+comparison_table(cohorts,language)+'<p class="small">'+t('HOTA 综合检测与关联，DetA 衡量检测，AssA 衡量关联，IDF1 衡量身份匹配。四项均以百分数显示。FP、FN、IDSW 分别是误报、漏检和换号次数。','HOTA combines detection and association, DetA measures detection, AssA measures association, and IDF1 measures identity matching. All four are percentages. FP, FN and IDSW count false positives, misses and identity switches.')+'</p><p>'+uncertainty_point[1]+'</p>'+link(href('christina',language,'#statistics'),t('查看 Christina 的逐视频检验与区间', 'Inspect Christina’s paired tests and intervals'))),
            block('history',t('两组能比较的结果：一次纠正后的历史处理','Across two studies: what history adds after a correction'),'<p>'+history_point[1]+'</p>'+matched_table(language,matched, show_bars=True)+'<p>'+matched_text+'</p><h3>'+t('先核对同一个开发案例','Compare the development case')+'</h3><p>'+example+'</p><p>'+case_links+'</p><h3>'+t('再看分别选取的留出事件','Read the separately selected held-out events')+'</h3><p>'+heldout+'</p>'+hr_table+'<p>'+read_heldout+'</p>'),
            block('principles',t('下次遇到跟踪错误，怎样用这些结果？','How should these results guide the next tracking error?'),'<p>'+diagnosis_point[1]+'</p><p>'+conclusion_point[1]+'</p>'),
            block('limits',t('适用范围与尚未回答的问题','Scope and unanswered questions'),scope+'<p>'+cost_limit+'</p><p>'+t('三组来自同一视频库和有限设备，不能作为三次独立外部验证。M4原始预测未随提交提供，跨设备逐像素一致性尚未核验；自动触发何时纠正、何时重置也未得到统一验证。','The three studies share a video pool and limited devices; they are not three independent external validations. Raw M4 predictions were not committed, so cross-device pixel identity is unverified. No unified automatic correction/reset trigger is validated.')+'</p>'),
            block('download',t('导出综合结论与查证来源','Export synthesis and inspect sources'),'<p>'+link(export,t('下载中文综合结论 TXT','Download English synthesis TXT'))+' · '+link(INDEX,t('三人来源和复算清单','Member provenance and recomputation manifest'))+'</p><p>'+' · '.join(link(href(slug,language),slug.title()) for slug in SLUGS[:-1])+'</p>')],owner='team')
    write_json(output/INDEX,team)


if __name__ == '__main__': main()
