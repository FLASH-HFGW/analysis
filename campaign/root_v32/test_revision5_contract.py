import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import uproot

from examples.iq_burst_filter import Episodes
from examples.root_v32_config import load, validate


class Revision5ContractTest(unittest.TestCase):
    def test_config_default_and_alternative_thresholds(self):
        config, _, _ = load(Path(__file__).parents[2] / "config/root_v32_production.json")
        self.assertEqual(config["threshold"]["catalog_rms_multiples"], [5, 7, 9])
        self.assertEqual(config["threshold"]["aggregate_rms_multiples"], [3, 5, 7, 9])
        alternate = json.loads(json.dumps(config))
        alternate["threshold"]["catalog_rms_multiples"] = [3, 5, 7]
        alternate["threshold"]["aggregate_rms_multiples"] = [3, 5, 7]
        validate(alternate)

    def test_unknown_nested_field_rejected(self):
        config, _, _ = load(Path(__file__).parents[2] / "config/root_v32_production.json")
        config["matched_filter"]["ignored"] = 1
        with self.assertRaises(ValueError):
            validate(config)

    def test_aggregate_statistics_without_individual_rows(self):
        detector = Episodes(1.0, thresholds=(5, 7, 9), aggregate_thresholds=(3, 5, 7, 9))
        detector.feed(np.array([0., 4., 6., 8., 10., 0.]), 100, 0)
        rows = detector.finish()
        self.assertEqual([r[1] for r in rows], [5, 7, 9])
        aggregate = {r[1]: r for r in detector.aggregate_rows(0, 1.0)}
        self.assertEqual(set(aggregate), {3, 5, 7, 9})
        self.assertEqual(aggregate[3][2], 1)
        self.assertEqual(aggregate[9][2], 1)

    def test_revision5_derived_catalog_names_are_policy_excluded(self):
        excluded = {"tags", "threshold_coincidences", "threshold_clusters",
                    "threshold_parents", "coincidences"}
        text = Path(__file__).parents[0].joinpath("project_production_compact.py").read_text()
        for name in excluded:
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()
