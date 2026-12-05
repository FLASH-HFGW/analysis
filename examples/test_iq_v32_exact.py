from pathlib import Path
import tempfile
import unittest

import numpy as np
import uproot

from validate_iq_v32_exact import compare_branch


class ExactComparisonTest(unittest.TestCase):
    def test_basket_boundaries_can_differ_but_order_cannot(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "comparison.root"
            with uproot.recreate(path) as file:
                source = file.mktree("source", {"time": "int64"})
                source.extend({"time": np.arange(7, dtype=np.int64)})
                equal = file.mktree("equal", {"time": "int64"})
                equal.extend({"time": np.arange(3, dtype=np.int64)})
                equal.extend({"time": np.arange(3, 7, dtype=np.int64)})
                shuffled = file.mktree("shuffled", {"time": "int64"})
                shuffled.extend({"time": np.array([0, 1, 2, 4, 3, 5, 6], dtype=np.int64)})
            with uproot.open(path) as file:
                compare_branch(file["source/time"], file["equal/time"], "time")
                with self.assertRaisesRegex(ValueError, "payload differs"):
                    compare_branch(file["source/time"], file["shuffled/time"], "time")
