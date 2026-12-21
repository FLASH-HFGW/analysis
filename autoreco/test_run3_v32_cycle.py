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
        self.assertEqual(lane.raw_url(self.settings, 9664),
                         "davs://xfer-archive.cr.cnaf.infn.it:8443/flash/data/LNF/run09664.mid.gz")
        self.assertEqual(lane.output_url(self.settings, 9664),
                         "davs://xfer-archive.cr.cnaf.infn.it:8443/flash/analysis/autoreco/Run3/v3.2/run09664_iq_v3.2.root")

    def test_discovery_is_independent_of_v31_fields_and_activation(self):
        records = [
            {"run": 9667, "filename": "run09667.mid.gz", "rucio_status": 0,
             "reco_done": 1, "reco_version": "3.1", "reco_output_path": "old"},
            {"run": 9666, "filename": "run09666.mid.gz", "rucio_status": 0,
             "reco_done": 0},
            {"run": 9668, "filename": "run09668.mid.gz", "rucio_status": 2,
             "reco_done": 0},
        ]
        selected, blocked = lane.eligible_records(records, self.settings)
        self.assertEqual([run for run, _ in selected], [9667])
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
            manifest, error = lane.raw_manifest(self.settings, 9664)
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
            manifest, error = lane.raw_manifest(self.settings, 9664)
        self.assertIsNone(manifest)
        self.assertIn("raw_checksum_unavailable", error)

    def test_dry_run_does_not_create_runtime_state(self):
        records = [{"run": 9667, "filename": "run09667.mid.gz", "rucio_status": 0}]
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            self.settings["runtime_dir"] = str(runtime)
            result = lane.plan(self.settings, records, runtime, query_remote=False)
            self.assertEqual(result["runs"][0]["action"], "remote_query_disabled")
            self.assertFalse(runtime.exists())

    def test_existing_product_is_reconciled_and_not_rebuilt(self):
        records = [{"run": 9667, "filename": "run09667.mid.gz", "rucio_status": 0,
                    "reco_done": 0}]
        with tempfile.TemporaryDirectory() as directory,              mock.patch.object(lane, "active_jobs", return_value=([], None)),              mock.patch.object(lane, "existing_product", return_value={"status": "present_remote_identity_only"}):
            result = lane.plan(self.settings, records, Path(directory), query_remote=True)
        self.assertEqual(result["runs"][0]["action"], "reconcile_existing_skip")
        self.assertEqual(result["proposed_submissions"], 0)


if __name__ == "__main__":
    unittest.main()

class Run3V32LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.settings = lane.load_settings(Path("config/autoreco_run3_v32.json"))

    def test_raw_manifest_has_exact_generator_contract_and_provenance_is_separate(self):
        with mock.patch.object(lane, "gfal", side_effect=lambda tool, *args, **kwargs:
                               "Size: 10\n" if tool == "stat" else ("a" * 64 if args[-1] == "SHA256" else "deadbeef")):
            manifest, error = lane.raw_manifest(self.settings, 9664)
        self.assertIsNone(error)
        self.assertEqual(set(manifest), {"url", "bytes", "sha256", "adler32"})
        self.assertNotIn("checksum_source", manifest)
        self.assertEqual(lane.scheduler_provenance(self.settings)["checksum_source"], "GFAL remote gfal-sum")

    def test_condor_uses_configured_schedd_and_json(self):
        completed = mock.Mock(stdout='[{"ClusterId": 1, "JobStatus": 2}]')
        with mock.patch.object(lane.subprocess, "run", return_value=completed) as run:
            rows, error = lane.condor_ads("condor_q", "FlashV32Run isnt undefined")
        self.assertIsNone(error)
        self.assertEqual(rows[0]["ClusterId"], 1)
        argv = run.call_args.args[0]
        self.assertIn("-json", argv)
        self.assertIn("-name", argv)
        self.assertIn("condor.psge.cloud.infn.it", argv)

    def test_queue_failure_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(
                lane, "active_jobs", return_value=([], "condor_q_unavailable:denied")):
            result = lane.plan(self.settings, [{"run": 9664, "filename": "run09664.mid.gz", "rucio_status": 0}],
                               Path(directory), query_remote=True)
        self.assertFalse(result["queue_ok"])
        self.assertEqual(result["proposed_submissions"], 0)
        self.assertEqual(result["planning_blocked"], "queue_inspection_failed")

    def test_global_active_count_enforces_limit(self):
        settings = dict(self.settings, max_active=1)
        records = [{"run": 9667, "filename": "run09667.mid.gz", "rucio_status": 0}]
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(lane, "active_jobs", return_value=([{"FlashV32Run": 9000, "JobStatus": 2}], None)), \
             mock.patch.object(lane, "raw_manifest", return_value=({"url": "u", "bytes": 1, "sha256": "a" * 64, "adler32": "deadbeef"}, None)), \
             mock.patch.object(lane, "existing_product", return_value={"status": "absent"}):
            result = lane.plan(settings, records, Path(directory), query_remote=True)
        self.assertEqual(result["active_v32_jobs"], 1)
        self.assertEqual(result["runs"][0]["action"], "not_submitted_limit")

    def test_receipt_reconciliation_marks_verified(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt = root / "run09664" / "attempt"
            receipt_dir = attempt / "results" / "run09664"
            receipt_dir.mkdir(parents=True)
            receipt = {"run": 9664, "validation": "PASS", "publication_mode": "production", "publication": "PASS",
                       "published_compact": {"url": lane.output_url(self.settings, 9664), "remote_size": 12,
                                             "local_adler32": "deadbeef", "remote_adler32": "deadbeef"},
                       "local": {"compact": {"bytes": 12, "sha256": "a" * 64}}}
            (receipt_dir / "receipt.json").write_text(json.dumps(receipt))
            state = {"run": 9664, "cluster": 123, "attempt_dir": str(attempt), "phase": "submitted"}
            with mock.patch.object(lane, "condor_ads", side_effect=[([], None), ([{"JobStatus": 4, "ExitCode": 0, "ProcId": 0}], None)]):
                updated, error = lane.reconcile_state(self.settings, state, dry_run=True)
        self.assertIsNone(error)
        self.assertEqual(updated["phase"], "verified")

    def test_retry_exhaustion_is_reported(self):
        state = {"phase": "failed", "attempt_number": self.settings["max_attempts"],
                 "failed_utc": "2020-01-01T00:00:00+00:00"}
        allowed, reason = lane._retry_allowed(state, self.settings)
        self.assertFalse(allowed)
        self.assertEqual(reason, "retry_exhausted")
