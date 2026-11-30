"""Local-only ROOT v3.1 conversion and comparison for the v3.2 benchmark."""
import argparse
import json
from pathlib import Path
import resource
import time

import h5py
import uproot

from iq_root import assert_equal_datasets, convert, load_root, validate_roundtrip


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("hdf", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--canonical", type=Path)
    args = parser.parse_args()
    wall, cpu = time.perf_counter(), time.process_time()
    if args.canonical:
        # Carry archived reference coordinates for external files into the local replay.
        with uproot.open(args.canonical) as file, h5py.File(args.hdf, "r+") as hdf:
            canonical = load_root(file)
            for attr in ("external_references_json", "external_reference_policy"):
                hdf["calibration"].attrs[attr] = canonical["calibration"].attrs[attr]
            provenance = hdf.require_group("provenance")
            provenance.attrs.update(raw_url=canonical["provenance"].attrs["raw_url"],
                                    raw_size=hdf["metadata"].attrs["source_size_bytes"],
                                    root_schema_version="3.1",
                                    software_commit=hdf["metadata"].attrs["software_commit"])
    convert(args.hdf, args.output, "zstd", native=True)
    serialization = time.perf_counter()-wall
    started = time.perf_counter()
    count = validate_roundtrip(args.hdf, args.output)
    if args.canonical:
        with uproot.open(args.canonical) as old, uproot.open(args.output) as replay:
            left, right = load_root(old), load_root(replay)
            names = {name for name, doc in left.objects.items() if "dtype" in doc}
            if names != {name for name, doc in right.objects.items() if "dtype" in doc}:
                raise ValueError("baseline scientific dataset inventory changed")
            assert_equal_datasets(left, right, sorted(names))
    print(json.dumps(dict(serialization_s=serialization, validation_s=time.perf_counter()-started,
                          wall_s=time.perf_counter()-wall, cpu_s=time.process_time()-cpu,
                          rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          datasets_equal=count, file_bytes=args.output.stat().st_size), indent=2))


if __name__ == "__main__":
    main()
