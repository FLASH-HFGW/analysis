import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import uproot

from reconstruct_iq_v32_single import _write_r3_provenance


class Revision3FinalizationTest(unittest.TestCase):
    def make_root(self, directory):
        path = Path(directory) / "candidate.root"
        with uproot.recreate(path) as root:
            burst = root.mkdir("BurstV32")
            tree = burst.mktree("threshold", {"x": "i8"})
            tree.extend({"x": [1]})
        return path

    def test_complete_provenance_finalization_reopens_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.make_root(directory)
            supplied = '{"revision":3}'
            resolved = {"spectra": {"mean_bin_hz": 10}, "revision": 3}
            digest = hashlib.sha256(supplied.encode()).hexdigest()
            with uproot.update(path) as result:
                burst = result["BurstV32"]
                _write_r3_provenance(burst, supplied, resolved, digest, 50003, 60000)
            with uproot.open(path) as result:
                burst = result["BurstV32"]
                self.assertEqual(str(burst["config_input_json"]), supplied)
                self.assertEqual(json.loads(str(burst["config_resolved_json"])), resolved)
                self.assertEqual(str(burst["config_sha256"]), digest)
                vna = json.loads(str(burst["vna_diagnostics"]))
                self.assertEqual(vna["run"], 50003)
                self.assertEqual(vna["status"], "not_applicable")
                self.assertEqual(burst["threshold"].arrays(library="np")["x"].tolist(), [1])

    def test_premature_directory_handle_closure_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.make_root(directory)
            with uproot.update(path) as result:
                closed_later = result["BurstV32"]
            with self.assertRaisesRegex(ValueError, "closed file"):
                closed_later["not_allowed"] = "must fail"

    def test_failure_preserves_diagnostics_and_exposes_no_final_output(self):
        with tempfile.TemporaryDirectory() as directory:
            staging = Path(directory)
            path = self.make_root(staging)
            final = staging / "final.root"
            diagnostic = staging / "reconstruction.stderr"
            diagnostic.write_text("synthetic finalization failure\n")
            try:
                with uproot.open(path) as result:
                    if result["BurstV32/threshold"].num_entries != 2:
                        raise ValueError("extension serialization row-count mismatch")
                    with uproot.update(path) as writable:
                        _write_r3_provenance(writable["BurstV32"], "unused", {}, "unused", 50003, 60000)
            except ValueError:
                pass
            else:
                self.fail("synthetic finalization failure did not occur")
            self.assertTrue(diagnostic.exists())
            self.assertFalse(final.exists())
            with uproot.open(path) as result:
                self.assertNotIn("config_input_json", result["BurstV32"].keys())


if __name__ == "__main__":
    unittest.main()
