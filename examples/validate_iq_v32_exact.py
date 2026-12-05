"""Compare native datasets and the complete ordered BurstV32 schema and payload."""
import argparse
import json
from pathlib import Path

import uproot

from iq_root import assert_equal_datasets, load_root


def compare(reference, candidate, chunk=131072):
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
                if str(x) != str(y):
                    raise ValueError(f"BurstV32 metadata differs at {path}")
                metadata.append(path)
                continue
            if kind != "TTree":
                raise ValueError(f"Unexpected object at {path}: {kind}")
            if (x.num_entries != y.num_entries or x.keys() != y.keys()
                    or x.typenames() != y.typenames()):
                raise ValueError(f"BurstV32 table schema or length differs at {path}")
            fields = x.keys()
            for start in range(0, x.num_entries, chunk):
                end = min(start+chunk, x.num_entries)
                options = dict(entry_start=start, entry_stop=end, library="np", array_cache=None)
                old_chunk, new_chunk = x.arrays(fields, **options), y.arrays(fields, **options)
                for field in fields:
                    old_values, new_values = old_chunk[field], new_chunk[field]
                    if old_values.dtype != new_values.dtype or old_values.tobytes() != new_values.tobytes():
                        raise ValueError(f"BurstV32 payload differs at {path}/{field}, rows {start}:{end}")
            entries[path] = x.num_entries
            branches += len(fields)
    return dict(native_datasets_equal=native, extension_branches_equal=branches,
                extension_metadata_equal=metadata, ordered_entries_equal=entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.reference, args.candidate), indent=2))


if __name__ == "__main__":
    main()
