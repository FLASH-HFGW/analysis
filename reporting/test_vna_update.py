"""Lightweight mocked-fit tests for the incremental coordinator."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vna_update


class IncrementalUpdateTest(unittest.TestCase):
    def make_triplet(self, directory):
        grid = np.linspace(8.7e9, 8.702e9, 2001)
        for index, (port, stamp) in enumerate((("S22", "09-00-00"), ("S21", "09-00-05"),
                                                   ("S12", "09-00-10"))):
            values = np.column_stack((grid, np.full(2001, 1 + .01 * index), np.zeros(2001)))
            np.savetxt(directory / f"{port}cav_Mode1_2026-12-16_{stamp}.txt", values)

    def fake_fit(self, mode, paths, reference):
        result = {
            "reported": {
                "f0_hz": 8.701e9, "loaded_q": 20000, "q0": 30000,
                "beta1": .001122, "beta2": .5, "q22": 0,
                "chi2_ndof": 1.2, "fit_status": "validated",
                "quality_flags": [], "formal_parameter_uncertainties": {"f0_hz": 1},
            },
            "provenance": {"test": True},
        }
        return result, {}, {}

    def test_idempotent_fit_and_temporal_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            raw = root / "raw"
            raw.mkdir()
            self.make_triplet(raw)
            cfg = type("Config", (), {
                "raw": raw, "stable_seconds": 0, "reference": root,
            })()
            con = vna_update.open_db(root / "vna.sqlite3")
            vna_update.create_schema(con)
            with patch.object(vna_update, "fit_paths", side_effect=self.fake_fit) as mocked:
                sessions, _, _, _ = vna_update.scan_raw(cfg, con)
                self.assertEqual(len(sessions), 1)
                self.assertEqual(vna_update.process_sessions(cfg, con, sessions, False)[0], 1)
                row = con.execute("SELECT completion_utc, measurement_time_status FROM sessions").fetchone()
                fit_time = con.execute("SELECT completed_utc FROM fits").fetchone()[0]
                self.assertEqual(row["completion_utc"], "2026-12-16T08:00:10+00:00")
                self.assertNotEqual(row["completion_utc"], fit_time)
                self.assertEqual(row["measurement_time_status"], "ambiguous_timezone_inferred_rome")
                self.assertEqual(mocked.call_count, 1)
                sessions, _, _, _ = vna_update.scan_raw(cfg, con)
                self.assertEqual(sessions, [])
                self.assertEqual(vna_update.process_sessions(cfg, con, sessions, False)[0], 0)
            vna_update.update_associations(con, [(680, 1797415200, 1797415300, {})])
            row = con.execute(
                "SELECT status,session_key FROM associations WHERE run=680 AND mode='TM010'"
            ).fetchone()
            self.assertEqual(row["status"], "temporal_candidate")
            self.assertIsNotNone(row["session_key"])
            con.close()


if __name__ == "__main__":
    unittest.main()
