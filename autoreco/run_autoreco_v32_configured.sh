#!/bin/bash
set -euo pipefail

# Resolve the v3.2 source tree from this launcher, never from the v3.1 checkout.
LAUNCHER="$(readlink -f "${BASH_SOURCE[0]}")"
REPO_ROOT="$(git -C "$(dirname "$LAUNCHER")/.." rev-parse --show-toplevel 2>/dev/null)"
[[ -n "$REPO_ROOT" && -f "$REPO_ROOT/autoreco/run3_v32_cycle.py" ]] || {
  echo "v3.2 repository cannot be resolved from $LAUNCHER" >&2
  exit 2
}
CONFIG="${AUTORECO_V32_CONFIG:-$REPO_ROOT/config/autoreco_run3_v32.json}"

export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export PATH="/usr/local/bin:/usr/bin:/bin:/home/mazzitel/.local/bin"
export PYTHONPATH="$REPO_ROOT:$REPO_ROOT/autoreco:$REPO_ROOT/campaign/root_v32:$REPO_ROOT/examples:/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages:/cvmfs/mazzitel-personalrepo.infn.it/package/midas/python:/cvmfs/mazzitel-personalrepo.infn.it/FLASH/lib/flli${PYTHONPATH:+:$PYTHONPATH}"

exec /usr/bin/python3.9 "$REPO_ROOT/autoreco/run3_v32_cycle.py" --config "$CONFIG" "$@"
