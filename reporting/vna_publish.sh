#!/usr/bin/env bash
set -euo pipefail

WORKTREE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
OPERATIONAL=${VNA_OPERATIONAL_DIR:-/home/mazzitel/HFGW/analysis-work/vna-operational}
CONFIG=${1:-"$HOME/.config/flash-vna/publisher.ini"}
LOG_DIR="$OPERATIONAL/logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/vna_publish_$(date -u +%Y%m%d).log"
exec >>"$LOG" 2>&1
printf '\n[%s] starting VNA publication\n' "$(date -u --iso-8601=seconds)"
exec 9>"$OPERATIONAL/vna_publish.lock"
if ! flock -n 9; then
    printf '[%s] another VNA publication is running; exiting 75\n' "$(date -u --iso-8601=seconds)"
    exit 75
fi

source "$WORKTREE/reporting/vna_environment.sh" development
exec "$VNA_PYTHON" "$WORKTREE/reporting/vna_tunnel.py" \
    --config "$CONFIG" --worktree "$WORKTREE"
