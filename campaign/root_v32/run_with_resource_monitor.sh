#!/usr/bin/env bash
set -u

if (( $# < 5 )) || [[ $4 != -- ]]; then
    echo "usage: $0 STAGING_DIR STDOUT_LOG STDERR_LOG -- COMMAND [ARG ...]" >&2
    exit 2
fi

stage=$1
stdout_log=$2
stderr_log=$3
shift 4
if (( $# == 0 )); then
    echo "missing command" >&2
    exit 2
fi

start_ns=$(date +%s%N)
peak_rss_kib=0
max_staging_bytes=0
"$@" >"$stdout_log" 2>"$stderr_log" &
child=$!

sample() {
    local rss bytes
    if [[ -r /proc/$child/status ]]; then
        rss=$(awk '$1 == "VmHWM:" {print $2}' /proc/$child/status)
        [[ ${rss:-0} =~ ^[0-9]+$ ]] && (( rss > peak_rss_kib )) && peak_rss_kib=$rss
    fi
    if [[ -d $stage ]]; then
        bytes=$(du -sb -- "$stage" 2>/dev/null | awk '{print $1}')
        [[ ${bytes:-0} =~ ^[0-9]+$ ]] && (( bytes > max_staging_bytes )) && max_staging_bytes=$bytes
    fi
}

while [[ -e /proc/$child ]]; do
    sample
    [[ -r /proc/$child/status ]] && [[ $(awk '$1 == "State:" {print $2}' /proc/$child/status) == Z ]] && break
    sleep 0.2
done
sample
wait "$child"
status=$?
end_ns=$(date +%s%N)
final_staging_bytes=0
if [[ -d $stage ]]; then
    final_staging_bytes=$(du -sb -- "$stage" 2>/dev/null | awk '{print $1}')
    final_staging_bytes=${final_staging_bytes:-0}
fi
(( final_staging_bytes > max_staging_bytes )) && max_staging_bytes=$final_staging_bytes

metrics=${stderr_log%.*}.resources.json
cat >"$metrics" <<EOF
{
  "exit_status": $status,
  "elapsed_ns": $((end_ns - start_ns)),
  "peak_rss_kib": $peak_rss_kib,
  "max_staging_bytes": $max_staging_bytes,
  "final_staging_bytes": $final_staging_bytes,
  "stdout_log": "${stdout_log}",
  "stderr_log": "${stderr_log}",
  "staging_dir": "${stage}"
}
EOF
exit "$status"
