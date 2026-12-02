"""Presentation-only acceptance of the saved aligned-release adapter."""
import csv
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

import pytest

from learning.current_release import RELEASE, public, current_csv


def test_public_metadata_removes_old_values_and_host_paths():
    assert public({'old_HOTA':12, 'new_HOTA':13, 'old_labels':{}, 'path':r'D:\repo\experiments\runs\x'}) == {'new_HOTA':13,'path':'experiments/runs/x'}


def test_downloads_keep_only_current_measurements(tmp_path):
    source=tmp_path/'source.csv'
    source.write_text('stage,new_HOTA,old_HOTA,delta_HOTA\nvalidation,55.5267998,51.32,4.2\n')
    dest=tmp_path/'current.csv'
    current_csv(source,dest)
    assert list(csv.DictReader(dest.open(encoding='utf-8-sig'))) == [{'stage':'validation','new_HOTA':'55.5267998'}]


def test_failed_release_cannot_create_current_site(tmp_path):
    from learning.current_release import import_release
    source=tmp_path/RELEASE
    (source/'comparison').mkdir(parents=True)
    (source/'comparison/final-verification.json').write_text('{"status":"failed"}')
    (source/'original-gt-verification.json').write_text('{"status":"passed"}')
    output=tmp_path/'output'
    with pytest.raises(ValueError,match='checks must pass'):
        import_release(source,output)
    assert not output.exists()


def test_mixed_legacy_configuration_cannot_be_published_as_current(tmp_path):
    from learning.current_release import import_release
    source=tmp_path/RELEASE;(source/'comparison').mkdir(parents=True)
    canonical=source/'baseline/dev5';canonical.mkdir(parents=True)
    base={'status':'completed','configuration':{'sam_retention_steps':30},'weights':{},'source_files':{}}
    (canonical/'summary.json').write_text(json.dumps(base))
    mixed=source/'baseline/mixed';mixed.mkdir()
    (mixed/'summary.json').write_text(json.dumps({**base,'configuration':{'sam_retention_steps':15}}))
    (mixed/'verification.json').write_text('{"status":"passed"}')
    (source/'baseline-plan.json').write_text(json.dumps([{'new':str(mixed),'label':'mixed'}]))
    (source/'comparison/final-verification.json').write_text('{"status":"passed"}')
    (source/'original-gt-verification.json').write_text('{"status":"passed"}')
    output=tmp_path/'output'
    with pytest.raises(ValueError,match='Mixed baseline configuration'):
        import_release(source,output)
    assert not (output/'current-results/manifest.json').exists()


def test_normal_refresh_uses_current_renderer_without_legacy_results(tmp_path,monkeypatch):
    from learning import report,current_site
    (tmp_path/'current-results').mkdir()
    (tmp_path/'current-results/manifest.json').write_text('{}')
    rendered=[]
    monkeypatch.setattr(current_site,'write_site',lambda path:rendered.append(path))
    monkeypatch.setattr(report,'prepare_proposals',lambda *_:pytest.fail('Legacy build must not run'))
    report.write_report(tmp_path,{})
    assert rendered==[tmp_path]


@pytest.fixture(scope='module')
def site():
    value=os.environ.get('CS550_SITE_OUTPUT')
    if not value or not (Path(value)/'current-results/manifest.json').is_file():
        pytest.skip('Saved aligned site not selected')
    return Path(value)


def test_overlap_highlights_follow_saved_ids_in_both_languages(site):
    from learning.site_audit import Page as EvidencePage
    # Two SAM dog predictions overlap at step 46. The saved match changes from
    # ID 2 to ID 3 while the annotation keeps ID 1, so geometry alone is ambiguous.
    for page in ('development.html', 'development.en.html'):
        parsed = EvidencePage((site / page).read_text(encoding='utf-8'))
        video = next(v for v in parsed.payloads['pilot-data']['videos'] if v['id'] == 2909)
        geometry = parsed.payloads['baseline-id-boxes']['2909']['frames']
        assert len(geometry) == video['frames']
        for f, expected in [(45, (None, 2)), (46, (22, 3))]:
            matches = tuple(next(t['matched_prediction_id'] for t in video[m][f]['targets'] if t['gt_id'] == 1) for m in ('A0','B0'))
            assert matches == expected
        assert geometry[46]['GT']['1'] == [233, 101, 294, 147]
        assert geometry[46]['A0']['22'] == [234, 109, 295, 147]
        assert geometry[46]['B0']['3'] == [234, 110, 294, 145]
        assert geometry[46]['B0']['2'] != geometry[46]['B0']['3']


def test_complete_current_coverage_and_requested_spot_checks(site):
    m=json.loads((site/'current-results/manifest.json').read_text(encoding='utf-8'))
    assert m['run']==RELEASE
    assert len(m['viewer']['videos'])==123
    assert sum(v['frames'] for v in m['viewer']['videos'])==4946
    assert len(m['events'])==37
    assert sum(len(e['conditions']) for e in m['events'])==73
    for stage,expected in [('validation',55.53),('evaluation',62.84)]:
        batch=next(b for b in m['batches'] if b['label']==stage)
        assert round(batch['metrics']['B0']['macro']['HOTA']*100,2)==expected
    cat=next(e for e in m['events'] if e['job']=='validation-01')
    for c in cat['conditions'].values():
        assert [c['checkpoints']['B-'+g]['30']['correct_visible_steps'] for g in 'NHR']==[30,30,30]
    assert not re.search(r'"old_|[A-Za-z]:\\\\',json.dumps(m))


def test_all_saved_hr_curves_and_checkpoint_windows_are_complete(site):
    m=json.loads((site/'current-results/manifest.json').read_text(encoding='utf-8'))
    for e in m['events']:
        for c in e['conditions'].values():
            for group in ('A-N','A-H','A-R','B-N','B-H','B-R'):
                assert [r['offset'] for r in c['curves'][group]]==list(range(1,31))
                for window in (8,20,30):
                    checkpoint=c['checkpoints'][group][str(window)]
                    curve=c['curves'][group][:window]
                    assert checkpoint['correct_visible_steps']==sum(r['correct'] and r['visible'] for r in curve)
                    assert checkpoint['visible_steps']==sum(r['visible'] for r in curve)


@pytest.mark.parametrize('language,suffix', [('zh',''), ('en','.en')])
def test_unified_results_include_every_saved_batch_with_correct_media_sources(site, language, suffix):
    from learning.site_audit import Page as EvidencePage
    m=json.loads((site/'current-results/manifest.json').read_text(encoding='utf-8'))
    if not m.get('replication'):
        pytest.skip('Additional saved development batch absent')
    extra=json.loads((site/m['replication']['index']).read_text(encoding='utf-8'))
    development=EvidencePage((site/('development'+suffix+'.html')).read_text(encoding='utf-8'))
    all_events=EvidencePage((site/('recovery'+suffix+'.html')).read_text(encoding='utf-8'))
    videos=development.payloads['pilot-data']['videos']
    events=all_events.payloads['current-hr-data']['events']
    assert len(videos)==len({v['id'] for v in videos})==63
    assert len(events)==len({e['job'] for e in events})==53
    assert len(development.payloads['current-hr-data']['events'])==41
    for original in extra['videos']:
        shown=next(v for v in videos if v['id']==original['id'])
        assert {k:v for k,v in shown.items() if k not in ('stage','batch','asset_prefix')}==original
        assert (site/shown['asset_prefix']/str(shown['id'])/'comparison.mp4').is_file()
        assert (site/shown['asset_prefix']/str(shown['id'])/'visuals/00000.jpg').is_file()
    for original in extra['events']:
        shown=next(e for e in events if e['job']==original['job'])
        assert {k:v for k,v in shown.items() if k not in ('stage','asset_prefix')}==original
        assert (site/shown['asset_prefix']/'hr'/shown['job']/'scores.csv.txt').is_file()
    text=(site/('index'+suffix+'.html')).read_text(encoding='utf-8')
    if (site/'current-results/team/manifest.json').is_file():
        assert ('三组实验记录' if language=='zh' else 'Member studies') in text
    else:
        assert ('实验结果' if language=='zh' else 'Experiment results') in text
    assert not any(old in text for old in ('当前 30 步结果','Current 30-step results','11 月 30 日开发复验','November 30 replication'))


@pytest.mark.parametrize('suffix', ['', '.en'])
def test_member_results_keep_cohorts_and_latest_statistics_separate(site, suffix):
    from learning.site_audit import Page as EvidencePage
    path=site/'current-results/team/manifest.json'
    if not path.is_file():pytest.skip('Member evidence absent')
    team=json.loads(path.read_text(encoding='utf-8'))
    assert team['status']=='passed'
    assert team['members']['christina']['commit'].startswith('ee8393c')
    assert team['members']['jingdi']['commit'].startswith('79727bf')
    assert team['statistics']['sign_test_wins_losses_ties']==[31,7,1]
    page=EvidencePage((site/('conclusions'+suffix+'.html')).read_text(encoding='utf-8'))
    evidence=next(t for t in page.tables if t['section']=='evidence')['rows'][1:]
    assert {(r[0],r[1],r[2],r[3]) for r in evidence}=={
        ('Yupu','40','A0','63.23'),('Yupu','40','B0','62.84'),
        ('Jingdi','40','A0','63.2'),('Jingdi','40','B0','65.3'),
        ('Christina','39','A0','64.07'),('Christina','39','B0','66.06')}
    for member in ('yupu','jingdi','christina'):
        assert (site/(member+suffix+'.html')).is_file()
    assert len(list(csv.DictReader((site/'current-results/yupu-baselines.csv.txt').open(encoding='utf-8-sig'))))==143
    records=list(csv.DictReader((site/'current-results/yupu-events.csv.txt').open(encoding='utf-8-sig')))
    assert len(records)==630
    assert len({r['job'] for r in records})==53
    assert all(int(r['R_minus_H'])==int(r['R'])-int(r['H']) for r in records)


@pytest.mark.parametrize('suffix', ['', '.en'])
def test_program_features_remain_directly_accessible_after_member_integration(site, suffix):
    target='program'+suffix+'.html'
    roots=['index','program']
    if (site/('yupu'+suffix+'.html')).is_file():roots.append('yupu')
    for root in roots:
        text=(site/(root+suffix+'.html')).read_text(encoding='utf-8')
        page=Page(text)
        assert {target+'#calls',target+'#parameters'} <= set(page.refs)
        team_home = root == 'index' and (site/'current-results/team/manifest.json').is_file()
        if team_home:
            card = re.search(r'<article data-study="yupu">(.*?)</article>', text, re.S)[1]
            assert {target+'#calls', target+'#parameters', 'results'+suffix+'.html#viewer'} <= set(Page(card).refs)
            assert 'class="implementation-shortcuts"' not in text
        else:
            assert 'class="implementation-shortcuts"' in text
    program=(site/target).read_text(encoding='utf-8')
    assert program.index('id="calls"') < program.index('id="parameters"')
    assert 'call-map' in program
    refs=Page(program).refs
    for name in ('run.py','detector.py','bytetrack.py','sam_baseline.py','evaluate.py'):
        assert any(href.startswith('baseline-code/'+name+suffix+'.html#L') for href in refs)


class Page(HTMLParser):
    def __init__(self,text):
        super().__init__();self.ids=[];self.refs=[];self.feed(text)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if 'id' in a:self.ids.append(a['id'])
        for k in ('href','src','poster'):
            if a.get(k):self.refs.append(a[k])


@pytest.mark.parametrize('suffix', ['', '.en'])
def test_member_guides_resolve_to_their_own_committed_source(site, suffix):
    index = site/'current-results/team/manifest.json'
    if not index.is_file():
        pytest.skip('Member evidence absent')
    members = json.loads(index.read_text(encoding='utf-8'))['members']
    allowed = set(json.loads((site/'current-results/public-files.json').read_text(encoding='utf-8'))['files'])
    program = Page((site/('program'+suffix+'.html')).read_text(encoding='utf-8'))
    assert '#yupu-code' in program.refs and 'yupu-code' in program.ids
    for member in ('christina','jingdi'):
        guide = member+suffix+'.html'
        assert guide+'#code' in program.refs
        html = (site/guide).read_text(encoding='utf-8')
        section = html.split('<section id="code"',1)[1].split('</section>',1)[0]
        sources = {Path(r['source']).name:r for r in members[member]['sources'] if r['source'].endswith('.py')}
        visited = set()
        for href in set(Page(section).refs):
            url = urlsplit(href)
            name = Path(url.path).name.removesuffix(suffix+'.html')
            assert url.path == f'{member}-code/{name}{suffix}.html' and url.path in allowed
            record = sources[name]
            reader = (site/url.path).read_text(encoding='utf-8')
            assert members[member]['commit'] in reader and record['source_sha256'] in reader
            assert '../'+guide+'#code' in Page(reader).refs
            assert '../'+record['file'] in Page(reader).refs and record['file'] in allowed
            line = int(url.fragment.removeprefix('L'))
            raw_line = (site/record['file']).read_text(encoding='utf-8-sig').splitlines()[line-1]
            assert f'id="L{line}"><a href="#L{line}">{line}</a> {escape(raw_line)}\n' in reader
            assert raw_line.lstrip().startswith(('def ', 'class '))
            visited.add(name)
        assert visited == set(sources)


@pytest.mark.parametrize('suffix', ['', '.en'])
def test_body_readthrough_connects_studies_and_preserves_units(site, suffix):
    if not (site/'current-results/team/manifest.json').is_file():
        pytest.skip('Member evidence absent')
    route = ['index', 'christina', 'jingdi', 'yupu', 'conclusions']
    bodies = {slug:(site/(slug+suffix+'.html')).read_text(encoding='utf-8').split('<main id="main">')[1].split('</main>')[0]
              for slug in route}
    for slug, following in zip(route, route[1:]):
        assert re.findall(r'<a rel="next" href="([^"]+)">', bodies[slug]) == [following+suffix+'.html']
    assert 'rel="next"' not in bodies['conclusions']
    home_route = re.search(r'<ol class="study-route">(.*?)</ol>', bodies['index'], re.S)[1]
    assert Page(home_route).refs == [slug+suffix+'.html' for slug in route[1:]]
    review = bodies['index'].split('<section id="review"',1)[1].split('</section>',1)[0]
    assert Page(review.split('</ol>',1)[1]).refs == ['program'+suffix+'.html'+anchor for anchor in ('#calls','#parameters')]
    case = re.search(r'<article class="reading-example">(.*?)</article>', bodies['yupu'], re.S)[1]
    assert Page(case).refs == ['development'+suffix+'.html?video=2909&frame=20&hrEvent=development-18&hrBox=yolo&hrWindow=30#events']
    assert all(str(v) in case for v in (2909,20,21,30))
    assert 'yupu'+suffix+'.html#recovery-results' in Page(bodies['jingdi']).refs
    report = bodies['conclusions']
    for ref in ('yupu'+suffix+'.html#recovery-results','jingdi'+suffix+'.html#recovery','christina'+suffix+'.html#statistics'):
        assert ref in Page(report).refs
    history = report.split('<section id="history"',1)[1].split('</section>',1)[0]
    assert history.index('2909') < history.index('<table>')
    export = (site/'current-results/team'/('conclusions.'+('en' if suffix else 'zh')+'.txt')).read_text(encoding='utf-8')
    for number in ('+1.98', '-8.43', '+9.11', '2909', '25/30', '84.4%', '99.2%'):
        assert number in report and number in export


@pytest.mark.parametrize('suffix', ['', '.en'])
def test_shared_outline_keeps_member_evidence_under_its_owner(site, suffix):
    if not (site/'current-results/team/manifest.json').is_file():
        pytest.skip('Member evidence absent')
    members = ['christina', 'jingdi', 'yupu']
    def sidebar(slug):
        text = (site/(slug+suffix+'.html')).read_text(encoding='utf-8')
        return text.split('id="project-navigation"',1)[1].split('</nav>',1)[0]

    outline = sidebar('index')
    assert re.findall(r'data-member="([^"]+)"', outline) == members
    assert 'class="member-resources" name="member-resources" open' not in outline
    assert len(Page(outline).refs) == len(set(Page(outline).refs))
    top_links = outline.split('<div class="member-studies">',1)[0]
    assert '<details' not in top_links
    assert Page(top_links).refs == ['index'+suffix+'.html','program'+suffix+'.html#calls','program'+suffix+'.html#parameters']
    assert Page(outline).refs[-1] == 'conclusions'+suffix+'.html'
    branches = re.split(r'data-member="(?:yupu|jingdi|christina)">', outline)[1:]
    for member, branch in zip(members, branches):
        refs = Page(branch).refs
        assert refs[0] == member+suffix+'.html'
        if member == 'yupu':
            assert {page+suffix+'.html'+anchor for page,anchor in [
                ('results','#viewer'),('recovery','#events'),
                ('development',''),('validation',''),('evaluation',''),('runs','')]} <= set(refs)
        else:
            assert all(urlsplit(ref).path == member+suffix+'.html' for ref in refs if ref != Page(outline).refs[-1])

    for slug in {urlsplit(url).path.removesuffix(suffix+'.html') for url in Page(outline).refs}:
        nav = sidebar(slug)
        assert Page(nav).refs == Page(outline).refs
        assert nav.count('aria-current="page"') == 1
        assert re.search(r'<a [^>]*data-route-page="'+slug+r'"[^>]*aria-current="page"', nav)
        deep = slug not in ('index','program','conclusions',*members)
        assert nav.count('class="member-resources" name="member-resources" open') == int(deep)
    home = (site/('index'+suffix+'.html')).read_text(encoding='utf-8')
    assert re.findall(r'<article data-study="([^"]+)">', home) == members
    assert re.findall(r'<section id="([^"]+)"', home) == [
        'start','review','method','scope','experiment-route','findings','sources']


@pytest.mark.parametrize('suffix', ['', '.en'])
def test_baseline_groups_explain_clip_counts_without_changing_scores(site, suffix):
    m=json.loads((site/'current-results/manifest.json').read_text(encoding='utf-8'))
    if not m.get('replication'):
        pytest.skip('Combined development coverage absent')
    extra=json.loads((site/m['replication']['index']).read_text(encoding='utf-8'))
    expected={
        'dev5': {v['id'] for v in m['viewer']['videos'] if v['batch']=='dev5'},
        'candidate': {v['id'] for v in m['viewer']['videos'] if v['batch'].startswith('candidate-')},
        'reserve': {v['id'] for v in m['viewer']['videos'] if v['batch'].startswith('reserve-')},
        'extension': {v['id'] for v in extra['videos']},
    }
    assert [len(v) for v in expected.values()]==[5,32,6,20]
    assert len(set.union(*expected.values()))==63
    home='yupu' if (site/('yupu'+suffix+'.html')).is_file() else 'index'
    for root in (home,'development','runs'):
        text=(site/(root+suffix+'.html')).read_text(encoding='utf-8')
        assert '5 + 32 + 6 + 20 = 63' in text
        assert text.count('id="additional-development-scores"')==1
        for group,ids in expected.items():
            roster=re.search(r'<p data-clip-group="'+group+r'">(.*?)</p>',text,re.S).group(1)
            assert {int(re.search(r'video=(\d+)',ref).group(1)) for ref in Page(roster).refs}==ids
        for row in m['baseline_aggregates']:
            shown=re.search(r'<tr data-score-scope="'+row['scope']+r'" data-model="'+row['model']+r'">(.*?)</tr>',text,re.S).group(1)
            cells=re.findall(r'<td>(.*?)</td>',shown,re.S)
            assert cells==[row['model'],*[f'{float(row[k]):.2f}' if k in ('HOTA','IDF1') else row[k] for k in ('HOTA','IDF1','FP','FN','IDSW')]]
        assert '<th>开发 5</th>' not in text
        assert '<th>开发补充 6</th>' not in text


@pytest.mark.parametrize('suffix', ['', '.en'])
def test_every_linked_clip_retains_its_own_saved_score_and_interpretation(site, suffix):
    from learning.site_audit import Page as EvidencePage
    m=json.loads((site/'current-results/manifest.json').read_text(encoding='utf-8'))
    extra=json.loads((site/m['replication']['index']).read_text(encoding='utf-8')) if m.get('replication') else None
    batches={batch['label']:batch for batch in m['batches']}
    for root in ('results','development','validation','evaluation','handbook'):
        text=(site/(root+suffix+'.html')).read_text(encoding='utf-8')
        videos=EvidencePage(text).payloads['pilot-data']['videos']
        assert len(re.findall(r'data-clip-findings="',text))==len(videos)
        for video in videos:
            batch=batches.get(video['batch'])
            metrics=batch['metrics'] if batch else extra['metrics'][str(video['id'])]
            finding=re.search(r'<aside class="baseline-clip-findings" data-clip-findings="'+str(video['id'])+r'">(.*?)</aside>',text,re.S).group(1)
            for method in ('A0','B0'):
                scores=metrics[method]['per_video'][str(video['id'])][video['focus']]['scores']
                shown=re.search(r'<tr data-clip-model="'+method+r'">(.*?)</tr>',finding,re.S).group(1)
                assert re.findall(r'<td>(.*?)</td>',shown)==[f'{scores[k]*100:.2f}' if k in ('HOTA','IDF1') else str(scores[k]) for k in ('HOTA','IDF1','FP','FN','IDSW')]
            source=(video.get('asset_prefix',m['prefix'])+'batches/'+batch['label']+'/metrics.json') if batch else m['replication']['index']
            assert source in Page(finding).refs
    overview='yupu' if (site/('yupu'+suffix+'.html')).is_file() else 'index'
    text=(site/(overview+suffix+'.html')).read_text(encoding='utf-8')
    assert 'class="baseline-viewer-links"' in text
    assert 'results'+suffix+'.html#viewer' in Page(text).refs


def test_current_pages_have_no_missing_assets_or_anchors(site):
    pages={p.name:Page(p.read_text(encoding='utf-8')) for p in site.glob('*.html') if '.before-refresh-' not in p.name}
    failures=[]
    for name,page in pages.items():
        assert len(page.ids)==len(set(page.ids)), f'Duplicate IDs: {name}'
        for ref in page.refs:
            u=urlsplit(ref)
            if u.scheme or u.netloc:continue
            path=unquote(u.path) or name
            target=site/path
            if not target.is_file():failures.append((name,ref,'missing file'));continue
            if u.fragment and target.suffix=='.html':
                other=pages.get(path) or Page(target.read_text(encoding='utf-8'))
                if unquote(u.fragment) not in other.ids:failures.append((name,ref,'missing anchor'))
    assert not failures, failures[:30]


def test_current_result_pages_do_not_reference_historical_result_assets(site):
    roots=['index','results','development','validation','evaluation','recovery','program','experiments','runs','handbook']
    for root in roots:
        for suffix in ('','.en'):
            text=(site/(root+suffix+'.html')).read_text(encoding='utf-8')
            page=Page(text)
            for ref in page.refs:
                assert not re.search(r'(?:pilot-results/(?!hr-aligned-20261129-3080/)|(?:validation|evaluation|natural-recovery|recovery(?:-long|-cohort)?)-results/|(?:01_boxes|02_masks|03_bytetrack|04_sam2)\.mp4|yolo_records\.jsonl|sam2_records\.jsonl)',ref), (root,ref)
            assert 'current-release' in text
    for path in (site/'pilot-results'/RELEASE/'records').glob('*.csv'):
        keys=next(csv.reader(path.open(encoding='utf-8-sig')))
        assert not any(k.startswith(('old_','delta_','change_')) for k in keys)


def test_verified_supplement_units_and_bilingual_measurement_pages(site):
    m=json.loads((site/'current-results/manifest.json').read_text(encoding='utf-8'))
    if not m.get('supplement'):
        pytest.skip('Approved supplementary measurements are not imported')
    supplement=m['supplement'];d=supplement['data']
    assert supplement['verification']['status']=='passed'
    assert round(d['ap']['metrics']['bbox']['AP']*100,2)==69.89
    assert round(d['ap']['metrics']['segm']['AP']*100,2)==59.84
    assert d['ap']['images']==1425
    assert round(d['performance']['A0']['median_fps'],2)==71.92
    assert round(d['performance']['B0']['median_fps'],2)==5.62
    assert [d['performance'][m]['calls_per_pass'] for m in ('A0','B0')]==[1425,296]
    assert len(d['correction_conditions'])==48 and len(d['paired_costs'])==24
    for suffix in ('','.en'):
        page=(site/('costs'+suffix+'.html')).read_text(encoding='utf-8')
        for number in ('69.89','59.84','71.92','5.62','115.2','920.5','162.0','1522.0','0.086','0.023','51.391','35.944'):
            assert number in page
        assert supplement['prefix']+'ap/pr-curves.png' in page
        assert supplement['prefix']+'verification.json' in page
        assert supplement['prefix']+'correction-cost/raw.csv.txt' in page
    catalog=json.loads((site/'current-results/public-files.json').read_text())['files']
    for old in ('summary.json','comparison.mp4','pilot-results/manifest.json','evaluation-results/manifest.json'):
        assert old not in catalog


def test_all_current_pages_have_latest_conclusion_boundaries(site):
    for suffix in ('','.en'):
        math=(site/('math'+suffix+'.html')).read_text(encoding='utf-8')
        dataset=(site/('dataset'+suffix+'.html')).read_text(encoding='utf-8')
        experiments=(site/('experiments'+suffix+'.html')).read_text(encoding='utf-8')
        program=(site/('program'+suffix+'.html')).read_text(encoding='utf-8')
        assert 'AP和正式成本仍待完成' not in math
        assert 'AP and formal costs remain pending' not in math
        assert 'both memory conditions must receive the same prompts at the same times' not in dataset
        assert ('27／30' if not suffix else '27/30') in experiments
        assert 't0−1' in experiments
        assert 'current-results/site-audit.json' in program


def test_site_audit_parser_retains_discontinuous_svg_segments():
    from learning.site_audit import Page
    p=Page('<svg data-curve-video="12"><polyline class="baseline-line baseline-line-A0" points="1,2"></polyline><polyline class="baseline-line baseline-line-A0" points="3,4"></polyline></svg>')
    assert p.curves[('12','A0')]==['1,2','3,4']


def test_talk_audit_reads_projected_copy_after_inline_script():
    from learning.site_audit import Page
    page = Page('<script>const widget = 1;</script>'
                '<section class="talk-slide" id="title"><h2>Title</h2>'
                '<details><summary>Notes</summary>Only the speaker sees me</details></section>'
                '<section class="talk-slide" id="methods" hidden><table><tr><td>ByteTrack</td></tr></table></section>'
                '<select id="jump-slide"><option value="title">1 · Christina</option>'
                '<option value="methods">2 · Christina</option></select>')
    assert page.initial_slides == ['title']
    assert page.slides == {'title': ['Title'], 'methods': ['ByteTrack']}
    assert page.tables[0]['rows'] == [['ByteTrack']]
    assert list(page.slide_menu) == ['title', 'methods']
