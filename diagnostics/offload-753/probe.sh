#!/bin/bash
set -euo pipefail
export LC_ALL=C
printf 'BEGIN %s hostname=%s\n' "$(date -Is)" "$(hostname -f)"
test -r "${_CONDOR_MACHINE_AD:?}"
test -r "${_CONDOR_JOB_AD:?}"
echo MACHINE_AD
awk '/^(Name|Machine|SlotID|DynamicSlotID|PartitionableSlot|DynamicSlot|Cpus|Memory|Disk|TotalSlotCpus|TotalSlotMemory|TotalSlotDisk) *=/' "$_CONDOR_MACHINE_AD"
echo JOB_AD
awk '/^(ClusterId|ProcId|RequestCpus|RequestMemory|RequestDisk|MemoryProvisioned|DiskProvisioned|CpusProvisioned|MaxTransferOutputMB) *=/' "$_CONDOR_JOB_AD"
printf 'scratch=%s\n' "${_CONDOR_SCRATCH_DIR:?}"
df -PB1 "$_CONDOR_SCRATCH_DIR"
df -Pi "$_CONDOR_SCRATCH_DIR"
stat -f -c 'filesystem=%T block_size=%S total_blocks=%b available_blocks=%a' "$_CONDOR_SCRATCH_DIR"
ulimit -f
awk '/Cpus_allowed_list|Mems_allowed_list/' /proc/self/status
echo CGROUP
cat /proc/self/cgroup
group=$(awk -F: '$1=="0" && $2=="" {print $3}' /proc/self/cgroup)
if [[ -z "$group" ]]; then
    echo 'No cgroup v2 path visible'
    exit 2
fi
snapshot() {
    local path="/sys/fs/cgroup${group%/}" attribute
    while [[ "$path" == /sys/fs/cgroup* ]]; do
        printf 'cgroup_path=%s\n' "$path"
        for attribute in memory.max memory.swap.max memory.events; do
            if [[ -r "$path/$attribute" ]]; then
                printf '%s\n' "$attribute"
                cat "$path/$attribute"
            else
                printf '%s unavailable\n' "$attribute"
            fi
        done
        [[ "$path" == /sys/fs/cgroup ]] && break
        path=${path%/*}
    done
}
snapshot
echo "READY $(date -Is)"
sleep 240
snapshot
echo "END $(date -Is)"
