"""Presentation checks use saved evidence or metadata fixtures, never models."""

import json
import os
import re
from pathlib import Path

import pytest

from learning import split_results


@pytest.mark.parametrize(
    "value",
    [
        {"source": "D:\\private\\run"},
        {"source": "file:///D:/run"},
        {"nested": ["/home/user/secret"]},
    ],
)
def test_public_manifest_rejects_machine_paths(tmp_path, value):
    dest = tmp_path / "manifest.json"
    with pytest.raises(ValueError, match="Machine paths"):
        split_results.write_public(dest, value)
    assert not dest.exists()


def test_unverified_archive_cannot_create_published_assets(tmp_path, monkeypatch):
    monkeypatch.setattr(split_results, "ROOT", tmp_path)
    names = split_results.BATCHES["evaluation"]
    roots = [tmp_path / "experiments/runs" / name for name in names]
    values = [
        [
            ("summary.json", {"status": "failed"}),
            ("verification.json", {"status": "passed"}),
        ],
        [("cohort.json", {"status": "completed"}), ("frozen-events.json", {})],
        [
            ("results.json", {"status": "completed"}),
            ("verification.json", {"status": "passed"}),
        ],
    ]
    for root, files in zip(roots, values):
        root.mkdir(parents=True)
        for name, value in files:
            (root / name).write_text(json.dumps(value))
    out = tmp_path / "site"
    with pytest.raises(ValueError, match="verified complete"):
        split_results.import_split(out, "evaluation")
    assert not out.exists()


def test_imported_real_split_records_preserve_scope_and_measured_scores():
    value = os.environ.get("CS550_SITE_OUTPUT")
    if not value:
        pytest.skip("Saved site evidence is optional in source-only clones")
    output = Path(value)
    presentation = output / 'history/pre-aligned-20261129' if (output/'current-results/manifest.json').is_file() else output
    for split in ("validation", "evaluation"):
        data = json.loads(
            (output / (split + "-results/manifest.json")).read_text(encoding="utf-8")
        )
        assert data["status"] == "completed" and data["baseline_videos"] == 40
        assert (
            data["main_branches"] == 48
            and data["repeat_branches"] == 8
            and len(data["cases"]) == 6
        )
        native = (
            split_results.ROOT / "experiments/runs" / split_results.BATCHES[split][0]
        )
        actual = split_results.read(native / "metrics.json")
        assert data["macro"] == {m: v["macro"] for m, v in actual.items()}
        for case in data["cases"]:
            assert len(case["pairs"]) == 12
            for item in case["media"].values():
                assert (output / item["video"]).is_file()
        for suffix in ("", ".en"):
            page = (presentation / (split + suffix + ".html")).read_text(encoding="utf-8")
            assert (
                'id="language-toggle"' in page
                and 'data-route-page="evaluation"' in page
            )
            assert "file://" not in page and "@@" not in page
            # Check displayed signed effects against independent saved N/H/R values.
            event_blocks = page.split('<details class="split-event"')[1:]
            for case, block in zip(data["cases"], event_blocks):
                rows = re.findall(r"<tr>(.*?)</tr>", block.split("</table>", 1)[0])
                cells = [re.findall(r"<td>(.*?)</td>", row) for row in rows]
                shown = {row[0]: row for row in cells if row}
                for pair in case["pairs"]:
                    if pair["window"] != 30:
                        continue
                    row = shown[pair["model"] + " / " + pair["condition"]]
                    n, h, r = [pair[g]["correct_visible_steps"] for g in ("uncorrected", "H", "R")]
                    assert [int(v) for v in row[2:7]] == [n, h, r, h - n, r - h]
    held = split_results.read(output / "evaluation-results/manifest.json")
    assert not any(c["labels"]["B0"] == "persistent_failure" for c in held["cases"])
    ef = next(c for c in held["cases"] if c["event_id"] == "EF01")
    for p in ef["pairs"]:
        if p["model"] == "A" and p["window"] == 30:
            assert [
                p[g]["correct_visible_steps"] for g in ("uncorrected", "H", "R")
            ] == [0, 19, 1]
