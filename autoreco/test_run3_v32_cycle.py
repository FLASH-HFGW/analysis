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

    def test_archive_manifest_preserves_exact_checksums(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory) / "run09664.mid.gz"; raw.write_bytes(b"archive bytes")
            with mock.patch.object(lane, "archive_raw_path", return_value=raw):
                manifest, error = lane.raw_manifest(self.settings, 9664, Path(directory))
            self.assertIsNone(error)
            self.assertEqual(manifest["bytes"], len(b"archive bytes"))
            self.assertEqual(len(manifest["sha256"]), 64)
            self.assertEqual(len(manifest["adler32"]), 8)

    def test_missing_archive_blocks_without_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "absent.mid.gz"
            with mock.patch.object(lane, "archive_raw_path", return_value=missing):
                manifest, error = lane.raw_manifest(self.settings, 9664, Path(directory))
        self.assertIsNone(manifest)
        self.assertEqual(error, "raw_missing_from_archive")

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
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory) / "run09664.mid.gz"
            raw.write_bytes(b"deterministic raw")
            with mock.patch.object(lane, "archive_raw_path", return_value=raw):
                manifest, error = lane.raw_manifest(self.settings, 9664, Path(directory), write_cache=True)
            self.assertIsNone(error)
            self.assertEqual(set(manifest), {"url", "bytes", "sha256", "adler32"})
            self.assertNotIn("checksum_source", manifest)
            self.assertTrue((Path(directory) / self.settings["archive"]["identity_cache"]).is_file())
            self.assertEqual(lane.scheduler_provenance(self.settings)["checksum_source"], "GFAL remote gfal-sum")

    def test_archive_mount_allows_rw_but_forbids_direct_writes(self):
        completed = mock.Mock(stdout="rw,nosuid,nodev\n")
        with mock.patch.object(lane.subprocess, "run", return_value=completed):
            info = lane.verify_archive_mount(self.settings)
        self.assertFalse(info["read_only"])
        self.assertTrue(info["direct_writes_forbidden"])

    def test_runtime_cannot_be_under_archive_mount(self):
        with self.assertRaises(RuntimeError):
            lane.assert_runtime_is_local(self.settings, "/home/mazzitel/flash-data/runtime")


    def test_logbook_reconciliation_updates_only_v32_fields_and_is_idempotent(self):
        class Worksheet:
            def row_values(self, row):
                return ["filename", "reco_done", "reco_version", "reco_output_path",
                        "reco_v32_done", "reco_v32_version", "reco_v32_output_path"]
        worksheet = Worksheet()
        record = {"filename": "run09667.mid.gz", "reco_done": 1, "reco_version": "3.1",
                  "reco_output_path": "v31", "reco_v32_done": "", "reco_v32_version": "",
                  "reco_v32_output_path": ""}
        result = {"runs": [{"run": 9667, "filename": record["filename"],
                            "v32_destination": lane.output_url(self.settings, 9667),
                            "state": {"phase": "verified", "receipt": "/tmp/receipt.json"}}]}
        with mock.patch.object(lane, "open_google_sheet", return_value=worksheet), \
             mock.patch.object(lane, "ensure_column", return_value=worksheet.row_values(1)), \
             mock.patch.object(lane, "build_sheet_index", return_value={record["filename"]: {"row": 2, "record": record}}), \
             mock.patch.object(lane, "update_fields") as update, \
             mock.patch.object(lane, "notify_recovery"):
            first = lane.reconcile_logbook(self.settings, result)
            self.assertEqual(first["updated"], 1)
            fields = set(update.call_args.args[3])
            self.assertEqual(fields, {"reco_v32_done", "reco_v32_version", "reco_v32_output_path"})
            record.update({"reco_v32_done": 1, "reco_v32_version": "3.2",
                           "reco_v32_output_path": result["runs"][0]["v32_destination"]})
            second = lane.reconcile_logbook(self.settings, result)
        self.assertEqual(second["skipped"], 1)
        self.assertEqual(update.call_count, 1)

    def test_logbook_reconciliation_skips_unpublished_state(self):
        with mock.patch.object(lane, "open_google_sheet") as opened:
            result = lane.reconcile_logbook(self.settings, {"runs": [{"state": {"phase": "submitted"}}]})
        self.assertEqual(result["updated"], 0)
        opened.assert_not_called()

    def test_dry_run_reconciliation_never_opens_sheet(self):
        with mock.patch.object(lane, "open_google_sheet") as opened:
            result = lane.reconcile_logbook(self.settings, {"runs": []}, dry_run=True)
        self.assertEqual(result["updated"], 0)
        opened.assert_not_called()

    def test_raw_identity_cache_avoids_rehashing(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory) / "run09664.mid.gz"; raw.write_bytes(b"cache me")
            cache = Path(directory) / "cache.json"
            first = lane._cached_raw_identity(raw, cache, write_cache=True)
            with mock.patch.object(lane, "_stream_identity", side_effect=AssertionError("rehash")):
                second = lane._cached_raw_identity(raw, cache, write_cache=True)
            self.assertEqual(first["sha256"], second["sha256"])


    def test_raw_hashing_is_deferred_when_no_submission_slot_exists(self):
        settings = dict(self.settings, max_active=1)
        records = [{"run": 9667, "filename": "run09667.mid.gz", "rucio_status": 0}]
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(lane, "active_jobs", return_value=([{"FlashV32Run": 9000, "JobStatus": 2}], None)), \
             mock.patch.object(lane, "existing_product", return_value={"status": "absent"}), \
             mock.patch.object(lane, "raw_manifest", side_effect=AssertionError("RAW hashed despite no slot")):
            result = lane.plan(settings, records, Path(directory), query_remote=True)
        self.assertEqual(result["runs"][0]["action"], "not_submitted_limit")

    def test_condor_query_uses_configured_timeout(self):
        completed = mock.Mock(stdout="[]")
        with mock.patch.object(lane.subprocess, "run", return_value=completed) as run:
            rows, error = lane.condor_ads("condor_q", "true", timeout=7)
        self.assertIsNone(error)
        self.assertEqual(rows, [])
        self.assertEqual(run.call_args.kwargs["timeout"], 7.0)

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

    def test_completed_job_still_in_queue_reconciles_receipt_without_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); attempt = root / "attempt"; receipt_dir = attempt / "results" / "run09664"; receipt_dir.mkdir(parents=True)
            receipt = {"run": 9664, "validation": "PASS", "publication_mode": "production", "publication": "PASS",
                       "published_compact": {"url": lane.output_url(self.settings, 9664), "remote_size": 12, "local_adler32": "deadbeef", "remote_adler32": "deadbeef"},
                       "local": {"compact": {"bytes": 12, "sha256": "a" * 64}}}
            (receipt_dir / "receipt.json").write_text(json.dumps(receipt))
            state = {"run": 9664, "cluster": 456, "attempt_dir": str(attempt), "phase": "submitted"}
            with mock.patch.object(lane, "condor_ads", return_value=([{"JobStatus": 4, "ExitCode": 0}], None)):
                updated, error = lane.reconcile_state(self.settings, state, dry_run=True)
        self.assertIsNone(error); self.assertEqual(updated["phase"], "verified")

    def test_retry_exhaustion_is_reported(self):
        state = {"phase": "failed", "attempt_number": self.settings["max_attempts"],
                 "failed_utc": "2020-01-01T00:00:00+00:00"}
        allowed, reason = lane._retry_allowed(state, self.settings)
        self.assertFalse(allowed)
        self.assertEqual(reason, "retry_exhausted")
