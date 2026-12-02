"""Source views are derived from saved text, with checked hashes and line links."""
from hashlib import sha256
from html.parser import HTMLParser
import json
import re
from pathlib import Path
import shutil
from urllib.parse import urlsplit

import pytest

from learning.call_map import call_map, snapshot_catalog


class Links(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.links, self.ids = [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "href" in attrs:
            self.links.append(attrs["href"])
        if "id" in attrs:
            self.ids.append(attrs["id"])


def fixture_snapshot(root):
    source = root / "pilot-results/fixture/code/run.py.txt"
    source.parent.mkdir(parents=True)
    raw = b'raise AssertionError("Never execute saved source")\n\ndef main():\n    return execute()\n\ndef execute():\n    return 0\n'
    source.write_bytes(raw)
    return source, {"run": "fixture", "prefix": "pilot-results/fixture/", "summary": {"source_files": {"run.py": sha256(raw).hexdigest()}}}


def test_snapshot_is_parsed_without_execution_and_keeps_original_bytes(tmp_path):
    source, manifest = fixture_snapshot(tmp_path)
    original = source.read_bytes()
    catalog = snapshot_catalog(tmp_path, manifest)
    assert source.read_bytes() == original
    assert catalog["run.py"]["definitions"] == {"main": 3, "execute": 6}
    for suffix in ("", ".en"):
        text = (tmp_path / f"baseline-code/run.py{suffix}.html").read_text(encoding="utf-8")
        assert 'id="L6"' in text and '#L6' in text
        assert 'Never execute saved source' in text
        assert '../pilot-results/fixture/code/run.py.txt' in text
    fallback = call_map(manifest, catalog, "en")
    assert "snapshot-archive" in fallback
    assert "detector.detect_video" not in fallback


def test_modified_snapshot_is_rejected_before_views_are_written(tmp_path):
    source, manifest = fixture_snapshot(tmp_path)
    source.write_text("pass\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Snapshot fingerprint differs"):
        snapshot_catalog(tmp_path, manifest)
    assert not (tmp_path / "baseline-code").exists()


def test_saved_baseline_call_map_links_resolve_to_frozen_definition_lines(tmp_path):
    site = Path(__file__).resolve().parents[2] / "outputs/learning/20261011-095748-9d89fd"
    manifest_path = site / "pilot-results/manifest.json"
    if not manifest_path.exists():
        pytest.skip("Optional saved baseline snapshot is absent")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    origin = site / manifest["prefix"] / "code"
    destination = tmp_path / manifest["prefix"] / "code"
    shutil.copytree(origin, destination)
    before = {p.name: p.read_bytes() for p in origin.iterdir() if p.is_file()}
    catalog = snapshot_catalog(tmp_path, manifest)
    assert len(catalog) == len(manifest["summary"]["source_files"])
    for language in ("zh", "en"):
        diagram = call_map(manifest, catalog, language)
        assert "snapshot-entry" in diagram and "snapshot-call-sequence" in diagram
        assert "model.predict()" in diagram and "predictor.propagate_in_video()" in diagram
        assert "tracker.update()" in diagram and "metric.eval_sequence()" in diagram
        external = dict(re.findall(r'class="snapshot-call-node snapshot-external" href="([^"]+)"><code>([^<]+)\(\)</code>', diagram))
        assert set(external.values()) == {'model.predict','tracker.update','predictor.init_state',
            'predictor.propagate_in_video','predictor.add_new_points_or_box','predictor.propagate_in_video_preflight','metric.eval_sequence'}
        main = diagram.split('class="snapshot-call-sequence"', 1)[1].split('<h3>', 1)[0]
        assert 'report.py' not in main and 'recovery.py' not in main and 'verify.py' not in main
        for href in Links(diagram).links:
            target = urlsplit(href)
            if not target.path.startswith("baseline-code/"):
                continue
            page = tmp_path / target.path
            assert page.is_file(), href
            assert not target.fragment or target.fragment in Links(page.read_text(encoding="utf-8")).ids, href
            if target.fragment:
                name = page.name.removesuffix('.html').removesuffix('.en')
                line = int(target.fragment[1:])
                if href in external:
                    assert external[href]+'(' in catalog[name]["text"].splitlines()[line-1], href
                else:
                    assert line in catalog[name]["definitions"].values(), href
        assert all(f'baseline-code/{name}' in diagram for name in catalog)
    assert before == {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()}
