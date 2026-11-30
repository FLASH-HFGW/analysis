"""Measure ROOT overhead for an empty BurstV32 catalog using pilot noise models."""
import argparse
from argparse import Namespace
import json
from pathlib import Path
import shutil
import time

import numpy as np
import uproot

from iq_root import load_root
from reconstruct_iq_v32 import write_extension


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "pilot", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with uproot.open(args.baseline) as baseline, uproot.open(args.pilot) as pilot:
        metadata = dict(load_root(baseline)["metadata"].attrs)
        burst = pilot["BurstV32"]
        settings = json.loads(str(burst["schema"]))
        diagnostics, models = {}, {}
        for segment, directory in burst["noise"].items(recursive=False, cycle=False):
            for mode, data in directory.items(recursive=False, cycle=False):
                provenance = json.loads(str(data["model"]))
                models[mode] = (provenance["center_hz"], provenance["decay_s"])
                kernel = data["kernel"].arrays(library="np")
                model = Namespace(psd=data["psd"]["v2_per_hz"].array(library="np"),
                                  kernel=kernel["real"]+1j*kernel["imag"],
                                  floor=provenance["psd_floor"], sigma=provenance["sigma_v"],
                                  radius=provenance["radius"])
                diagnostics[int(segment), mode] = (provenance["training_start"],
                                                    provenance["training_samples"], model)
    wall = time.perf_counter()
    with args.output.open("xb") as destination, args.baseline.open("rb") as source:
        shutil.copyfileobj(source, destination)
    profile = dict(serialization_s=0.)
    counts = write_extension(args.output, None, [], metadata,
                             np.array(settings["scale_v_per_count"]), models,
                             Namespace(**settings), ([], [], diagnostics, [], [], [], [], [], [[], []]),
                             profile)
    with uproot.open(args.output) as file:
        assert all(file["BurstV32/"+name].num_entries == 0 for name in counts)
    print(json.dumps(dict(profile, wall_s=time.perf_counter()-wall, file_bytes=args.output.stat().st_size)))


if __name__ == "__main__":
    main()
