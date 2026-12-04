"""Small, bounded worker-side phase and cgroup telemetry."""
import json
import os
from pathlib import Path
import threading
import time


def resident_tree(pid):
    proc = Path("/proc") / str(pid)
    try:
        children = (proc / "task" / str(pid) / "children").read_text().split()
        rss = next(int(line.split()[1]) for line in (proc / "status").read_text().splitlines()
                   if line.startswith("VmRSS:"))
    except (OSError, StopIteration):
        return 0
    return rss + sum(resident_tree(int(child)) for child in children)


def scratch_bytes(root):
    total = 0
    for directory, _, files in os.walk(root):
        for name in files:
            try:
                total += (Path(directory) / name).lstat().st_blocks * 512
            except FileNotFoundError:
                pass
    return total


def memory_cgroup():
    for line in Path("/proc/self/cgroup").read_text().splitlines():
        if line.startswith("0::"):
            group = Path("/sys/fs/cgroup") / line[3:].lstrip("/")
            data = {}
            for name in ("memory.current", "memory.peak", "memory.max", "memory.events"):
                try:
                    data[name] = (group / name).read_text().strip()
                except OSError:
                    pass
            return data
    return {}


class Probe:
    def __init__(self, directory):
        self.path = directory / "resources.json"
        self.marker = Path("processing_phase").resolve()
        os.environ["FLASH_V32_PHASE_FILE"] = str(self.marker)
        self.phases = {}
        self.stop = threading.Event()
        self.start = time.monotonic()
        self.initial_cgroup = memory_cgroup()
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def phase(self, name):
        self.marker.write_text(name)

    def sample(self):
        previous_time = self.start
        while not self.stop.is_set():
            now = time.monotonic()
            name = self.marker.read_text().strip() or "phase-transition"
            row = self.phases.setdefault(name, dict(sampled_seconds=0., rss_tree_kib=0, scratch_bytes=0))
            row["sampled_seconds"] += now - previous_time
            row["rss_tree_kib"] = max(row["rss_tree_kib"], resident_tree(os.getpid()))
            row["scratch_bytes"] = max(row["scratch_bytes"], scratch_bytes(Path.cwd()))
            previous_time = now
            payload = dict(sample_interval_seconds=2, phases=self.phases, cgroup_initial=self.initial_cgroup,
                           cgroup_latest=memory_cgroup(), elapsed_seconds=now-self.start)
            pending = self.path.with_suffix(".tmp")
            pending.write_text(json.dumps(payload, indent=2))
            pending.replace(self.path)
            self.stop.wait(2)

    def finish(self):
        self.stop.set()
        self.thread.join()
