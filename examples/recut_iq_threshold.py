"""Read-only peak recut of detected 3 RMS episodes; exact intervals cannot be recut."""
import argparse
import json
from pathlib import Path

import numpy as np

from iq_burst_filter import MODES
from iq_root import load_root


def recut(rows, rms, multiple):
    """Return original row IDs whose 3 RMS episode peak strictly exceeds multiple."""
    if not np.isfinite(multiple) or multiple <= 3:
        raise ValueError("peak recut requires a finite threshold above 3 RMS")
    return np.flatnonzero((rows["rms_multiple"] == 3) &
                          (rows["peak_v"] > multiple*np.asarray(rms)[rows["mode"]]))


def main():
    import uproot

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("multiple", type=float)
    args = p.parse_args()
    with uproot.open(args.source) as file:
        root = load_root(file)
        rms = [root["statistics/"+mode].attrs["ac_rms_V"] for mode in MODES]
        rows = file["BurstV32/threshold"].arrays(["mode", "rms_multiple", "peak", "peak_v", "snippet"],
                                                library="np")
        try:
            ids = recut(rows, rms, args.multiple)
        except ValueError as exc:
            p.error(str(exc))
        print(json.dumps(dict(semantics="peak recut of original 3 RMS episodes, no new intervals",
                              multiple=args.multiple, source=str(args.source),
                              candidates=[dict(candidate=int(i), mode=MODES[rows["mode"][i]],
                                               peak=int(rows["peak"][i]), peak_v=float(rows["peak_v"][i]),
                                               snippet=int(rows["snippet"][i])) for i in ids]), indent=2))


if __name__ == "__main__":
    main()
