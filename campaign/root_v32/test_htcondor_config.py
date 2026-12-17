"""Shared HTCondor configuration contract tests."""
import json
import tempfile
import unittest
from pathlib import Path

from campaign.htcondor_config import load, submit_lines


class SharedHTCondorConfigTests(unittest.TestCase):
    def test_established_site_settings(self):
        data, digest = load(Path("config/htcondor.json"))
        self.assertEqual(data["schedd"], "condor.psge.cloud.infn.it")
        self.assertEqual(data["oauth"]["service"], "t1")
        self.assertEqual(data["oauth"]["permissions"],
                         ["profile", "email", "openid", "offline_access"])
        self.assertEqual(data["transfer"],
                         {"should_transfer_files": "YES",
                          "when_to_transfer_output": "ON_EXIT"})
        self.assertEqual(len(digest), 64)

    def test_changed_shared_values_are_rendered(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "htcondor.json"
            data = json.loads(Path("config/htcondor.json").read_text())
            data["schedd"] = "test.schedd.example"
            data["oauth"]["service"] = "testsvc"
            data["oauth"]["permissions"] = ["profile", "email"]
            data["oauth"]["credential_filename"] = "testsvc.use"
            path.write_text(json.dumps(data))
            resolved, digest = load(path)
            rendered = submit_lines(resolved)
            self.assertIn("use_oauth_services = testsvc", rendered)
            self.assertIn("testsvc_oauth_permissions = profile,email", rendered)
            self.assertIn("FLASH_HTCONDOR_CREDENTIAL_FILENAME=testsvc.use", rendered)
            self.assertNotEqual(digest, load(Path("config/htcondor.json"))[1])


if __name__ == "__main__":
    unittest.main()
