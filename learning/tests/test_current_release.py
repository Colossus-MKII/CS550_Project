"""Presentation-only acceptance of the saved aligned-release adapter."""
import csv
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


class Page(HTMLParser):
    def __init__(self,text):
        super().__init__();self.ids=[];self.refs=[];self.feed(text)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if 'id' in a:self.ids.append(a['id'])
        for k in ('href','src','poster'):
            if a.get(k):self.refs.append(a[k])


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
