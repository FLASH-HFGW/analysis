import unittest
from types import SimpleNamespace

import numpy as np

from adaptive import configuration, fit


class MeasuredPeakTests(unittest.TestCase):
    def test_seed_and_window_translate_with_resonance(self):
        grid = np.linspace(8.7e9, 8.702e9, 2001)
        for offset in (-350_000, 430_000):
            resonance = grid[1000] + offset
            profile = (1 + ((grid-resonance)/50_000)**2)**-.5
            config = configuration(grid, {"S12": profile*3, "S21": profile*.8})
            self.assertEqual(config["seed_hz"], resonance)
            self.assertTrue(98_000 <= config["linewidth_hz"] <= 104_000)
            for lower, upper in config["windows_hz"]:
                self.assertLess(lower, resonance)
                self.assertGreater(upper, resonance)

    def test_edge_peak_is_insufficient(self):
        grid = np.arange(2001.) * 1000 + 8.7e9
        profile = (1 + ((grid-grid[0])/50_000)**2)**-.5
        with self.assertRaisesRegex(ValueError, "half-power"):
            configuration(grid, {"S12": profile, "S21": profile})

    def test_shifted_physical_model_recovers_frequency_and_loaded_q(self):
        try:
            from FitFunctions import modS12, modS21, modS22
            from mainFit import PARAMETER_NAMES
        except ModuleNotFoundError as error:
            if error.name not in ("FitFunctions", "mainFit"):
                raise
            self.skipTest("Add the pinned frontend-source to PYTHONPATH")
        grid = np.linspace(8.7e9, 8.702e9, 2001)
        parameters = [.002, grid[1430], 55_000, .09, 1.4, 2., .9, .06]
        data = {port: np.column_stack((grid, model(grid, parameters), np.zeros_like(grid)))
                for port, model in (("S12", modS12), ("S21", modS21), ("S22", modS22))}
        r = fit(SimpleNamespace(names=PARAMETER_NAMES), "TM011", data)
        self.assertEqual(r["status"], "validated")
        values = r["selected"]["values"]
        self.assertAlmostEqual(values["f0"], parameters[1], delta=30)
        self.assertAlmostEqual(values["Q_loaded"], parameters[2] / (1 + parameters[3] + parameters[4]),
                               delta=20)
        self.assertEqual(values["beta1"], .071)
