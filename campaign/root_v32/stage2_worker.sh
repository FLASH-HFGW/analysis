#!/bin/bash
set -euo pipefail
mkdir -p results
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export X509_CERT_DIR=/cvmfs/grid.cern.ch/etc/grid-security/certificates
export SSL_CERT_DIR="$X509_CERT_DIR"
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
ACTUAL_SOURCE_SHA="$(sha256sum source.tar.gz | awk '{print $1}')"
if [[ "$ACTUAL_SOURCE_SHA" != "$EXPECTED_SOURCE_SHA" ]]; then
  echo "source bundle SHA-256 mismatch: expected $EXPECTED_SOURCE_SHA, got $ACTUAL_SOURCE_SHA" >&2
  exit 1
fi
mkdir -p source deps
tar -xzf source.tar.gz -C source
if [[ -e source/source ]]; then
  echo "invalid nested source/source extraction layout" >&2
  exit 1
fi
for required in   source/examples/reconstruct_iq_v32_single.py   source/examples/analyze_midas_iq_v3.py   source/examples/iq_adaptive_stream.py   source/examples/iq_compact_spectra.py   source/config/root_v32_production.json   source/campaign/root_v32/stage2_worker.py   source/campaign/root_v32/project_production_compact.py   source/campaign/root_v32/validate_production_compact.py
do
  [[ -f "$required" ]] || { echo "missing source bundle entry: $required" >&2; exit 1; }
done
tar -xzf deps.tar.gz -C deps
export PYTHONPATH="$PWD/deps:$PWD/source/examples:$PWD/source/campaign/root_v32:$PWD/source/autoreco:$PWD/source:/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages:/cvmfs/mazzitel-personalrepo.infn.it/package/midas/python:/cvmfs/mazzitel-personalrepo.infn.it/FLASH/lib/flli"
if ! command -v gfal-copy >/dev/null 2>&1; then
  source /etc/profile.d/modules.sh
  module use /cvmfs/mazzitel-personalrepo.infn.it/modules/modulefiles/x86_64-el9
  module load gfal/1.9.0
fi
exec /usr/bin/python3.9 source/campaign/root_v32/stage2_worker.py "$1"
