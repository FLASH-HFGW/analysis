"""Complex pole and template overlap checks."""
import unittest
from types import SimpleNamespace

import numpy as np

from study_iq_templates import complex_pole, weighted_overlaps


class TemplateTest(unittest.TestCase):
    def test_complex_pole_removes_delay_and_feedthrough(self):
        x = np.linspace(-1, 1, 601)
        width = .30
        center = 8.8e9
        z = np.exp(-2j*np.pi*x*.25)*(
            1+.3j+x*(.1-.2j)+(.5+.2j)/(1+2j*(x-.027)/width))
        fit = complex_pole(np.column_stack((center+x*1e6, z.real, z.imag)),
                           center, 300e3, .75)
        self.assertAlmostEqual(fit["center_hz"], center+27000, delta=1.)
        self.assertAlmostEqual(fit["linewidth_hz"], 300000., delta=1.)
        self.assertAlmostEqual(fit["tau_us"], 1/(np.pi*width), places=5)
        self.assertLess(fit["relative_residual"], 1e-8)

    def test_noise_weighted_overlap_is_scale_and_phase_invariant(self):
        x = np.exp(-np.arange(64)/6)
        weights = np.linspace(1.,2.,128)
        models = {k: SimpleNamespace(template=z, floor=.01) for k,z in
                  (("A",x),("B",x*(-3j)),("C",np.exp(-np.arange(64)/2)))}
        overlap = weighted_overlaps(models, weights)
        self.assertAlmostEqual(overlap["A/B"], 1.)
        self.assertAlmostEqual(overlap["A/C"], overlap["C/A"])
        self.assertLess(overlap["A/C"], .95)
