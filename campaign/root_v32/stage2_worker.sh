#!/bin/bash
set -euo pipefail
mkdir -p results
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
JOB_JSON="$1"
EXPECTED_SOURCE_SHA=$(/usr/bin/python3.9 - "$JOB_JSON" <<'PY'
import json
import re
import sys
value = json.load(open(sys.argv[1], encoding="utf-8"))
digest = value.get("source_bundle_sha256")
commit = value.get("git_commit")
if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
    raise SystemExit("invalid or missing source_bundle_sha256 in job manifest")
if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
    raise SystemExit("invalid or missing full git_commit in job manifest")
print(digest)
PY
)
RUN_CONFIG_SHA=$(/usr/bin/python3.9 - "$JOB_JSON" <<'PYCFG0'
import json, sys
job=json.load(open(sys.argv[1], encoding="utf-8"))
print(job.get("run_config_sha256", ""))
PYCFG0
)
[[ -f run-config.json ]] || { echo "transferred run-config.json is missing" >&2; exit 1; }
ACTUAL_CONFIG_SHA=$(/usr/bin/python3.9 - run-config.json <<'PYCFG1'
import json, hashlib, sys
c=json.load(open(sys.argv[1], encoding="utf-8"))
raw=json.dumps(c, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
print(hashlib.sha256(raw).hexdigest())
PYCFG1
)
[[ "$ACTUAL_CONFIG_SHA" == "$RUN_CONFIG_SHA" ]] || { echo "run configuration SHA-256 mismatch: expected $RUN_CONFIG_SHA, got $ACTUAL_CONFIG_SHA" >&2; exit 1; }

ACTUAL_SOURCE_SHA="$(sha256sum source.tar.gz | awk '{print $1}')"
if [[ "$ACTUAL_SOURCE_SHA" != "$EXPECTED_SOURCE_SHA" ]]; then
  echo "source bundle SHA-256 mismatch: expected $EXPECTED_SOURCE_SHA, got $ACTUAL_SOURCE_SHA" >&2
  exit 1
fi
mkdir -p source
tar -xzf source.tar.gz -C source
if [[ -e source/source ]]; then
  echo "invalid nested source/source extraction layout" >&2
  exit 1
fi
for required in   source/examples/reconstruct_iq_v32_single.py   source/examples/analyze_midas_iq_v3.py   source/examples/iq_adaptive_stream.py   source/examples/iq_compact_spectra.py   source/config/root_v32_production.json   source/campaign/root_v32/stage2_worker.py   source/campaign/root_v32/project_production_compact.py   source/campaign/root_v32/validate_production_compact.py
do
  [[ -f "$required" ]] || { echo "missing source bundle entry: $required" >&2; exit 1; }
done
mapfile -t CONFIG_ENV < <(/usr/bin/python3.9 - run-config.json <<'PYCFG'
import json, sys
c=json.load(open(sys.argv[1], encoding="utf-8"))
for key in ("python", "cvmfs_python_path", "midas_path", "flash_library_path", "module", "certificate_dir"):
    print(c["environment"][key])
PYCFG
)
[[ "${#CONFIG_ENV[@]}" -eq 6 ]] || { echo "failed to read configured CVMFS environment" >&2; exit 1; }
PYTHON_BIN="${CONFIG_ENV[0]}"
export PYTHONNOUSERSITE=1
export X509_CERT_DIR="${CONFIG_ENV[5]}" SSL_CERT_DIR="${CONFIG_ENV[5]}"
export FLASH_HTCONDOR_CONFIG="$PWD/source/config/htcondor.json"
export PYTHONPATH="$PWD/source/examples:$PWD/source/campaign/root_v32:$PWD/source/autoreco:$PWD/source:${CONFIG_ENV[1]}:${CONFIG_ENV[2]}:${CONFIG_ENV[3]}"
if ! command -v gfal-copy >/dev/null 2>&1; then
  source /etc/profile.d/modules.sh
  module use /cvmfs/mazzitel-personalrepo.infn.it/modules/modulefiles/x86_64-el9
  module load "${CONFIG_ENV[4]}"
fi
command -v "$PYTHON_BIN" >/dev/null 2>&1 || { echo "configured Python is unavailable: $PYTHON_BIN" >&2; exit 1; }
exec "$PYTHON_BIN" source/campaign/root_v32/stage2_worker.py "$1"
