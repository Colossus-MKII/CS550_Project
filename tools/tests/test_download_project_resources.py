"""Integrity/error-path checks; these tests never contact resource servers."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import download_project_resources as downloader


class ResourceDownloadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.payload = b"verified demo resource"
        self.resource = {
            "File": "models/test.bin", "Bytes": len(self.payload),
            "SHA256": hashlib.sha256(self.payload).hexdigest(),
            "Source": "https://example.invalid/test.bin",
        }
        self.destination = self.root / self.resource["File"]

    def write_existing(self, data):
        self.destination.parent.mkdir(parents=True, exist_ok=True)
        self.destination.write_bytes(data)

    def test_defaults_are_only_two_required_models_and_one_video(self):
        rows = downloader.selected_resources()
        self.assertEqual({row["File"] for row in rows}, set(downloader.DEFAULT_FILES))
        self.assertEqual(len(downloader.selected_resources(all_videos=True)), 7)

    @patch.object(downloader, "urlopen")
    def test_valid_existing_file_is_skipped_without_network(self, request):
        self.write_existing(self.payload)
        downloader.prepare_resource(self.resource, self.root)
        request.assert_not_called()

    @patch.object(downloader, "urlopen")
    def test_corrupt_existing_file_requires_explicit_replacement(self, request):
        corrupt = b"x" * len(self.payload)
        self.write_existing(corrupt)
        with self.assertRaisesRegex(ValueError, "--replace-corrupt"):
            downloader.prepare_resource(self.resource, self.root)
        self.assertEqual(self.destination.read_bytes(), corrupt)
        request.assert_not_called()

    @patch.object(downloader, "urlopen")
    def test_verified_download_is_published_without_partial_files(self, request):
        request.return_value = io.BytesIO(self.payload)
        downloader.prepare_resource(self.resource, self.root)
        self.assertEqual(self.destination.read_bytes(), self.payload)
        self.assertEqual(list(self.destination.parent.iterdir()), [self.destination])

    @patch.object(downloader, "urlopen")
    def test_bad_download_keeps_previous_file_and_cleans_partial(self, request):
        self.write_existing(b"original corrupt file")
        request.return_value = io.BytesIO(b"x" * len(self.payload))
        with self.assertRaisesRegex(ValueError, "validation"):
            downloader.prepare_resource(self.resource, self.root, replace_corrupt=True)
        self.assertEqual(self.destination.read_bytes(), b"original corrupt file")
        self.assertEqual(list(self.destination.parent.iterdir()), [self.destination])

    @patch.object(downloader, "urlopen")
    def test_explicit_replacement_uses_verified_bytes(self, request):
        self.write_existing(b"corrupt")
        request.return_value = io.BytesIO(self.payload)
        downloader.prepare_resource(self.resource, self.root, replace_corrupt=True)
        self.assertEqual(self.destination.read_bytes(), self.payload)

    @patch.object(downloader, "urlopen")
    def test_check_missing_file_does_not_create_directories_or_download(self, request):
        with self.assertRaises(FileNotFoundError):
            downloader.prepare_resource(self.resource, self.root, check_only=True)
        self.assertFalse(self.destination.parent.exists())
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
