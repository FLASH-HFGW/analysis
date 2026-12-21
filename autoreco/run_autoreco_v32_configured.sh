#!/bin/bash
set -euo pipefail

AUTORECO_DIR="/home/mazzitel/HFGW/analysis/autoreco"
CONFIG="${AUTORECO_V32_CONFIG:-$AUTORECO_DIR/../config/autoreco_run3_v32.json}"

export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export PATH="/usr/local/bin:/usr/bin:/bin:/home/mazzitel/.local/bin"
export PYTHONPATH="/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages:/cvmfs/mazzitel-personalrepo.infn.it/package/midas/python:/cvmfs/mazzitel-personalrepo.infn.it/FLASH/lib/flli:${PYTHONPATH:-}"

exec /usr/bin/python3 "$AUTORECO_DIR/run3_v32_cycle.py" --config "$CONFIG" "$@"
