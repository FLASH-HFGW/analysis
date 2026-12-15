import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import uproot

ROOT = Path(os.environ.get("R3_REPO_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / "examples"))
from inspect_root_v32 import NATIVE_ANOMALIES, metadata_audit, rebin_density, report  # noqa: E402


class InspectRootV32Test(unittest.TestCase):
    def make_root(self, path):
        with uproot.recreate(path) as root:
            burst = root.mkdir("BurstV32")
            burst["schema"] = json.dumps({"policy": "test", "fs_hz": 100.0})
            burst["policy"] = json.dumps({"policy": "test"})
            tree = burst.mktree("threshold", {"rms_multiple": np.dtype("i1"), "snippet": np.dtype("i8")})
            tree.extend({"rms_multiple": np.array([3, 5, 7], dtype=np.int8),
                         "snippet": np.array([0, 1, 2], dtype=np.int64)})

    def test_inventory_only_is_read_only_and_reports_actual_objects(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "small.root"
            output = Path(directory) / "report"
            self.make_root(path)
            summary = report(path, output, ["TM010"], inventory_only=True)
            self.assertEqual(summary["bytes"], path.stat().st_size)
            self.assertIn("BurstV32/threshold", summary["inventory"])
            self.assertEqual(summary["modes"], {})
            self.assertTrue((output / "report.html").is_file())
            self.assertTrue((output / "inventory.json").is_file())

    def test_stage2_anomaly_contract_names_all_six_trees(self):
        self.assertEqual(len(NATIVE_ANOMALIES), 6)
        self.assertTrue(all("Anomalies/" in name for name in NATIVE_ANOMALIES))

    def test_psd_rebin_is_nonzero_and_power_conserving(self):
        freq = -50.0 + 10.0 * np.arange(11)
        density = np.array([1.0, 0.0, 2.0, 3.0, 0.5, 0.0, 4.0, 1.0, 0.0, 2.0, 1.0])
        rebinned_freq, rebinned = rebin_density(freq, density, target_hz=22.0)
        self.assertEqual(len(rebinned_freq), 5)
        self.assertTrue(np.any(rebinned > 0))
        self.assertAlmostEqual(np.sum(density) * 10.0, np.sum(rebinned) * 22.0, places=12)

    def test_metadata_audit_recovers_bor_eor_and_handles_missing_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.root"
            with uproot.recreate(path) as root:
                odb = root.mkdir("ODB")
                bor = odb.mkdir("BOR")
                eor = odb.mkdir("EOR")
                bor_json = json.dumps({"Runinfo": {"Start time": "BOR", "Start time binary": "0x10",
                                                    "Stop time binary": "0x0"}}).encode()
                eor_json = json.dumps({"Runinfo": {"Start time": "BOR", "Start time binary": "0x10",
                                                    "Stop time": "EOR", "Stop time binary": "0x20"}}).encode()
                bor["0"] = {"value": np.frombuffer(bor_json, dtype=np.uint8)}
                eor["0"] = {"value": np.frombuffer(eor_json, dtype=np.uint8)}
                calibration = root.mkdir("Calibration")
                calibration["Attributes"] = json.dumps({
                    "odb_fields_json": json.dumps({"BOR": {"/Equipment/LocalOscill/Variables/freq RS": 10.0}}),
                    "nominal_coordinates_json": json.dumps({"modes": {}}),
                })
            rows = metadata_audit(uproot.open(path))
            values = {(row["parameter"], row["status"]): row["value"] for row in rows}
            self.assertEqual(values[("run_start_unix", "verified")], 16)
            self.assertEqual(values[("run_end_unix_eor", "verified")], 32)
            self.assertEqual(values[("RF/LO primary frequency (BOR)", "verified")], 10.0)
            self.assertFalse(any("resonance frequency" in row["parameter"] for row in rows))



if __name__ == "__main__":
    unittest.main()
