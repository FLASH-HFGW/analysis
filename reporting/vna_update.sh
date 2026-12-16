#!/usr/bin/env bash
set -euo pipefail

WORKTREE=/home/mazzitel/HFGW/worktrees/vna-calibration
OPERATIONAL=/home/mazzitel/HFGW/analysis-work/vna-operational
LOG_DIR="$OPERATIONAL/logs"
LOCK="$OPERATIONAL/vna_update.lock"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/vna_update_$(date -u +%Y%m%d).log"
exec >>"$LOG" 2>&1
printf '\n[%s] starting VNA update\n' "$(date -u --iso-8601=seconds)"
exec 9>"$LOCK"
if ! flock -n 9; then
    printf '[%s] another VNA update is running; exiting 75\n' "$(date -u --iso-8601=seconds)"
    exit 75
fi
cd "$WORKTREE"
source "$WORKTREE/reporting/vna_environment.sh" development
"$VNA_PYTHON" "$WORKTREE/reporting/vna_update.py"   --root "$OPERATIONAL"   --raw /home/mazzitel/flash-data/data/LNF/calib   --archive /home/mazzitel/HFGW/analysis-work/vna-phase-c-refresh-20261204   --phase-c /home/mazzitel/HFGW/analysis-work/vna-phase-c-20261202   --reference /home/mazzitel/HFGW/worktrees/run2-run3-pilot/comparison/root-pilot   update
printf '[%s] VNA update completed with status 0\n' "$(date -u --iso-8601=seconds)"
