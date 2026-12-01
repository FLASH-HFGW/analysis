"""Operational certificate selection tests."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from run_iq_v32_experimental import choose_certificate, file_identity


class OperationalTest(unittest.TestCase):
    def test_registration_identity_detects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"raw"
            path.write_bytes(b"abcd")
            original = file_identity(path, raw=True)
            path.write_bytes(b"dcba")
            self.assertNotEqual(file_identity(path, raw=True), original)

    def test_missing_and_incompatible_certificates_select_cold(self):
        self.assertFalse(choose_certificate(None, None, {}, 1)[0])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"certificate.json"
            path.write_text(json.dumps({"version": 1, "run": 1, "raw": {}}))
            with patch("run_iq_v32_experimental.certificate", return_value={"version": 1, "run": 2, "raw": {}}):
                self.assertFalse(choose_certificate(path, path, {}, 2)[0])
            with patch("run_iq_v32_experimental.certificate", return_value={"version": 1, "run": 1, "raw": {}}):
                self.assertTrue(choose_certificate(path, path, {}, 1)[0])
