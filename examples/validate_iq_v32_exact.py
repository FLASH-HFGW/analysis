"""Compare native datasets and the complete ordered BurstV32 schema and payload."""
import argparse
import json
from pathlib import Path

import uproot

from iq_root import assert_equal_datasets, load_root


def compare_branch(old, new, path):
    def baskets(branch):
        for index in range(branch.num_baskets):
            values = branch.basket(index).array(library="np")
            if len(values):
                yield values

    before, after = baskets(old), baskets(new)
    left, right = next(before, None), next(after, None)
    matched = 0
    while left is not None and right is not None:
        count = min(len(left), len(right))
        if left.dtype != right.dtype or left[:count].tobytes() != right[:count].tobytes():
            raise ValueError(f"BurstV32 payload differs at {path}, rows {matched}:{matched+count}")
        matched += count
        left = next(before, None) if len(left) == count else left[count:]
        right = next(after, None) if len(right) == count else right[count:]
    if left is not None or right is not None or matched != old.num_entries:
        raise ValueError(f"BurstV32 basket entries differ at {path}")


def compare(reference, candidate, *, allow_scratch_peak_change=False):
    with uproot.open(reference) as before, uproot.open(candidate) as after:
        for file in (before, after):
            if json.loads(str(file["__iq_schema__"]))["product_schema"] != "3.1":
                raise ValueError("Expected the native v3.1 schema")
        old, new = load_root(before), load_root(after)
        names = {path for path, obj in old.objects.items() if "dtype" in obj}
        if names != {path for path, obj in new.objects.items() if "dtype" in obj}:
            raise ValueError("Native dataset inventory differs")
        native = assert_equal_datasets(old, new, sorted(names))
        a, b = before["BurstV32"], after["BurstV32"]
        classes = a.classnames(cycle=False)
        if classes != b.classnames(cycle=False):
            raise ValueError("BurstV32 key inventory or ROOT types differ")
        entries, branches, metadata = {}, 0, []
        for path, kind in sorted(classes.items()):
            if kind == "TDirectory":
                continue
            x, y = a[path], b[path]
            if kind == "TObjString":
                before_text, after_text = str(x), str(y)
                if allow_scratch_peak_change and path == "reconstruction":
                    before_doc, after_doc = json.loads(before_text), json.loads(after_text)
                    before_doc.pop("adc_scratch_peak")
                    after_doc.pop("adc_scratch_peak")
                    identical = before_doc == after_doc
                else:
                    identical = before_text == after_text
                if not identical:
                    raise ValueError(f"BurstV32 metadata differs at {path}")
                metadata.append(path)
                continue
            if kind != "TTree":
                raise ValueError(f"Unexpected object at {path}: {kind}")
            if (x.num_entries != y.num_entries or x.keys() != y.keys()
                    or x.typenames() != y.typenames()):
                raise ValueError(f"BurstV32 table schema or length differs at {path}")
            fields = x.keys()
            for field in fields:
                compare_branch(x[field], y[field], f"{path}/{field}")
            entries[path] = x.num_entries
            branches += len(fields)
    return dict(native_datasets_equal=native, extension_branches_equal=branches,
                extension_metadata_equal=metadata, ordered_entries_equal=entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--allow-scratch-peak-change", action="store_true",
                        help="Allow the recorded ADC scratch peak to differ from a repacked reference")
    args = parser.parse_args()
    print(json.dumps(compare(args.reference, args.candidate,
                             allow_scratch_peak_change=args.allow_scratch_peak_change), indent=2))


if __name__ == "__main__":
    main()
