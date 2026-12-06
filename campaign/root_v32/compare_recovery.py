"""Verify recovered native datasets against the same-acquisition official ROOT."""
import json
from pathlib import Path
import sys

import uproot

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples"))
from iq_root import assert_equal_datasets, load_root


def compare(candidate, run, *, reference=None):
    reference = reference or Path("/home/mazzitel/flash-data/analysis/autoreco/Run3") / f"run{run:05d}_iq_v3.1.root"
    with uproot.open(reference) as before, uproot.open(candidate) as after:
        for file in (before, after):
            if json.loads(str(file["__iq_schema__"]))["product_schema"] != "3.1":
                raise ValueError("Expected the native v3.1 schema")
        old, new = load_root(before), load_root(after)
        for key in ("run_number", "source_size_bytes", "fs_hz", "iq_convention", "pairs_json"):
            if old["metadata"].attrs[key] != new["metadata"].attrs[key]:
                raise ValueError(f"Native acquisition metadata differs at {key}")
        if int(old["metadata"].attrs["run_number"]) != run:
            raise ValueError("Wrong official ROOT run")
        old_names = {name for name, metadata in old.objects.items() if "dtype" in metadata}
        new_names = {name for name, metadata in new.objects.items() if "dtype" in metadata}
        if old_names != new_names:
            raise ValueError(f"Native dataset inventory differs: {sorted(old_names ^ new_names)}")
        count = assert_equal_datasets(old, new, sorted(old_names))
    return dict(reference=str(reference), datasets_equal=count)
