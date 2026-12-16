#!/usr/bin/env python3
"""Verify a Revision 3 source archive and its extracted worker layout."""
import hashlib
from pathlib import Path
import re
import tarfile

REQUIRED_ENTRIES = (
    "examples/reconstruct_iq_v32_single.py",
    "examples/analyze_midas_iq_v3.py",
    "examples/iq_adaptive_stream.py",
    "examples/iq_compact_spectra.py",
    "config/root_v32_production.json",
    "campaign/root_v32/stage2_worker.py",
    "campaign/root_v32/project_production_compact.py",
    "campaign/root_v32/validate_production_compact.py",
)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_archive(path, expected_sha256, expected_commit):
    if not re.fullmatch(r"[0-9a-f]{64}", str(expected_sha256)):
        raise ValueError("invalid source bundle SHA-256")
    if not re.fullmatch(r"[0-9a-f]{40}", str(expected_commit)):
        raise ValueError("invalid full Git commit")
    actual = sha256(path)
    if actual != expected_sha256:
        raise ValueError(f"source bundle SHA-256 mismatch: expected {expected_sha256}, got {actual}")
    with tarfile.open(path, "r:gz") as archive:
        names = {member.name.rstrip("/") for member in archive.getmembers()}
    if "source" in names or any(name.startswith("source/") for name in names):
        raise ValueError("source archive contains an unexpected source/ prefix")
    missing = [name for name in REQUIRED_ENTRIES if name not in names]
    if missing:
        raise ValueError("source archive is missing: " + ", ".join(missing))
    return actual


def verify_extracted(root):
    root = Path(root)
    nested = root / "source"
    if nested.exists():
        raise ValueError("extracted source contains nested source/source")
    missing = [name for name in REQUIRED_ENTRIES if not (root / name).is_file()]
    if missing:
        raise ValueError("extracted source is missing: " + ", ".join(missing))
    return True
