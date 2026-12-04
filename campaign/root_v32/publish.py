"""Publish verified experimental products under unique attempt directories."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import time

from schedule import atomic, read, validate_receipt


MOUNT = Path("/home/mazzitel/flash-data")
DESTINATION = MOUNT / "analysis/users/mazzitel/experimental/root-v32/run05000-05205"


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            checksum.update(block)
    return checksum.hexdigest()


def publish(directory, state, pilot):
    run, attempt = state["run"], state["attempt"]
    receipt = validate_receipt(directory, state, pilot)
    target = DESTINATION / f"run{run:05d}" / attempt
    target.mkdir(parents=True, exist_ok=True)
    remote = target / f"run{run:05d}_iq_v3.2.root"
    local = directory / "results/result.root"
    if not remote.exists():
        with local.open("rb") as source, remote.open("xb") as destination:
            shutil.copyfileobj(source, destination, 8 << 20)
    if remote.stat().st_size != receipt["output"]["bytes"] or digest(remote) != receipt["output"]["sha256"]:
        raise ValueError(f"Archive copy failed verification at {remote}. Preserved for inspection.")
    publication = dict(run=run, attempt=attempt, remote_path=str(remote), output=receipt["output"],
                       worker_receipt=receipt)
    marker = target / "publication.json"
    if marker.is_file():
        if read(marker) != publication:
            raise ValueError(f"Existing archive receipt disagrees at {target}")
    else:
        with marker.open("x") as stream:
            json.dump(publication, stream, indent=2)
            stream.write("\n")
        if read(marker) != publication:
            raise ValueError(f"Archive receipt verification failed at {target}")
    atomic(directory / "publication.json", publication)


def scheduler_active(runtime):
    with (runtime / ".campaign.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--wait", action="store_true", help="Follow this finite campaign while its scheduler runs")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("Publication limit must be positive")
    if not MOUNT.is_mount() or not DESTINATION.is_dir():
        parser.error("The isolated archive namespace must be available")
    pilots = set(read(args.runtime / "pilot_runs.json"))
    with (args.runtime / ".publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            pending = []
            for state_path in sorted(args.runtime.glob("*/state.json")):
                state = read(state_path)
                directory = state_path.parent / state["attempt"]
                if state["phase"] == "validated" and not (directory / "publication.json").is_file():
                    pending.append((state, directory))
            for state, directory in pending[:args.limit]:
                start = time.monotonic()
                publish(directory, state, state["run"] in pilots)
                print(f"Archived run {state['run']} in {time.monotonic()-start:.1f} s", flush=True)
            if not args.wait or (not pending and not scheduler_active(args.runtime)):
                return
            time.sleep(20)


if __name__ == "__main__":
    main()
