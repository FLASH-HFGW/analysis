"""Reconstruct a pinned acquisition and return validated products to the schedd."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import uproot

from inventory import bor
from resource_probe import Probe
from iq_root import load_root
from run3_storage import ENDPOINT, RAW, download_raw, gfal
from run_iq_v32_experimental import file_identity


def main():
    chirp, commit = sys.argv[1:]
    job = json.loads(Path("job.json").read_text())
    row = job["record"]
    run = row["run"]
    target = Path("results")
    raw = Path(f"run{run:05d}.mid.gz")
    uri = f"{ENDPOINT}/{RAW}/{raw.name}"
    start = time.monotonic()
    stage = "stage-in"
    probe = Probe(target)
    probe.phase(stage)
    probe.thread.start()
    try:
        # Fail before touching Tier-1 if the scheduler cannot account for this transfer.
        previous_stage = subprocess.check_output(
            [chirp, "get_job_attr", "FlashV32Staged"], text=True, timeout=30).strip().lower()
        if previous_stage != "false":
            raise ValueError("A restarted job may not stage a second copy after releasing its permit")
        checksum = gfal("sum", uri, "ADLER32").split()[-1].lower().zfill(8)
        download_raw(uri, raw)
        if raw.stat().st_size != row["input_bytes"] or bor(raw, run)[2] != row["bor_sha256"]:
            raise ValueError("Staged MIDAS size or BOR digest differs from inventory")
        subprocess.run([chirp, "set_job_attr", "FlashV32Staged", "true"], check=True, timeout=30)
        stage_seconds = time.monotonic() - start
        stage = "reconstruct"
        probe.phase(stage)
        output = Path("result.root")
        command = ["/usr/bin/python3.9", "source/examples/run_iq_v32_experimental.py", str(raw), str(output),
                   "run.json", "--expected-adler32", checksum, "--raw-url", uri,
                   "--waveform-policy", job.get("waveform_policy", "FULL"),
                   "--software-commit", commit, "--scratch-limit-gib", str(job["scratch_limit_gib"])]
        metrics = json.loads(subprocess.check_output(command, text=True))
        stage = "validate"
        probe.phase(stage)
        with uproot.open(output) as product:
            baseline = load_root(product)
            burst = product["BurstV32"]
            if int(baseline["metadata"].attrs["run_number"]) != run or not baseline["quality"].attrs["saw_eor"]:
                raise ValueError("Output identity or EOR differs from inventory")
            eor = baseline["odb/EOR/0"][:].tobytes()
            end = json.loads(eor.rstrip(b"\0"))["Runinfo"]
            from datetime import datetime
            if (int(str(end["Run number"]), 0) != run or int(str(end["Stop time binary"]), 0)
                    != int(datetime.fromisoformat(row["logbook_eor"]).timestamp())):
                raise ValueError("Output EOR disagrees with logbook")
            if any(burst[k].num_entries != n for k, n in metrics["reconstruction"]["counts"].items()):
                raise ValueError("Extension count differs from producer receipt")
            waveform_words = None
            if job["pilot"]:
                probe.phase("waveform-audit")
                from validate_iq_v32_retention import check_midas
                intervals = burst["snippets"].arrays(library="np")
                waveform_words = check_midas(raw, baseline, burst["adc"], intervals)
        probe.phase("output-checksum")
        identity = file_identity(output)
        output.rename(target / "result.root")
        (target / "receipt.json").write_text(json.dumps(dict(
            run=run, attempt=job["attempt"], commit=commit, schema="3.1+BurstV32",
            eor_sha256=hashlib.sha256(eor).hexdigest(), checked_waveform_samples=waveform_words,
            stage_seconds=stage_seconds, worker_wall_seconds=time.monotonic()-start,
            input_adler32=checksum, output=identity, metrics=metrics), indent=2))
    except BaseException:
        (target / "failed_stage").write_text(stage + "\n")
        raise
    finally:
        probe.finish()


if __name__ == "__main__":
    main()
