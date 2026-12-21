import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import run3_v32_cycle as lane


class Run3V32SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.settings = lane.load_settings(Path("config/autoreco_run3_v32.json"))

    def test_destination_and_raw_urls_are_versioned(self):
        self.assertEqual(lane.raw_url(self.settings, 6753),
                         "davs://xfer-archive.cr.cnaf.infn.it:8443/flash/data/LNF/run06753.mid.gz")
        self.assertEqual(lane.output_url(self.settings, 6753),
                         "davs://xfer-archive.cr.cnaf.infn.it:8443/flash/analysis/autoreco/Run3/v3.2/run06753_iq_v3.2.root")

    def test_discovery_is_independent_of_v31_fields_and_activation(self):
        records = [
            {"run": 6753, "filename": "run06753.mid.gz", "rucio_status": 0,
             "reco_done": 1, "reco_version": "3.1", "reco_output_path": "old"},
            {"run": 6752, "filename": "run06752.mid.gz", "rucio_status": 0,
             "reco_done": 0},
            {"run": 6754, "filename": "run06754.mid.gz", "rucio_status": 2,
             "reco_done": 0},
        ]
        selected, blocked = lane.eligible_records(records, self.settings)
        self.assertEqual([run for run, _ in selected], [6753])
        self.assertEqual(blocked["before_activation_boundary"], 1)
        self.assertEqual(blocked["raw_not_released"], 1)

    def test_remote_manifest_requires_authoritative_sha256_and_adler32(self):
        calls = []
        def fake_gfal(tool, *args, **kwargs):
            calls.append((tool, args))
            if tool == "stat": return "Size: 1234\n"
            if args[-1] == "SHA256": return "SHA256: " + "a" * 64
            return "ADLER32: deadbeef"
        with mock.patch.object(lane, "gfal", side_effect=fake_gfal):
            manifest, error = lane.raw_manifest(self.settings, 6753)
        self.assertIsNone(error)
        self.assertEqual(manifest["sha256"], "a" * 64)
        self.assertEqual(manifest["adler32"], "deadbeef")
        self.assertEqual(manifest["bytes"], 1234)
        self.assertEqual([x[0] for x in calls], ["stat", "sum", "sum"])

    def test_missing_sha256_blocks_without_fallback(self):
        def fake_gfal(tool, *args, **kwargs):
            if tool == "stat": return "Size: 1234\n"
            raise RuntimeError("SHA256 unsupported")
        with mock.patch.object(lane, "gfal", side_effect=fake_gfal):
            manifest, error = lane.raw_manifest(self.settings, 6753)
        self.assertIsNone(manifest)
        self.assertIn("raw_checksum_unavailable", error)

    def test_dry_run_does_not_create_runtime_state(self):
        records = [{"run": 6753, "filename": "run06753.mid.gz", "rucio_status": 0}]
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            self.settings["runtime_dir"] = str(runtime)
            result = lane.plan(self.settings, records, runtime, query_remote=False)
            self.assertEqual(result["runs"][0]["action"], "remote_query_disabled")
            self.assertFalse(runtime.exists())

    def test_existing_product_is_reconciled_and_not_rebuilt(self):
        records = [{"run": 6753, "filename": "run06753.mid.gz", "rucio_status": 0,
                    "reco_done": 0}]
        with tempfile.TemporaryDirectory() as directory,              mock.patch.object(lane, "active_jobs", return_value=([], None)),              mock.patch.object(lane, "existing_product", return_value={"status": "present_remote_identity_only"}):
            result = lane.plan(self.settings, records, Path(directory), query_remote=True)
        self.assertEqual(result["runs"][0]["action"], "reconcile_existing_skip")
        self.assertEqual(result["proposed_submissions"], 0)


if __name__ == "__main__":
    unittest.main()
