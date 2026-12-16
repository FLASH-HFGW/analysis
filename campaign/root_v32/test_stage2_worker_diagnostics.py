import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("stage2_worker", ROOT / "stage2_worker.py")
worker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(worker)


class Stage2WorkerDiagnosticsTest(unittest.TestCase):
    def test_worker_validation_command_has_no_bare_official_flag(self):
        import stage2_worker
        source = stage2_worker.Path("native.root")
        compact = stage2_worker.Path("compact.root")
        command = stage2_worker.validation_command(source, compact, 1)
        self.assertEqual(command[-2:], ["--run", "1"])
        self.assertNotIn("--official", command)

    def test_publication_receipt_uses_supported_remote_metadata(self):
        import stage2_worker
        local = {"bytes": 123, "sha256": "local-digest"}
        remote = {"remote_size": 123, "local_adler32": "abc", "remote_adler32": "abc"}
        receipt = stage2_worker.verify_compact_publication("gfal://example/compact.root", local, remote)
        self.assertEqual(receipt["local_sha256"], "local-digest")
        self.assertEqual(receipt["checksum_type"], "ADLER32")
        self.assertNotIn("remote_sha256", receipt)
        with self.assertRaises(ValueError):
            stage2_worker.verify_compact_publication("gfal://example/compact.root", local, {"remote_size": 124})

    def test_validation_only_mode_does_not_request_publication(self):
        self.assertEqual(worker.get_publication_mode({"publication_mode": "validation_only"}), "validation_only")
        self.assertEqual(worker.get_publication_mode({}), "production")
        with self.assertRaises(ValueError):
            worker.get_publication_mode({"publication_mode": "unknown"})

    @unittest.skipUnless(Path("/usr/bin/time").exists(), "worker time utility is unavailable in this environment")
    def test_failed_phase_preserves_separate_logs_and_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnostics = Path(tmp) / "results" / "run06753"
            diagnostics.mkdir(parents=True)
            command = [sys.executable, "-c", "import sys; print('stdout-marker'); print('stderr-marker', file=sys.stderr); sys.exit(7)"]
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                worker.timed(command, diagnostics, "native")
            self.assertEqual(raised.exception.returncode, 7)
            self.assertIn("stdout-marker", (diagnostics / "native.stdout.log").read_text())
            self.assertIn("stderr-marker", (diagnostics / "native.stderr.log").read_text())
            result = json.loads((diagnostics / "native.result.json").read_text())
            self.assertEqual(result["exit_code"], 7)
            self.assertIsInstance(result["max_rss_kib"], int)

    def test_failure_stage_is_explicit_and_per_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnostics = Path(tmp) / "results" / "run06890"
            worker.record_failure(diagnostics, "native_reconstruction", RuntimeError("candidate spool limit"))
            self.assertEqual((diagnostics / "failure_stage").read_text(), "native_reconstruction\n")
            payload = json.loads((diagnostics / "failure.json").read_text())
            self.assertEqual(payload["stage"], "native_reconstruction")
            self.assertEqual(payload["message"], "candidate spool limit")


if __name__ == "__main__":
    unittest.main()
