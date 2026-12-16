import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from examples.iq_burst_filter import Episodes
from examples.root_v32_config import load, validate

class Revision5ContractTest(unittest.TestCase):
    def test_config_uses_one_authoritative_threshold_list(self):
        config, _, _ = load(Path(__file__).parents[2] / "config/root_v32_production.json")
        self.assertEqual(config["threshold"]["rms_multiples"], [5, 7, 9])
        self.assertNotIn("catalog_rms_multiples", config["threshold"])
        self.assertNotIn("aggregate_rms_multiples", config["threshold"])
        for thresholds in ([3,5,7], [5,7,9], [4,6,8,10], [11]):
            alternate = json.loads(json.dumps(config))
            alternate["threshold"]["rms_multiples"] = thresholds
            validate(alternate)

    def test_unknown_nested_field_rejected(self):
        config, _, _ = load(Path(__file__).parents[2] / "config/root_v32_production.json")
        config["matched_filter"]["ignored"] = 1
        with self.assertRaises(ValueError): validate(config)

    def test_same_thresholds_drive_rows_and_aggregates(self):
        detector = Episodes(1.0, thresholds=(4, 6, 8, 10))
        detector.feed(np.array([0., 4.1, 6.1, 8.1, 10.1, 0.]), 100, 0)
        rows = detector.finish()
        self.assertEqual({r[1] for r in rows}, {4,6,8,10})
        aggregate = {r[1] for r in detector.aggregate_rows(0, 1.0)}
        self.assertEqual(aggregate, {4,6,8,10})

    def test_active_production_does_not_archive_redundant_catalogs(self):
        text = Path(__file__).parents[0].joinpath("project_production_compact.py").read_text()
        for name in ("tags", "threshold_coincidences", "threshold_clusters", "threshold_parents", "coincidences"):
            self.assertIn(name, text)
        self.assertIn("derived_catalogs=False", text)

if __name__ == "__main__": unittest.main()
