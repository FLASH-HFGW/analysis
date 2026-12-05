import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from schedule import expired_held, pilot_runs, reconcile, validate_receipt


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.attempt = "a"*32
        self.directory = self.root / "5000" / self.attempt
        self.directory.mkdir(parents=True)
        self.state = dict(run=5000, attempt=self.attempt, phase="submitting")

    def test_queue_job_is_adopted_and_counts_as_staging(self):
        queue = {self.attempt: [dict(ClusterId=8, ProcId=0, JobStatus=2, FlashV32Staged=False)]}
        self.assertEqual(reconcile(self.root, self.state, queue, True), (True, True))
        self.assertEqual(self.state["cluster"], 8)
        queue[self.attempt][0]["FlashV32Staged"] = True
        self.assertEqual(reconcile(self.root, self.state, queue, True), (True, False))

    def test_disconnected_worker_keeps_identity_and_active_slot(self):
        queue = {self.attempt: [dict(ClusterId=8, ProcId=0, JobStatus=2, FlashV32Staged=True,
                                     JobDisconnectedDate=12, JobCurrentReconnectAttempt=2)]}
        self.assertEqual(reconcile(self.root, self.state, queue, True), (True, False))
        self.assertEqual(self.state["phase"], "reconnecting")
        self.assertEqual(self.state["cluster"], 8)

    def test_input_spool_hold_uses_a_slot_without_stopping_the_campaign(self):
        queue = {self.attempt: [dict(ClusterId=8, ProcId=0, JobStatus=5, HoldReasonCode=16)]}
        self.assertEqual(reconcile(self.root, self.state, queue, True), (True, True))
        self.assertEqual(self.state["phase"], "spooling")

    def test_normal_running_ad_can_omit_reconnect_value(self):
        queue = {self.attempt: [dict(ClusterId=8, ProcId=0, JobStatus=2,
                                     JobCurrentReconnectAttempt=None)]}
        self.assertEqual(reconcile(self.root, self.state, queue, True), (True, True))
        self.assertEqual(self.state["phase"], "submitted")

    def test_expired_hold_is_required_for_replacement(self):
        job = dict(JobStatus=5, HoldReasonCode=26, HoldReasonSubCode=0, VacateReasonCode=1008,
                   NumJobStarts=1, NumJobCompletions=0, LastVacateTime=120,
                   LastJobLeaseRenewal=10, JobLeaseDuration=100)
        with patch("schedule.time.time", return_value=200):
            self.assertTrue(expired_held(job))
            self.assertFalse(expired_held(dict(job, RemoteHost="starter")))
            self.assertFalse(expired_held(dict(job, LastJobLeaseRenewal=150)))
            self.assertFalse(expired_held(dict(job, NumJobCompletions=1)))
            self.assertFalse(expired_held(dict(job, JobStatus=2)))

    def test_empty_history_without_positive_rejection_is_ambiguous(self):
        with patch("schedule.ads", return_value=[]):
            self.assertEqual(reconcile(self.root, self.state, {}, True), (True, True))
        self.assertEqual(self.state["phase"], "ambiguous")

    def test_failed_query_preserves_submitting_state(self):
        with patch("schedule.ads", side_effect=subprocess.CalledProcessError(1, "condor_history")):
            with self.assertRaises(subprocess.CalledProcessError):
                reconcile(self.root, self.state, {}, True)
        self.assertEqual(self.state["phase"], "submitting")

    def test_confirmed_auth_rejection_is_recoverable(self):
        (self.directory / "submit_error.json").write_text(json.dumps(dict(
            returncode=1, stderr="", stdout="Submitting job(s)\nHellow, operator.\n"
            "Please visit: https://condor.psge.cloud.infn.it/key/test\n")))
        with patch("schedule.ads", return_value=[]):
            self.assertEqual(reconcile(self.root, self.state, {}, True), (False, False))
        self.assertEqual(self.state["phase"], "rejected")

    def test_history_completion_validates_without_resubmitting(self):
        receipt = self.directory / "results" / "receipt.json"
        receipt.parent.mkdir()
        receipt.touch()
        ad = dict(ClusterId=9, ProcId=0, JobStatus=4, ExitCode=0)
        with patch("schedule.ads", return_value=[ad]), patch("schedule.validate_receipt") as validate:
            self.assertEqual(reconcile(self.root, self.state, {}, True), (False, False))
        validate.assert_called_once()
        self.assertEqual(self.state["phase"], "validated")

    def test_compact_attempt_requires_explicit_matching_worker_policy(self):
        results = self.directory / "results"
        results.mkdir()
        (results / "result.root").write_bytes(b"test product")
        receipt = dict(run=self.state["run"], attempt=self.attempt, schema="3.1+BurstV32",
                       output=dict(bytes=12, sha256=hashlib.sha256(b"test product").hexdigest()))
        receipt_path = results / "receipt.json"
        receipt_path.write_text(json.dumps(receipt))
        self.assertEqual(validate_receipt(self.directory, self.state, False), receipt)
        (self.directory / "job.json").write_text(json.dumps(dict(waveform_policy="COMPACT")))
        with self.assertRaisesRegex(ValueError, "differs from requested COMPACT"):
            validate_receipt(self.directory, self.state, False)
        receipt["metrics"] = {"reconstruction": {"waveform_policy": "COMPACT"}}
        receipt_path.write_text(json.dumps(receipt))
        self.assertEqual(validate_receipt(self.directory, self.state, False), receipt)

    def test_pilot_covers_configuration_transition_and_endpoints(self):
        rows = [dict(run=r, configuration_sha256=str(r >= 5001)) for r in range(5000, 5206) if r != 5072]
        selection = pilot_runs(rows)
        self.assertEqual(len(selection), 8)
        self.assertTrue({5000, 5001, 5205} <= set(selection))
        self.assertNotIn(5072, selection)
