"""Display coordinates for the saved six-panel baseline media."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

from .current_release import ROOT, read


def clip_boxes(job, samples, record, video):
    vid = str(video['id'])
    predictions = {m: read(job / vid / m / 'predictions.json') for m in ('A0', 'B0')}
    frames = []
    for f in range(video['frames']):
        gt = {}
        boxes = {'GT': gt}
        for target in video['A0'][f]['targets']:
            key = target['gt_id']
            with Image.open(samples / vid / f'mask-{key - 1}' / f'{f:05d}.png') as mask:
                box = mask.getchannel('A').getbbox()
                if box is None or mask.size != (record['width'], record['height']):
                    raise ValueError(f'Visible GT box missing or misaligned at {vid}/{f}/{key}')
            gt[str(key)] = box
        for method, rows in predictions.items():
            row = rows[f]
            if row['frame'] != f:
                raise ValueError(f'Prediction frame mismatch at {vid}/{method}/{f}')
            boxes[method] = {str(obj['id']): [round(x) for x in obj['box_xyxy']] for obj in row['objects']}
            for target in video[method][f]['targets']:
                pred = target['matched_prediction_id']
                if str(target['gt_id']) not in gt or (pred is not None and str(pred) not in boxes[method]):
                    raise ValueError(f'Match without a saved box at {vid}/{method}/{f}')
        frames.append(boxes)
    return {'width': record['width'], 'height': record['height'], 'frames': frames}


def viewer_boxes(output, manifest):
    """Keep a portable rendering input per immutable release, independent of scores."""
    joined = {}
    releases = [manifest['run']]
    if manifest.get('replication'):
        releases.append(manifest['replication']['run'])
    for release in releases:
        cache = output / 'current-results' / f'{release}-viewer-boxes.json'
        if cache.is_file():
            joined.update(read(cache))
            continue
        source = ROOT / 'experiments/runs' / release
        if release == manifest['run']:
            jobs = [source / 'baseline' / Path(item['new']).name for item in read(source / 'baseline-plan.json')]
        else:
            receipts = manifest['extension']['verification']['receipts']
            jobs = [(source / key).parent for key in receipts if Path(key).parts[0] in ('baseline', 'baseline64')]
        clips = {}
        for job in jobs:
            summary = read(job / 'summary.json')
            samples = job / summary['data_root_relative_to_run']
            records = {v['id']: v for v in read(job / 'input-manifest.json')['videos']}
            for video in read(job / 'viewer-data.json')['videos']:
                clips[str(video['id'])] = clip_boxes(job, samples, records[video['id']], video)
        with NamedTemporaryFile(dir=cache.parent, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            temporary.write_text(json.dumps(clips, separators=(',', ':')), encoding='utf-8')
            temporary.replace(cache)
        finally:
            temporary.unlink(missing_ok=True)
        joined.update(clips)
    return joined
