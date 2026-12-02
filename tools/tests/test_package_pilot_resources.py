"""File packaging tests only; no datasets, checkpoints or models are loaded."""

import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from tools import package_pilot_resources as package


def test_deleted_artificial_branch_paths_are_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(package, "ROOT", tmp_path)
    path = tmp_path / "history_check.py.txt"
    path.write_text("never package", encoding="utf-8")
    with pytest.raises(ValueError, match="Deleted artificial-error"):
        package.safe_files(path.name)


def test_zip_has_member_hashes_and_valid_crc(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    monkeypatch.setattr(package, "ROOT", source)
    payload = source / "sample.txt"
    payload.write_text("existing file only\n", encoding="utf-8")
    result = package.build_zip(tmp_path, "test.zip", [payload], "test")
    with zipfile.ZipFile(tmp_path / "test.zip") as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read(package.PREFIX + "PACKAGE_MANIFEST_TEST.json"))
        assert manifest["members"][0]["sha256"] == hashlib.sha256(payload.read_bytes()).hexdigest()
        assert archive.read(package.PREFIX + "sample.txt") == payload.read_bytes()
    assert result["crc_verified"]
    assert not (tmp_path / "test.zip.partial").exists()
    with pytest.raises(FileExistsError):
        package.build_zip(tmp_path, "test.zip", [payload], "test")


def test_original_zip_copy_is_byte_identical(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    monkeypatch.setattr(package, "ROOT", source)
    monkeypatch.setattr(package, "RAW_DATA", "dataset.zip")
    with zipfile.ZipFile(source / "dataset.zip", "w") as archive:
        archive.writestr("existing.txt", "not a model experiment")
    output = tmp_path / "output"
    output.mkdir()
    expected = package.sha256_file(source / "dataset.zip")
    result = package.copy_original_dataset(output, expected)
    assert (output / "dataset.zip").read_bytes() == (source / "dataset.zip").read_bytes()
    assert result["sha256"] == expected and result["upstream_byte_identical"]
