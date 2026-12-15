#!/usr/bin/env python3
"""Failing dependency preflight for one selected CVMFS VNA environment."""
import importlib, os, sys

REQUIRED = {"numpy": "2.0.2", "iminuit": "2.33.0", "matplotlib": None,
            "uproot": None, "gspread": None, "pptx": "1.0.2"}
OPTIONAL = {}
print("interpreter:", sys.executable, sys.version.split()[0])
print("repository:", os.environ.get("VNA_CVMFS_REPOSITORY", "<unset>"))
print("PYTHONPATH:", os.environ.get("PYTHONPATH", "<unset>"))
failed = False
for name, required in {**REQUIRED, **OPTIONAL}.items():
    try:
        module = importlib.import_module(name)
        version = getattr(module, "__version__", "<no __version__>")
        print(f"{name}: {version} [{module.__file__}]")
        if required and version != required:
            print(f"ERROR {name}: required {required}, detected {version}", file=sys.stderr); failed = True
    except Exception as error:
        print(f"{name}: MISSING ({'required' if name in REQUIRED else 'optional'}): {error}", file=sys.stderr)
        if name in REQUIRED: failed = True
if sys.version_info[:2] != (3, 9):
    print("ERROR Python 3.9 is required", file=sys.stderr); failed = True
if failed:
    print("VNA preflight FAILED; no temporary or user-local fallback is allowed.", file=sys.stderr); raise SystemExit(1)
print("VNA preflight OK")
