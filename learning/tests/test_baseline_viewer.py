"""One clip binds saved video, curve, review frames and diagnostic controls."""
from html.parser import HTMLParser
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from learning.baseline_viewer import localization_curve, unified_viewer
from learning.pilot_page import review_frame_links


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def clip():
    return {'id':2686,'frames':3,'focus':'person','worst_frames':[1],
            'A0':[{'mean_best_mask_iou':v} for v in [.2,.4,.6]],
            'B0':[{'mean_best_mask_iou':v} for v in [.1,.3,.5]]}


def test_curve_points_retain_saved_values_without_scoring_again():
    video = clip()
    svg = ET.fromstring(localization_curve(video, 'saved/', 'en'))
    paths = svg.findall('polyline')
    for path, method in zip(paths, ('A0','B0')):
        points = [tuple(map(float, p.split(','))) for p in path.attrib['points'].split()]
        assert points == [(48+570*i/2, 178-150*row['mean_best_mask_iou']) for i,row in enumerate(video[method])]
    assert len(svg.findall('circle')) == 2


@pytest.mark.parametrize('language', ['zh','en'])
def test_single_master_media_and_controls_serve_every_clip(language):
    a = clip()
    b = {**a, 'id':2744, 'focus':'dog'}
    text = unified_viewer({'prefix':'saved/', 'viewer':{'videos':[a,b]}}, language, review_frame_links, '')
    tags = Tags(text).tags
    assert len([t for t,a in tags if t=='video']) == 1
    assert [a['id'] for t,a in tags if a.get('id')=='video-select'] == ['video-select']
    assert {a['data-baseline-panel'] for t,a in tags if 'data-baseline-panel' in a} == {'2686','2744'}
    assert {a['data-curve-video'] for t,a in tags if 'data-curve-video' in a} == {'2686','2744'}
    ids = [a['id'] for _,a in tags if 'id' in a]
    assert len(ids) == len(set(ids))
    assert {'curves','frame-image','frame-summary','diagnostic-table','baseline-video'} <= set(ids)
    assert 'project-video-player' not in text  # One master controller owns media seeking.
    assert len([a for _,a in tags if 'data-baseline-mode' in a]) == 2


def test_all_saved_curves_are_derived_from_the_matching_clip():
    site = Path(__file__).resolve().parents[2]/'outputs/learning/20261011-095748-9d89fd'
    path = site/'pilot-results/manifest.json'
    if not path.exists():
        pytest.skip('Optional saved baseline evidence absent')
    manifest = json.loads(path.read_text(encoding='utf-8'))
    count = 0
    for video in manifest['viewer']['videos']:
        svg = ET.fromstring(localization_curve(video, manifest['prefix'], 'en'))
        for polyline,method in zip(svg.findall('polyline'),('A0','B0')):
            points = [tuple(map(float,p.split(','))) for p in polyline.attrib['points'].split()]
            assert len(points) == video['frames']
            for i,(x,y) in enumerate(points):
                assert x == pytest.approx(48+570*i/max(1,video['frames']-1),abs=.00051)
                assert y == pytest.approx(178-150*video[method][i]['mean_best_mask_iou'],abs=.00051)
                count += 1
    assert count == 2*sum(v['frames'] for v in manifest['viewer']['videos'])
