# ROOT v3.2 session handoff

Checkpoint on `ui.cloudcnaf`, 5 December 2026 at 18:23 CET.
The experimental checkout is `/tmp/flash-root-v32`, branch
`experimental/root-v32`. The clean worktree before documentation edits
was at `bd577e6d7ff6d814a9ed4e08fce7110ba1e51a17`. The handoff commit
on top contains documentation only. The official v3.1 checkout and
logbook are outside this work. The official checkout is
`/home/mazzitel/HFGW/analysis`.

## Paths and validated baseline

| Item | Location |
| --- | --- |
| Source and controller | `/tmp/flash-root-v32/campaign/root_v32/` |
| Exact comparator | `/tmp/flash-root-v32/examples/validate_iq_v32_exact.py` |
| Campaign runtime and prior attempt evidence | `/home/mazzitel/HFGW/analysis-runtime/root-v32/run05000-05205/` |
| Pinned worker bundle and transfer diagnostics | `validation-bounded.mQLvvX5f/bundle/` and `validation-bounded.mQLvvX5f/hold-33/` under the runtime |
| Prepared one-shot driver and current evidence | `validation-transfer4096.Bfdx4G6e/` under the runtime |
| Preserved Run 05001 reference | `/home/mazzitel/HFGW/analysis-work/root-v32-05001-reference-88bb48e/results/result.root` |
| Validated bounded-memory Run 05001 product | `/home/mazzitel/HFGW/analysis-work/root-v32-05001-bounded-074d3fe/results/result.root` |
| Experimental publication root | `/home/mazzitel/flash-data/analysis/users/mazzitel/experimental/root-v32/run05000-05205/` |

The bounded-memory implementation `074d3fe` and comparator
`60d3436` passed the full local Run 05001 regression. All 67 native
v3.1 datasets, 84 branches in 18 BurstV32 trees and five extension
metadata objects matched exactly, including row order and types.
The independent waveform audit and 25 tests passed. Peak process RSS
was 1.48 GiB, elapsed time was 25m42s and peak scratch including staged
RAW was 23.11 GiB. The run succeeded under a 3.75 GiB cgroup limit.
The official Run 05001 job 8514 and the validated v3.2 producer each
used one processing worker. Preserve this CPU architecture for recovery.

## Campaign and publication checkpoint

Cluster 8765.0, attempt `27ff7028079e4427bc1985b41532243c`, completed
the worker on offload-920 with exit code 0. Output transfer started at
13:22:33 CET and hit the 1,024 MiB site default at 13:22:44 CET.
At this checkpoint it was held 33/0, with one start, one vacate, zero
completions and no RemoteHost. The site expression gates matching on
zero prior starts. The ROOT spool prefix has 1,073,740,028 bytes, with
SHA-256 `3bc1819e5864ea8ff1734fb1094d9a3f1ad539309d3c14c593c12c7cb6eb131e`.
The header declares 1,924,704,304 bytes. The receipt and exit marker
in the recovered spool are empty. The admin request and sandbox path
are recorded in the [recovery log](../ROOT_V3_2_STAGE_A_RECOVERY.md).
Preserve the prefix, all logs and the original attempt.

The original reconstruction clusters 8524–8527 and 8532–8535 and
replacement 8684 are in history as removed after lease expiry, code
1008, with zero completions. Bootstrap clusters 8519 and 8520
terminated with exit code 1. No campaign job was running and no
controller process was active. The one-shot driver stopped during
preflight. It has no submission journal and did not submit a
replacement for 8765. Stage A admission remains closed.

No experimental Run 05001 publication exists. Publication requires
successful worker exit, complete returned artifacts, a verified ROOT
receipt and SHA-256, native v3.1 compatibility, exact regression and
independent waveform validation. The publisher uses a lock and
exclusive file creation in `run05001/<attempt>/`, checks destination
size and SHA-256, and writes the publication receipt after verification.
Preserve partial or conflicting destinations and reconcile them before
any retry.

## Seven-item project checklist

1. **Done** Preserve the reference and the validated bounded-memory output.
2. **Done** Complete the bounded-memory implementation, exact local regression and independent waveform audit.
3. **Done** Audit CPU use and keep one processing worker with one requested CPU.
4. **Next** Reconcile exact Condor attempts and publication state, then repair and exercise the one-shot audit without submission.
5. **Pending** If recovery remains unavailable and all gates pass, submit one Run 05001 validation job and verify the live settings and successful transfer.
6. **Pending** Validate the returned product, publish under exclusive-create protection and verify the destination checksum and receipt.
7. **Pending** Report actual resources and propose a gradual Stage A restart with independent RAW staging limits. Keep admission closed pending approval.

## Resume in a fresh session

Start with read-only checks. Use the durable directory below directly.

```bash
cd /tmp/flash-root-v32
git status --short --branch
git log -4 --oneline
runtime=/home/mazzitel/HFGW/analysis-runtime/root-v32/run05000-05205
control="$runtime/validation-transfer4096.Bfdx4G6e"
destination=/home/mazzitel/flash-data/analysis/users/mazzitel/experimental/root-v32/run05000-05205
condor_q -constraint 'FlashV32Attempt isnt undefined' \
  -af ClusterId ProcId JobStatus HoldReasonCode ExitCode NumJobStarts RemoteHost MaxTransferOutputMB FlashV32Attempt
condor_q 8765.0 -long
condor_history 8765.0 -limit 1 -long
condor_history -constraint 'FlashV32Attempt isnt undefined' -limit 20 \
  -af ClusterId JobStatus ExitCode VacateReasonCode NumJobStarts NumJobCompletions FlashV32Attempt
pgrep -af '[v]alidate_one.py|[c]ampaign/root_v32/schedule.py'
ls -la "$control"
cat "$runtime/5001/state.json"
findmnt -n -T /home/mazzitel/flash-data
ls -ld "$destination" "$destination/run05001"
condor_status -constraint 'PartitionableSlot =?= true && State == "Unclaimed" && Cpus >= 1 && Memory >= 4608 && Disk >= 33554432' \
  -af Name Cpus Memory Disk
```

The immediate blocker is the prepared driver's `transfer_hold` check
in `validate_one.py`. Condor JSON exports `Requirements` as
`/Expr(...)/` with a `NumJobStarts == 0` predicate. The guard checks
Python identity with `False` and rejects the held job. Verify the same
exact attempt, one start, transfer HOLD and absence of an assigned
starter. Check the site predicate using the ClassAd or the separately
evaluated `condor_q 8765.0 -af Requirements` output. If the site has
moved 8765 to history, reconcile terminal status against its preserved
ClassAd and transfer log. Keep the audit fail-closed and test it in a
read-only mode before invoking the driver. Also check for a complete
authorized recovery or a new publication since this checkpoint.

Commit `740f42c` sets `max_transfer_output_mb = 4096`. The existing
dry run shows `RequestCpus=1`, `RequestMemory=4608`,
`RequestDisk=33554432` and `MaxTransferOutputMB=4096`. The 4,096 MiB
applies to the total output sandbox. The site default is 1,024 MiB.
After reconciliation and approval under the existing single-job
authorization, use the repaired driver below. It takes the existing
campaign lock and can submit immediately if the gates pass. If a
journal appears, reconcile its exact attempt and queue/history before
re-entering the driver. Keep the journal and all existing attempts.

```bash
cd /tmp/flash-root-v32
export PYTHONPATH="/tmp/flash-v32-results/deps:/cvmfs/sft-flash.infn.it/package/python3.9/site-packages:$PWD/examples:$PWD/campaign/root_v32"
python3 -u "$control/validate_one.py" "$runtime"
```

Verify the live job advertises the four requested values. A rejection,
stricter site enforcement, starter disconnect or ambiguous submission
requires preserving the exact job diagnostics and stopping admissions.
After success, record the returned ROOT size, SHA-256, validation
reports, elapsed time, memory and scratch telemetry, publication path
and receipt. Any future Stage A restart should begin with a small
concurrency ceiling and a separate one-transfer RAW staging cap.
Increase execution concurrency only after successful validated
completions and an archive and pool capacity check.
