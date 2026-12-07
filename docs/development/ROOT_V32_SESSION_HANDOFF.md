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

## Campaign and publication checkpoint before cluster 8766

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

1. **Done** Complete bounded-memory optimization and preserve the validated reference and output.
2. **Done for the replacement** Reconcile 8765 and correct output transfer. The schedd moved 8765 to history after six hours held. Preserve the incomplete spool and ClassAds. Cluster 8766 verified the 4,096 MiB override. Administrator recovery of the original sandbox remains open.
3. **Done for the audit and local prototype** Three-mode deferred replay passed exact Run 05001 validation. Keep the deployed one-CPU profile. A four-CPU pilot would require separate authorization and a capped-memory test.
4. **Done** Complete one verified HTCondor reconstruction and experimental publication. Run 05001 was published from cluster 8766.0.
5. **Integrated and locally validated** FULL and COMPACT preserve all catalogs on Run 05001. Integrated COMPACT saved 70.68%. FULL remains the default pending an authorized multi-run experimental pilot.
6. **Pending** Qualify the paired COMPACT pilot and Stage A, then prepare the full Run 3 reprocessing campaign. The read-only discovery snapshot is complete. Execute-node validation and release approval remain pending.
7. **Pending** Consolidate the experimental worktree and investigate the elevated Run 05001 coincidence rates.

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

The original runtime driver's preflight compared the JSON Requirements
value with Python `False`. HTCondor JSON carries the raw ClassAd as
`/Expr(...)/`. The repaired driver is
`campaign/root_v32/validate_one.py`. It asks Condor to evaluate
`Requirements =?= false` for the exact held attempt, then matches the
complete raw expression against the preserved ClassAd with the reviewed
`NumJobStarts == 0` conjunct. A missing, changed or non-false expression
fails preflight. If 8765 moves to history, reconcile that record against
the preserved HOLD and transfer failure before proceeding.

The read-only audit passed for 12 persisted prior states and 63
resource-fit unclaimed slots. It verified the size and SHA-256 of the
incomplete spool and found no Run 05001 publication or replacement
journal. The historical submission journal in the bounded-memory
validation directory identifies 8765 itself. No campaign controller
or active worker was found. Execute-side recovery remains open.

Commit `740f42c` sets `max_transfer_output_mb = 4096`. The existing
dry run shows `RequestCpus=1`, `RequestMemory=4608`,
`RequestDisk=33554432` and `MaxTransferOutputMB=4096`. The 4,096 MiB
applies to the total output sandbox. The site default is 1,024 MiB.
After reconciliation and approval under the existing single-job
authorization, use the repaired driver below without `--audit-only`. The audit command
shown takes the existing campaign lock and only reads the runtime and
Condor state. If a
journal appears, reconcile its exact attempt and queue/history before
re-entering the driver. Keep the journal and all existing attempts.

```bash
cd /tmp/flash-root-v32
export PYTHONPATH="/tmp/flash-v32-results/deps:/cvmfs/sft-flash.infn.it/package/python3.9/site-packages:$PWD/examples:$PWD/campaign/root_v32"
python3 -u campaign/root_v32/validate_one.py "$runtime" --audit-only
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

## Authorized replacement

Commit `3def338` contains the corrected preflight and tests. The fresh
audit passed for 12 persisted prior states and 60 resource-fit slots.
The destination had no Run 05001 publication, and the original cluster
8765.0 remained held. The controller submitted exactly one replacement,
cluster 8766.0, attempt `3343f08cfce445e380ec2e415f192f13`. The live ad
confirmed one CPU, 4,608 MiB memory, 32 GiB disk and a 4,096 MiB total
output-transfer limit. RAW staging completed on offload-920. The
controller log is `authorized-replacement.log` in the one-shot control
directory alongside the submission journal. Do not start a second
controller or submit another attempt. Stage A admission remains closed.

### Verified result for 8766.0

Cluster 8766.0 completed with exit code zero, one start and one
completion. The complete 1,924,704,300-byte ROOT returned over CEDAR.
The worker independently checked 170,205,155 waveform samples.
Submit-side native v3.1 compatibility and exact ROOT regression
passed. Compare reports, the worker receipt, resource telemetry and
Condor event log are preserved under
`5001/3343f08cfce445e380ec2e415f192f13/` in the campaign runtime.

The experimental archive contains
`run05001/3343f08cfce445e380ec2e415f192f13/run05001_iq_v3.2.root`
and its `publication.json`. The archive receipt matched the local
receipt copy, and an independent archive read verified the size and
SHA-256 `3b2641297b57a68bf8764012201acde4521630ecad8bb5bbc69686aa36d9ed11`.

Condor recorded 2,354 seconds of wall time, 1,646 seconds of user CPU
and 210 seconds of system CPU. Worker telemetry recorded 2,313.94
seconds elapsed, 1,601,428 KiB peak sampled process-tree RSS and
18,125,176,832 bytes peak sampled scratch. No memory OOM event was
reported. Stage A admission remains closed. Preserve cluster 8765 and
its spool evidence.

## CPU parallelization audit

The live queue reports 8766.0 as Completed (status 4), with exit
code zero, one start and one completion. The schedd moved 8765.0
to history as Removed with reason `HoldAndHeld: 6 hours`. The CPU
audit performed only read-only Condor checks. Stage A admission remains
closed.

The process-pool example introduced in `c141d83` distributes whole
SPEC events among processes and computes all three FFT modes within
each task. Its submit file requested eight CPUs. It is an earlier FFT
product, separate from the ROOT v3.1 production path. The historical
three-worker Run 00680 result, Slurm 4407, used mode threads in pass 2
of `analyze_midas_iq_noise.py`, with one reader, three mode-local states
and a barrier after each event. Commit `079cf66` added matched allocation
to the Slurm launcher. The archived affinity listed four logical IDs.
The recorded 62.4 minutes versus 72.2 minutes was a cross-environment
comparison, with 1.22 mean cores for the three-worker job.

Official ROOT v3.1 introduced its native path in `37bfa99`. The
native analyzer loops serially over modes and its `--workers` setting
controls SciPy FFT calls. Official Run 05001 cluster 8514 requested
one CPU. The v3.2 cold baseline passes `workers=1` explicitly. Its
deferred replay originally processed threshold and matched-filter
state sequentially for each mode.

The isolated worktree is `/tmp/flash-root-v32-cpu-audit`. Prototype
`43b633f` schedules three mode-local replay tasks per block, joins
in canonical mode order, and writes the shared matched catalog and
candidate ADC spool on the caller thread. There is one bounded
in-flight block, and mode-local detector state advances in the
original sample order. The prototype leaves RAW decode, native spectra,
catalog association, waveform audit and ROOT serialization on their
existing paths. The controlled candidate benchmark uses four logical
CPUs and one numerical-library thread per worker. No Condor submit
configuration was changed.

### Run 05001 CPU benchmark result

The prototype and regression test are on local branch
`experimental/root-v32-mode-workers` at `25db335`. The full benchmark
used prototype `43b633f`, the archived campaign configuration and RAW
Adler-32 `a1d29159`. It ran on ui.cloudcnaf with affinity to CPUs 0–3,
one BLAS/OMP thread, local stage-in and a Chirp shim. The candidate had
no dedicated memory cap. The prior single-worker reference used the
3.75 GiB cgroup cap, so the two full runs do not isolate CPU scaling.

| Measurement | Validated 1 worker | Prototype 3 workers |
| --- | ---: | ---: |
| Worker wall time | 1,541.60 s | 1,480.08 s |
| Worker user plus system CPU | 1,138.68 s | 1,250.10 s |
| Producer wall time | 1,119.47 s | 1,072.07 s |
| Deferred ADC replay | 334.06 s | 244.47 s |
| Peak individual RSS | 1.48 GiB | 1.61 GiB |
| Peak sampled scratch, staged RAW and open spool included | 23.11 GiB | 23.97 GiB |

In a separate same-host A/B on the first 40 accepted Run 05001 blocks
already decoded in memory, the serial repetitions took 13.39 and 11.17 s
and the three-worker repetitions took 5.84 and 5.69 s. The combined
catalog and candidate-spool SHA-256 matched across all repetitions.
This measures the replay kernel and spool only. The full prototype
matched 67 native datasets, 84 extension branches in 18 trees and five
metadata objects, preserving ordering and schema. The separate MIDAS
audit checked 170,205,155 waveform samples. All 34 targeted tests
passed. Full reports and the unpublished product are under
`/tmp/flash-v32-cpu-run.D9haVi/results`.

The aggregate sampled process-tree peak was 1.65 GiB and occurred
during serial catalog association. During three-mode replay it was
0.69 GiB. Three threads share the decoded ADC, halos and typed spools.
They add bounded per-mode filter workspaces, with no second RAW
copy or additional persistent ADC spool. Reported RSS excludes
file cache. The full worker used about 10% more aggregate CPU time
for about 4% lower elapsed time across the two full runs.

Keep the validated campaign request at 1 CPU, 4,608 MiB memory,
32 GiB disk and a 4,096 MiB output-transfer cap. If an independent
parallel pilot is authorized, evaluate 4 CPUs, 5,120 MiB memory,
32 GiB disk and the same output cap and one-transfer limit. Test
under the memory cap on the intended execute environment before
admission, and compare both profiles on the same host and resource
limits. The local benchmark did not exercise Condor matching or
transfer for the prototype. No new jobs were submitted and no
parallel product was published.

## Run 05001 storage study

The source is the published 8766.0 ROOT verified against its publication
receipt. The standalone study is `examples/study_iq_v32_storage.py`.
It reproduced the original merged waveform intervals and both candidate
reference columns from the primary 2 µs 3 RMS tuple membership, all
5/7 RMS episodes, and all matched-filter candidates. It then took the
union of only the 5/7 RMS and matched-filter requests with their original
padding, continuity clipping and episode-tail coverage. Overlap stays
stored. The rewritten references index the compact merged intervals.
Unselected candidates carry the existing missing-snippet sentinel.

| RMS | Episode rows | 1 µs pairs / triples | 2 µs pairs / triples | 3 µs pairs / triples |
| --- | ---: | ---: | ---: | ---: |
| 3 | 6,371,981 | 1,230,735 / 121,530 | 1,533,093 / 200,290 | 1,701,992 / 248,390 |
| 5 | 99,061 | 546 / 1 | 592 / 1 | 611 / 1 |
| 7 | 692 | 0 / 0 | 0 / 0 | 0 / 0 |

Pairs include rows embedded in triples. At 2 µs the embedded pair counts
are 472,759, 3 and 0, respectively. The 3 RMS ancestor catalog has
6,273,373 families with only 3 RMS episodes, 97,917 with 5 RMS descendants
and no 7 RMS descendant, and 691 with both. At 2 µs the cross-tier
coincidence catalog contains 853,328 3-RMS-only clusters and 556 clusters
with both 3 and 5 RMS tuples. Counts at different windows and cuts
describe overlapping selections.

| Compressed TTree basket bytes | Published | Compact |
| --- | ---: | ---: |
| Native v3.1 | 172,890,434 | 172,890,434 |
| Burst catalogs and diagnostics, including candidate references | 224,254,695 | 217,681,841 |
| Snippet index | 8,608,259 | 1,059,083 |
| Six-channel ADC | 1,518,233,966 | 172,858,541 |
| Full file including ROOT overhead | 1,924,704,300 | 567,802,451 |

The study removed 150,932,841 of 170,205,155 time positions across
736,672 half-open ranges. It retained every requested waveform for
99,753 high-threshold episodes and all 17 matched candidates. The study
verified all 67 native datasets, all Burst science and diagnostic
columns in order, and all retained ADC words against both the published
ROOT and an independent decode of staged MIDAS. The schema's retention
list and waveform references record the compact policy.

The validated study ROOT, report, and omitted-range manifest are
preserved in
`/home/mazzitel/HFGW/analysis-work/root-v32-05001-storage-study-b091007`.
The compact ROOT SHA-256 is
`8c434460734bd3a4637b7d85697f6df46cd09712ff9c844106d20e5dd7f3c200`.
`exclusive_3rms_spans.npz` contains the exact removed ranges as
`segment`, `start` and `stop` arrays. `report.txt` records counts,
size and validation. The 1,356,901,849-byte saving makes the policy
worth evaluating as an opt-in product. Keep the full Run 05001
publication for analyses needing low-threshold waveform morphology
and for the elevated-coincidence investigation. The compact ROOT was
not published. Campaign and production settings were not changed and
Stage A admission remains closed.

## Integrated waveform policies

Commit `4ed2ff2` adds `--waveform-policy FULL|COMPACT` to the bounded
producer, staged-input launcher and experimental batch scheduler. FULL
preserves the published retention behavior and remains the default.
Batch admission writes the selected policy into `job.json`. The worker
records it in its metrics, and receipt validation rejects a mismatch.
Historical receipts and job inputs without a policy are interpreted as FULL.

COMPACT stages ADC tiles around samples above 5 RMS and matched-filter
candidates using the same decoded blocks as the scientific scan. It
keeps the existing 3/5/7 RMS detector and coincidence logic, then
merges and indexes the high-threshold and matched waveform requests.
Threshold tails, event boundaries, padding and overlapping selections
use the original interval rules. Each policy uses one MIDAS decode
during reconstruction. The benchmark worker separately decodes MIDAS
for independent waveform validation. Native datasets, object types,
ordering and waveform-reference conventions are preserved. The schema
retention list advertises the selected rules.

Run 05001 benchmarks used the same staged input, one pinned logical
CPU per worker, one library thread, and the same host. The two benchmark
workers overlapped on separate CPUs and shared the same storage. There
was no dedicated memory cap. The timings are engineering measurements
with possible I/O contention.

| Measurement | FULL | COMPACT |
| --- | ---: | ---: |
| Worker elapsed, including local staging and independent audit | 1,651.83 s | 1,337.31 s |
| Producer elapsed | 1,166.85 s | 993.39 s |
| Peak individual RSS | 1.45 GiB | 1.35 GiB |
| Peak sampled scratch, staged RAW and open spool included | 24.55 GiB | 16.86 GiB |
| Candidate ADC spool | 10.19 GiB | 0.48 GiB |
| Output ROOT | 1,924,704,306 bytes | 564,361,497 bytes |

FULL was compared against the validated published Run 05001 ROOT.
COMPACT was compared against the preserved compact study ROOT, allowing
only the producer's recorded ADC scratch peak to differ in extension
metadata. Both exact regressions covered all 67 native datasets and
84 extension branches in 18 trees. Both products also matched the
official v3.1 datasets. The independent waveform audit covered
170,205,155 positions for FULL and 19,272,314 for COMPACT. All 36 targeted
tests passed. The integrated benchmark evidence is in the
`integrated-benchmark` subdirectory of the persistent storage study.

COMPACT is ready for an authorized opt-in experimental pilot under the
validated one-CPU policy. Keep FULL as the batch default until a
representative multi-run pilot establishes the retention and resource
behavior and confirms which analyses need low-threshold waveforms.
Keep current Condor memory, disk and transfer limits for that pilot.
No jobs were submitted, Stage A remains closed, and neither reference
ROOT was modified.

## Two-job memory qualification, 6 December 2026

The clean experimental checkout was at `0d3af8a` before this
documentation update. The campaign queue showed only 8766.0 Completed
with its validated 1 CPU, 4,608 MiB requested memory, 32 GiB disk and
4,096 MiB transfer cap. No campaign controller was found. The regular
batch descriptor still emits 4 GiB and per-run disk; the 4,608 MiB
and 32 GiB values are specific to the validated one-shot profile.
No submit descriptor or campaign admission setting was changed.

The live collector showed 77 visible partitionable parent slots on
77 hosts, each advertising 8 CPUs and a total of 6,000 MiB. All 77
advertised at least 2 CPUs, 5,888 MiB and 64 GiB free slot disk while
unclaimed at the final snapshot. Earlier ads for 8514, 8684, 8765 and
8766 all show 128 MiB provisioned above the request. Under the same
site behavior, a request of 2,816 MiB projects to 2,944 MiB
provisioned per job, or 5,888 MiB per pair, leaving 112 MiB of
advertised slot memory. Confirm this allocation and the effective
worker cap on the actual execute node.

Two simultaneous local COMPACT Run 05001 workers used separate
systemd cgroups with `MemoryMax=2816M` and `MemorySwapMax=0`, one
pinned CPU each, and serialized local staging of the same verified
RAW. Each worker reached 2,816 MiB of charged cgroup memory, with
2,056 and 18,208 max events and zero OOM events or kills. The two
scope limits total 5,632 MiB. Worker wall times were 1,412.40 and
1,457.31 seconds. Peak individual RSS was 1.36 and 1.37 GiB.
Sampled scratch peaks were 16.86 GiB each including staged RAW and
open spool. Time-aligned aggregate scratch peaked at 32.83 GiB.
Both jobs matched 67 official v3.1 datasets and passed exact COMPACT
regression including 84 Burst branches. Independent MIDAS checks
covered all 19,272,314 retained time positions on each worker.
The local test did not enforce a node-wide 6,000 MiB cap or exercise
GFAL, CEDAR, or Condor slot partitioning. The two workers used the
same Run 05001 workload. CPU and shared storage results apply to the
submit host benchmark.

Evidence is preserved under
`/home/mazzitel/HFGW/analysis-work/root-v32-05001-storage-study-b091007/memory-pair-2816`.
For a separately authorized execute-node pilot, request 1 CPU,
2,816 MiB memory and 32 GiB disk per COMPACT job and retain the
4,096 MiB transfer cap. Verify space for two disk reservations and
one active RAW stage-in across the pilot. Monitor cgroup reclaim and
OOM counters, RAW and output transfer rates, and concurrent scratch
and disk I/O. Use a representative second run before scaling.
Keep FULL at the validated 4,608 MiB one-shot profile and leave
batch defaults unchanged. Stage A admission remains closed.

### Prepared two-run COMPACT pilot

Drafts are in `/tmp/flash-v32-two-job-plan.2OTXYb`, pinned to
`5337e34`. The two inventory-eligible runs are 05002 and 05050.
Both have official v3.1 reference ROOTs. No previous experimental
attempt was found in the local runtime, queue or history, and both
experimental publication destinations were absent. Both descriptors
passed `condor_submit -dry-run` with 1 CPU, 2,816 MiB, 32 GiB,
4,096 MiB total output transfer and COMPACT policy. The dry run
does not establish remote provisioning or cgroup enforcement.

Candidate host `offload-753.condor.psge.cloud.infn.it` advertised
8 CPUs, 6,000 MiB and 1,788,203,672 KiB slot disk unclaimed.
The 128 MiB historical uplift projects to two 2,944 MiB slots,
leaving 112 MiB in the parent. The direct read-only startd config
query could not connect. Effective memory and swap limits, actual
allocation for this request, and physical scratch availability
remain unverified. **NO-GO for submission** until site evidence
confirms the limits and at least 64 GiB actual free execute scratch
for the pair. Recheck the parent and sibling slots before admission.

Use a dedicated pilot journal and the campaign lock. Reserve and
reconcile each exact attempt before submitting. Pin both to the same
verified machine. Admit 05002 first and verify allocation and worker
cgroup telemetry. Admit 05050 only while 05002 is running on that host,
after the first RAW checksum, size and BOR checks and
`FlashV32Staged = true`. Recheck enough residual memory, CPU and
scratch. Stop on a mismatch, hold, disconnect, ambiguity or insufficient
remaining headroom. The second job must not follow the first to another
machine or launch a second simultaneous RAW stage-in.

For each run, require terminal exit zero, complete output and receipt,
exact attempt/policy/size/SHA-256, EOR and independent retained-waveform
MIDAS checks. Compare all 67 native datasets to the official reference.
Before publishing, establish a preserved per-run FULL reference and
independently derive the COMPACT interval union and reference mapping
from it. Verify every ordered science column and all retained ADC
against that reference. Publish only verified outputs through the
existing exclusive-create experimental publisher, with the publication
lock and archive size/digest/receipt readback. FULL remains the default.
No jobs were submitted and Stage A remains closed.

### Execute-node diagnostic plan for offload-753

The dedicated lightweight pair is in `diagnostics/offload-753`.
Both ads passed `condor_submit -dry-run` with 1 CPU, 2,816 MiB and
32 GiB per process. The target parent `slot1` was unclaimed and
advertised 8 CPUs, 6,000 MiB and 1,788,203,672 KiB disk. There is
no actual dynamic-slot or cgroup result yet. GO for this diagnostic
after explicit submit authorization. NO-GO for the COMPACT pilot
until execute evidence passes. The diagnostic uses a separate tag
and performs no reconstruction, RAW staging or publication.

After authorization, use a fresh output directory and keep the logs.

```bash
diagnostic=$(mktemp -d /tmp/flash-v32-offload753.XXXXXX)
cp /tmp/flash-root-v32/diagnostics/offload-753/{pair.sub,probe.sh} "$diagnostic/"
cd "$diagnostic"
condor_submit -dry-run prepared.classads pair.sub
condor_submit -terse pair.sub
```

Record the returned cluster ID. While the probes sleep, capture
the queue and collector ads together. Both processes must be Running
simultaneously on distinct dynamic children with the same machine and
parent SlotID. Use `MemoryProvisioned` and `DiskProvisioned` from the
job ads and CPU, memory and disk from the dynamic slot ads. Compare
available physical scratch from the probe with the paired reservation
and inspect leaf and ancestor cgroup limits, swap and event counters
from both probes. Missing or unlimited memory enforcement does not
qualify the reconstruction pilot. The sleeping probes do not stress
memory or scratch. Stage A remains closed.

## Canonical storage plan

The target GPFS namespace is `analysis/autoreco/Run3/v3.2/`.
Canonical publication will require validated, checksum-verified ROOT
and an atomically installed provenance and policy receipt. Keep
experimental outputs separate and FULL as the default. The plan also
records consumers of the flat v3.1 namespace and the staged migration
to `analysis/autoreco/Run3/v3.1/`. Production settings and archive
files are unchanged and Stage A remains closed.
See the [storage and consumer migration plan](../ROOT_V3_2_STORAGE_PLAN.md).

### Canonical publisher implementation

**Production storage transfers are GFAL-only.** Reuse the Run 3 DAVS
endpoint, Tier-1 bearer credential and certificate configuration.
rclone FUSE is only for interactive inspection and tests. The
publisher runs on the existing submit host and requires no native
GPFS mount.

`campaign/root_v32/promote_canonical.py` validates the attempt and
experimental publication over GFAL, uses GFAL staging and SHA-256
readback, and installs the receipt last. Its fixed local state directory
and per-run lock support a single authorized canonical writer. Require
exclusive endpoint write permissions, verify rename visibility on an
isolated namespace, and retain the durable intent for interrupted
promotions. FULL remains the default.

All 22 local campaign tests passed, including tests against modeled
GFAL endpoints with rejecting and overwriting rename behavior. The
isolated `--probe-endpoint` command is prepared. The submit session
had no Tier-1 bearer credential and the real read-only GFAL stat
returned HTTP 401. Actual remote rename and visibility are unverified,
so canonical promotion is NO-GO. No canonical files were written,
no jobs were submitted and Stage A remains closed.

## Full Run 3 reprocessing objective

After v3.2 qualification and a separate release decision, replace
v3.1 as the official Run 3 autoreconstruction version and reprocess
the full dataset. Keep v3.1 files and release pointers for rollback.
The canonical destination remains `analysis/autoreco/Run3/v3.2/`
and production storage transfers remain GFAL-only. Keep FULL as
default until multi-run COMPACT science and resource review.
See the [full Run 3 campaign plan](../ROOT_V3_2_RUN3_REPROCESSING.md).

The discovery snapshot spans observed identities 01148–05240 and
contains 4,068 runs, 4,048 discovery candidates and 20 blocked
identities. Two discovery candidates lack a flat v3.1 reference.
Per-run GFAL checksums, BOR/configuration admission checks, and
canonical v3.2 receipt reconciliation remain to be done. The inventory
and verified SHA-256 sidecar are under
`/home/mazzitel/HFGW/analysis-runtime/root-v32/run3-reprocessing-planning`.

The exact production Tier-1 OAuth scope query succeeded. Probe
8767.0 was held 13/2 with zero starts because non-spooled sandbox
files were unavailable to the remote schedd. The attempt was
preserved. The spooled diagnostic-only replacement 8768.0 received
Tier-1 credentials through Condor, ran once and exited zero.
The authenticated GFAL probe verified vacant rename, rejection of
rename onto an occupied target with both objects unchanged, and
receipt-last recovery of a ROOT-only fixture in the isolated
experimental namespace. The returned report is
`gfal-probe-8768.json` in the planning directory. No tokens were
recorded. The probe did not exercise canonical permissions or prove
concurrent reader visibility; qualify those and exclusive writer
authorization before enabling canonical promotion.

The offload-753 two-slot diagnostic tag was absent in queue and
history. The parent was unclaimed with 8 CPUs and 6,000 MiB.
The resource-qualified pair still needs actual simultaneous slot,
scratch and effective cgroup verification. Then use the prepared
05002 and 05050 COMPACT pilot with serialized RAW stage-in and
per-run exact references. No reconstruction jobs were submitted
and production and Stage A were not restarted.

### Authenticated visibility and execute-node diagnostics

The v3.1 Tier-1 workflow uses HTCondor OAuth service `t1` with
`profile,email,openid,offline_access` and worker-delivered credentials.
The exact-scope query on ui.cloudcnaf reported a valid credential.
No interactive renewal was needed and no tokens were copied or recorded.

Authenticated diagnostic 8770.0 exited zero. An independent reader
loop made 11 uncommitted observations in the isolated experimental
GFAL namespace and verified the committed receipt and ROOT checksum
after receipt promotion. Read-only GFAL listing did not find the
canonical v3.2 directory. Exclusive canonical writer permissions
and visibility under the canonical ACL remain unverified. No
canonical objects were created.

Both 8769 processes completed with exit zero after overlapping for
four minutes. The collector showed `slot1_1` and `slot1_2` under
offload-753 parent SlotID 1. Each received one CPU, 2,944 MiB
provisioned memory and 32 GiB disk; the Condor parent retained
112 MiB. Execute-side XFS reported 1,849,285,558,272 bytes free.
Both probes reported the same visible cgroup path with an unlimited
leaf and a shared-looking 4,613,734,400-byte (4,400 MiB) ancestor,
swap cap zero and no OOMs during the idle test. These observations
do not establish independent 2,816 MiB worker caps or a sufficient
aggregate cap for reconstruction. Ask site operations to map the
dynamic slots to their effective cgroups and confirm the paired
limit before authorizing 05002/05050. Archive writer qualification
also remains open. Canonical and paired COMPACT production are NO-GO.

Evidence is under
`/home/mazzitel/HFGW/analysis-runtime/root-v32/run3-reprocessing-planning/diagnostics-8769-8770`.
No reconstruction was submitted, no production ROOT was published,
and Stage A remains closed.

### Canonical GFAL write qualification

The existing canonical `Run3/v3.2/` directory passed the authenticated
small-fixture qualification. Diagnostic 8772.0 uploaded and promoted
a 42-byte test file, verified SHA-256 by readback, and confirmed receipt
visibility after 11 uncommitted observations. Test files and the
qualification directory were removed and verified absent. The earlier
8771 fixture files were removed before its unavailable cleanup command
failed; diagnostic 8773.0 verified and removed the remaining empty
directory. Reports are in the Run 3 planning directory.

GO for the tested GFAL write, integrity, visibility and cleanup
operations. Exclusive writer ACL ownership and the provisioned
single-writer service remain to be confirmed before canonical
production promotion. No production ROOT was published, and Stage A
remains closed.

### Publisher readiness checkpoint

The persistent state directory is
`/home/mazzitel/HFGW/analysis-runtime/root-v32/canonical-publisher`,
owned by `mazzitel:mazzitel` with mode 0700. This protects the local
journal and per-run locks. Canonical ACL exclusivity still requires
storage-operations confirmation. The existing v3.1 transfer uses
HTCondor OAuth service `t1`, delivered as `_CONDOR_CREDS/t1.use`.
Diagnostic 8772 established canonical fixture write access for that
credential context. The current shell lacks the worker credential.
Confirm the mapped storage principal and all effective write grants
before treating the local lock as the sole writer coordination mechanism.

Run 05001 FULL candidate is cluster 8766.0, attempt
`3343f08cfce445e380ec2e415f192f13`, under
`analysis-runtime/root-v32/run05000-05205/5001/`. The independent
88bb48e reference listed above has SHA-256
`5f1ce2ad99bbb7d23fd87eb6670d8a36c9e25a0ce9d38ef643ae2dbeef0c9b8b`.
Confirm reference approval and run the read-only gate in the existing
authenticated writer context:

```bash
runtime=/home/mazzitel/HFGW/analysis-runtime/root-v32
PYTHONPATH="/tmp/flash-v32-results/deps:$PWD/examples:$PWD/autoreco" \
  python3 campaign/root_v32/promote_canonical.py \
  "$runtime/run05000-05205/5001/3343f08cfce445e380ec2e415f192f13" \
  --waveform-policy FULL --validate-only \
  --reference /home/mazzitel/HFGW/analysis-work/root-v32-05001-reference-88bb48e/results/result.root \
  --reference-sha256 5f1ce2ad99bbb7d23fd87eb6670d8a36c9e25a0ce9d38ef643ae2dbeef0c9b8b
```

GitHub still advertises `8cf6dc5`, the December 1 push. The next 40
commits through `9f0c120` were local. The fast-forward dry run passed.
Use `git push origin HEAD:refs/heads/experimental/root-v32` when
authorized. The server will reject a non-fast-forward update.
Production promotion, Condor submission and Stage A remain gated.

### Remote backup and authenticated preflight

The normal fast-forward push advanced origin from `8cf6dc5` to
`f364185`; `git ls-remote` confirmed the remote tip. A verified
complete-history bundle for `f364185` is in the persistent planning
directory as `experimental-root-v32-f364185.4pAsSJ.bundle`.

The exact-scope HTCondor OAuth `t1` query succeeded. The submit shell
has no worker-delivered `_CONDOR_CREDS/t1.use`. The Run 05001 FULL
`--validate-only` command stopped at archive initialization before
scientific or remote checks. Diagnostic 8772 remains the evidence
of canonical write access. Storage operations must confirm the
credential's effective GFAL principal and the full set of effective
canonical write grants. Obtain an existing authenticated worker
context or explicit authorization for a validation-only diagnostic
and rerun the pinned command. First publication remains NO-GO.

### Validation-only diagnostic submission

The authorized single-proc `t1` job passed submit dry-run. The live
spooled submission failed before queue commit with “The input file
size is larger than 10MB”. The requested 8192 MiB transfer setting
did not lift that submit-side limit. No matching queue or history
record was found. Evidence and the prepared command are under
`run3-reprocessing-planning/validate-05001-full-e2b6816/`.

Publication remains NO-GO. Obtain an approved execute-node read path
for the pinned independent FULL reference, or have site operations
approve a larger input transfer. The candidate itself can be staged
from the existing experimental archive via GFAL and checked against
its receipt once the worker has credentials. The prepared diagnostic
runs the publisher's validation gate and then checks canonical
directory visibility and target absence with GFAL read operations.
Neither check ran because submission was rejected.

GFAL evidence from diagnostic 8772 establishes write capability for
that authenticated context at the tested location. GFAL reads can
confirm current visibility and target occupancy. Storage operations
must confirm the mapped storage identity and effective write grants
across the canonical namespace, including inherited ACLs and group
membership, before relying on the single-writer guarantee.

### Small-input GFAL validation diagnostic

The rejected sandbox included two oversized inputs, the 1,924,704,300-byte
candidate and the 1,906,078,283-byte independent FULL reference.
The replacement in `run3-reprocessing-planning/validate-05001-full-gfal/`
passed Condor dry-run with approximately 5.13 MB of script and archives.
It uses worker-delivered `t1` to download both ROOT files directly from
the existing DAVS endpoint. The wrapper verifies the independent
reference SHA-256, then the publisher verifies candidate SHA-256,
experimental archive and receipts, exact science and provenance.
A final GFAL read checks canonical visibility and target occupancy.

The verified candidate URI is the experimental publication. The
pinned independent reference is documented only on the submit host,
and the submit session has no authenticated `t1` context for staging
it to an approved noncanonical location. Supply its approved
worker-readable DAVS URL, or arrange authenticated staging of the
unchanged reference through storage operations. Then run one
`condor_submit -spool -terse "reference_url=$reference_davs_url" validate.sub`
from the prepared directory. No live replacement was submitted.
Exclusive canonical write grants remain a separate administrative
confirmation.

### Run 05001 independent FULL reference staged

The preserved 88bb48e reference and a GFAL readback of its temporary
DAVS copy both matched SHA-256
`5f1ce2ad99bbb7d23fd87eb6670d8a36c9e25a0ce9d38ef643ae2dbeef0c9b8b`.
The original experimental run listing contained only the candidate
attempt. The independent copy is at
`davs://xfer-archive.cr.cnaf.infn.it:8443/flash/analysis/users/mazzitel/experimental/root-v32/run05000-05205/.gfal-qualification/run05001-full-reference-88bb48e-5f1ce2ad.root`.
The prepared validation-only diagnostic was submitted as 8775.0
with that URL.

GO for independent reference access and the exact FULL regression.
Worker 8775.0 retrieved the pinned reference using `t1` and passed
the validation-only gate. Exact comparison matched 67 native datasets,
84 extension branches, five extension metadata records, and
170,205,155 ordered ADC entries. The separate v3.1 native comparison
also matched 67 datasets. The canonical directory was readable and
both Run 05001 canonical targets were absent. Retrieved evidence is
in `run3-reprocessing-planning/validate-05001-full-gfal/stdout`.

Canonical publication and Stage A stayed closed. Storage operations'
confirmation of exclusive canonical write grants remains separate.

### First canonical FULL promotion decision

Conditional GO for a single Run 05001 promotion under a coordinated
writer window. Formal ACL attestation may be deferred for this one
run if storage operations can confirm operational control of both
Run 05001 paths for the full promotion window. Until that control and
a host-local authenticated publisher session are available, promotion
is NO-GO. This exception does not qualify unattended publishing.

Probe 8768 rejected occupied rename on the experimental path. Canonical
probe 8772 exercised vacant rename, readback and receipt visibility.
The per-run lock and journal coordinate callers using the same state
directory. Another writer can bypass that lock, race the existence
check, or alter the ROOT or receipt between or after their separate
installs. Even an atomic no-replace rename would only address the
occupied-target race. The canonical listing was empty at preparation
and the persistent journal directory had no Run 05001 intent.

After the writer window and publication are explicitly authorized,
run this from the designated publisher host in a session with valid
`_CONDOR_CREDS/t1.use`. Keep the same host, state directory and
resolved reference path for retries. The shell's successful DAVS
read does not supply the credential file the publisher requires.

```bash
(
  set -e
  cd /tmp/flash-root-v32
  test -n "${_CONDOR_CREDS:-}"
  test -r "$_CONDOR_CREDS/t1.use"
  runtime=/home/mazzitel/HFGW/analysis-runtime/root-v32
  planning="$runtime/run3-reprocessing-planning"
  PYTHONPATH="/tmp/flash-v32-results/deps:$PWD/examples:$PWD/autoreco" \
    python3 campaign/root_v32/promote_canonical.py \
    "$runtime/run05000-05205/5001/3343f08cfce445e380ec2e415f192f13" \
    --waveform-policy FULL \
    --reference /home/mazzitel/HFGW/analysis-work/root-v32-05001-reference-88bb48e/results/result.root \
    --reference-sha256 5f1ce2ad99bbb7d23fd87eb6670d8a36c9e25a0ce9d38ef643ae2dbeef0c9b8b \
    --endpoint-report "$planning/gfal-probe-8768.json"
)
```

The command reruns validation before installing the ROOT and then the
receipt under `analysis/autoreco/Run3/v3.2/`. Read back both through
GFAL and verify the receipt references the candidate SHA-256 and
the pinned independent reference. Stop on conflict and reconcile the
journal and remote pair before retrying.

In parallel, preserve independent FULL references for 05002 and 05050.
After submit approval, qualify the prepared offload-753 two-slot
diagnostic, then run the prepared COMPACT pair with serialized RAW
stage-in and exact retained-waveform and science checks. Use those
results to decide where COMPACT qualifies. Reuse the v3.1 Condor,
GFAL/t1, RAW discovery and reference infrastructure with a separate
v3.2 ledger and receipt-aware readers. Reconcile inventory identities,
missing references and admission checks before a bounded Stage A
cohort, then ramp by cohort after receipt and reader verification.
Retain v3.1 and its release pointers for rollback through cutover.
No jobs or canonical writes were performed during preparation.

### Separate-worker COMPACT pilot

GO for the two prepared descriptors, pending authorization to queue.
They are in `run3-reprocessing-planning/compact-separate-workers-2377d4c/`
under the v3.2 runtime. Both dry runs passed with 1 CPU, 4,608 MiB,
32 GiB disk and a 4,096 MiB total output limit. Run 05002 is pinned
to offload-753 and 05050 to offload-1206. Both nodes advertised a
fitting parent slot at preparation. This supersedes the shared-node
qualification and serialization requirement. No matching jobs were
found in queue or history, and no jobs were queued during preparation.

After authorization, verify each bundle with `sha256sum -c SHA256SUMS`
from its run directory. Reconcile the exact attempt against the queue
and history under the campaign lock, record intent in a dedicated
pilot journal, and run `condor_submit -spool -terse job.sub` once per
directory. Record each cluster before proceeding. Reconcile any
ambiguous response before retrying. Retrieve terminal spools with
`condor_transfer_data CLUSTER` and confirm distinct execution hosts.

RAW Adler-32 values are 72d5dc87 for 05002 and 01092927 for 05050.
The official native v3.1 ROOTs were read back with GFAL checksum
verification, identified by run, and pinned in `V31-SHA256SUMS`.
The worker uses the pinned BOR and size checks, verifies staged RAW,
checks EOR, audits retained ADC against MIDAS and records ROOT SHA-256.
Require successful exit, matching RAW and ROOT receipts, and complete
waveform audit coverage for each output.

NO-GO for declaring exact regression or archiving the candidates
until independent per-run v3.2 FULL references are preserved and
SHA-256 pinned. No such references were found in the checked local
reference area or the experimental run directories. Verify all 67
native datasets against official v3.1. Derive COMPACT intervals,
snippet mappings and retained ADC from each independent FULL
reference, then verify every ordered science column and retained ADC.
The projection helpers in `examples/study_iq_v32_storage.py` are
available, but its CLI is scoped to Run 05001. Qualify the per-run
projection before accepting these candidates. Keep verified outputs
and receipts in experimental storage. Canonical publication and
Stage A remain closed.

### Separate-worker COMPACT pilot execution

The authorized spooled submissions are 8776.0 (05002, offload-753)
and 8777.0 (05050, offload-1206). Both started on different machines,
received 4,736 MiB and 32 GiB slot disk, and passed the RAW stage-in
checkpoint. Submission intent, cluster IDs and queue telemetry are
under `compact-separate-workers-2377d4c/` in the planning directory.

The same directory contains the pinned 88bb48e reconstruction source
and the post-run tools `build-full.sh`, `validate-compact.sh` and
`finish-pilot.sh`. The latter waits for both output spools, captures
the worker resource audit, then builds one independent FULL reference
at a time from separately fetched RAW and projects its retained
waveform into the COMPACT policy. The candidate then undergoes exact
ordered comparison against that projection and native comparison
against the pinned official v3.1 file. Compare the projected RAW
audit count, candidate ADC count and worker audit count before
acceptance. Keep the candidate and evidence in the pilot directory
until all checks pass. No canonical write or Stage A action was taken.

Both spools returned with exit 0. Retrieved RAW Adler-32 values,
ROOT size and SHA-256, EOR digests, and all 67 native v3.1 datasets
matched. Worker MIDAS audit coverage equaled candidate ADC length
for both runs. These are execution checks pending the independent
COMPACT projection and direct RAW comparison.

| Run | Worker-audited ADC samples | Peak sampled process RSS | Peak sampled scratch |
| --- | ---: | ---: | ---: |
| 05002 | 19,440,067 | 1,409,188 KiB | 18,173,562,880 bytes |
| 05050 | 21,288,925 | 1,400,400 KiB | 18,112,958,464 bytes |

Both cgroup reports showed zero OOM events. Run 05050 independent
RAW staged via GFAL. Run 05002 independent fetch returned HTTP 401
in the submit shell after pilot completion. The failed attempt is
preserved, and the independent reference builder recovered from
the mounted RAW replica with the same pinned Adler-32 check.
Both FULL builds use the independent 88bb48e source. The candidate
ROOTs remain in their pilot spools pending exact gates.

**GO for both COMPACT pilot results.** Both independently built FULL
references and their projected COMPACT baselines are preserved under
the per-run `full-reference/` directories. Both exact comparisons
matched 67 native datasets and 84 ordered extension branches. Each
direct MIDAS waveform audit matched the worker count above. The
pinned FULL SHA-256 values are:

- 05002 `3f8a395f38383b44a5e22b285a56a58d8b2de7d6f7f3ffcf2cb2641714a1c13f`
- 05050 `246f3abdae218b6b0a9bfd575e8eed777db7c8378c2b4f27704e4231f4c80f52`

The existing experimental publisher archived both candidate ROOTs and
verified ROOT size, SHA-256 and receipt readback through the archive
mount. Destinations under the experimental campaign prefix:

- `run05002/d68aa76830134641a19c7000e5abeb9d/`
- `run05050/893594752fc548c7a185d93e4ff72c6d/`

Exact evidence is in each planning run directory's
`exact-regression.json`. Both RAW inputs matched the pinned Adler-32;
the mount fallback was used only for the independent 05002 reference.
No remaining pilot validation blockers. Canonical publication and
Stage A remained closed.

## Stage A COMPACT restart prepared on 7 December 2026

**GO for this four-run cohort after explicit submission authorization
and a fresh preflight.** Full Run 3 admission and canonical publication
remain disabled. The cohort spans the pilot configuration and excludes
all prior campaign attempts. Work is staged under
`run3-reprocessing-planning/stage-a-compact-90e7ca7/` in the v3.2 runtime.

| Run | Pinned node | Mounted RAW Adler-32 |
| --- | --- | --- |
| 05003 | offload-753 | `d4e749a0` |
| 05052 | offload-1206 | `06026dbe` |
| 05155 | offload-1781 | `5c556562` |
| 05204 | offload-2191 | `6c2ff4f8` |

Both inventories agree on eligibility, event counts and Rucio status.
Mounted RAW sizes and BOR digests matched the campaign inventory. The
four pinned official v3.1 files matched run identity and RAW byte size
and contained 67 native datasets each. The submit shell returned HTTP
401 on the DAVS probe. RAW checksums were independently computed on the
mounted replica. Use the validated worker-delivered GFAL/t1 path for
stage-in and compare each worker's checksum to the pinned value.
The independent FULL builder can use the mounted RAW fallback with
`PILOT_RAW_SOURCE` and the same Adler-32 check.

Four dry-run ClassAds and bundle manifests passed. Each job is COMPACT,
pins a distinct resource-fit node, and requests one CPU, 4,608 MiB
memory, 32 GiB disk and a 4,096 MiB total output-transfer cap. The
worker scratch setting is 15 GiB, as in the paired pilot. Keep at most
four jobs admitted and one pending RAW stage-in. The selected runs
had no matching queue/history ads, runtime attempts, or experimental
or canonical archive entries. The old Stage A lease-expired attempts
remain preserved, and pilot clusters 8776 and 8777 were terminal.

After authorization, use a single operator and hold the existing
`run05000-05205/.campaign.lock` across each preflight and admission.
Recheck manifests, mount and destination occupancy, pinned-node
capacity, controller inactivity, and queue and history by run and
exact attempt. Treat query failures, prior intent or existing artifacts
as reconciliation gates. Persist exclusive submission intent before
`condor_submit -spool -terse job.sub`, then record the cluster and
verify the live ClassAd. Admit the next job only after the previous
job reports `FlashV32Staged = true`. Stop on a held job, unexpected
restart, failed transfer or ambiguous submission. Preserve diagnostics
and reconcile the exact attempt via queue, history, event log and
spool before any retry. A reconnecting or uncertain job retains its
place. The prepared descriptors have no submission intents.

Retrieve successful terminal spools by cluster and verify distinct
execution hosts, exit status, limits and telemetry. Use the adapted
`build-full.sh` and `validate-compact.sh` from the staged directory.
Build independent FULL references serially. Require the exact COMPACT
projection, 67 native datasets, 84 extension branches, matching
direct RAW and worker waveform audit counts, EOR and identity checks,
and verified ROOT SHA-256. Use the existing experimental publisher
only after these gates, under the publication lock, and verify
archive readback and receipts. Preserve partial outputs on any
failure. Advance the next cohort only after all four receipts have
been verified and archive and pool capacity have been reviewed.
No Stage A job was submitted.

### Authorized Stage A execution on 7 December 2026

Fresh eligibility and duplicate checks passed, and all four jobs were
submitted with the prepared descriptors. The first monitor paused on
8778.0's transient Condor input-spooling hold. Queue reconciliation
confirmed hold code 16 and normal transition to the assigned host.
Monitoring resumed on the same cluster without a second submission.

| Run | Cluster | Execute node |
| --- | --- | --- |
| 05003 | 8778.0 | offload-753 |
| 05052 | 8779.0 | offload-1206 |
| 05155 | 8780.0 | offload-1781 |
| 05204 | 8781.0 | offload-2191 |

The controller waited for the preceding worker's GFAL stage-in
checkpoint before each admission. Per-run intents, submit results
and ClassAd samples are in the prepared directory. Monitor
`stage-a-reconciled.log` for terminal retrieval and
`stage-a-validation.log` for serial independent FULL construction,
exact checks and experimental acceptance. The cohort has no retry
authorization. The next cohort is NO-GO while these checks are pending.

### Read-only post-reboot recovery check on 7 December 2026

The PSGE schedd responded with 11 completed and 16 held jobs, with zero
idle or running. GFAL 1.9.1 listed the experimental DAVS prefix, the
archive mount was readable, and the exact-scope Condor OAuth query
reported a valid t1 credential. All four Stage A jobs recorded successful
worker RAW stage-in and matching pinned Adler-32 values. Fresh worker
credential delivery was not exercised during this check.

| Run | Cluster | Exit | Native datasets matched | Worker-audited ADC samples | Recomputed ROOT SHA-256 |
| --- | --- | ---: | ---: | ---: | --- |
| 05003 | 8778.0 | 0 | 67 | 19,538,228 | `822bcc237d00c6db4117b27073a7fbdf00c7729b8ddb0fb1b446170b8abf3fd5` |
| 05052 | 8779.0 | 0 | 67 | 20,757,742 | `2db76bd1d681b789a7b76831da0d39a6299529b16581a1866fb33b3713d5572d` |
| 05155 | 8780.0 | 0 | 67 | 19,801,901 | `ce0f14fe60e82f5c0ce4ec0e55270670e56fc70f83c691ef32589bf365774919` |
| 05204 | 8781.0 | 0 | 67 | 21,479,176 | `3bf015e1a1f0a5cdca6a4463ef99419db0f741324d9591467be0b2c8b1f6b2b2` |

Each worker started once on its assigned node and exited without a
signal. All four returned COMPACT ROOTs match the worker receipts and
`stage-a-returned-native.jsonl`. Those receipts record the EOR digests
and worker waveform audits. The independent 84-branch exact COMPACT
projection and direct RAW waveform comparisons remain pending for all
four runs. The 05003 FULL build stopped with staged RAW and a temporary
baseline, with empty reconstruction logs and no completed FULL ROOT.
The other three FULL references had not started. No validator was
running after boot. This is consistent with interrupted submit-side
validation. The logs do not establish the termination cause. There was
no observed Stage A worker or output-transfer failure.

The four Stage A experimental run directories and publication receipts
were absent on the archive. The earlier 05002 and 05050 pilot
publication receipts were readable and the archived ROOT sizes matched
them. The current Stage A files are local candidates.

All 16 held jobs belong to official v3.1 based on their ClassAd
arguments and transfer lists. They show exit 1 and hold code/subcode
12/2 for missing worker `publication.json`. Clusters 8873–8876 are
official v3.1 runs 05332, 05337, 05338 and 05339, respectively. Their
history records explicit user removal via condor_rm. Clusters
8913–8916 are separate completed v3.1 jobs for 05376–05379. The
available evidence does not establish a reboot cause for the v3.1 holds.

Keep the next cohort closed. Preserve the partial 05003 reference
directory and all returned spools. With authorization for validation,
resume serial independent FULL construction from 05003, reusing staged
RAW only after matching the pinned checksum. Complete exact projection
and direct RAW checks for each run, then obtain verified experimental
archive readback and receipts before advancing. No Condor job changes,
official v3.1 changes or archive writes were made during this check.

### Stage A post-processing restart

The authorized serial post-processing resumed from `f0fbcf4`. The
partial 05003 FULL directory and log were preserved under
`5003/full-reference.pre-reboot-f0fbcf4*`. The pinned `88bb48e`
reference builder started a fresh 05003 FULL build. All four existing
COMPACT candidates passed the EOR identity, stop time and digest check.
Progress is recorded in `stage-a-postprocess-f0fbcf4.log` in the
planning directory. The completion handoff follows the validation lock
and records the per-run outcomes in Git.

The next cohort remains NO-GO pending independent validation and four
verified experimental archive receipts.

### Stage A post-processing resumed from f0fbcf4

Existing COMPACT candidates were reused. The interrupted 05003 build
and log are preserved under `5003/full-reference.pre-reboot-f0fbcf4*`.
Independent FULL references were built serially using pinned source
`88bb48e`. No Condor submissions or canonical writes were performed.

| Run | FULL SHA-256 | Exact validation | Experimental archive |
| --- | --- | --- | --- |
| 05003 | `c26fab5b0fe2960017b9d8e2c58a3f206ef8a88d01fb8844c6af836cefab1283` | 84 branches, 67 native datasets, 19,538,228 RAW samples | Verified SHA-256 and receipt at `run05003/af8617fa6c084201a04f963e20883690/` |
| 05052 | `3466355d95898c06a977f604cbe0fef5e703eb1ab69eeeacdaadd60348685536` | 84 branches, 67 native datasets, 20,757,742 RAW samples | Verified SHA-256 and receipt at `run05052/24e666c34d274365b32753b33a83aec5/` |
| 05155 | `43dd01c39cebed859dd4994e03fb101eae7dee58682c4619bf8e5ffad501bcfa` | 84 branches, 67 native datasets, 19,801,901 RAW samples | Verified SHA-256 and receipt at `run05155/cc680cb2ad284707a418cda7d61bc361/` |
| 05204 | `18874f9603038c5346520057a4aa8de2d56c4fa1451940cb2fed970e470bc557` | 84 branches, 67 native datasets, 21,479,176 RAW samples | Verified SHA-256 and receipt at `run05204/8d1c24481bbc41a6a3a57d7830ccc564/` |

**GO on the Stage A post-processing gate.** All four experimental
ROOTs passed archive SHA-256 and receipt readback. The next cohort
still requires a fresh capacity preflight and admission authorization.

## Stage A 16-run cohort and canonical promotion prepared from 8a3273b

**Stage A GO for preparation. Submission awaits explicit authorization
and the controller's fresh preflight.** The 16 bundles under
`run3-reprocessing-planning/stage-a-compact16-8a3273b/` cover
05004–05019. These are the first eligible unused runs in inventory order
with the preceding cohort's configuration. Both inventories agree on
eligibility, event counts, run times and Rucio status. The bundle records
pin distinct nodes, RAW size, BOR digest and mounted Adler-32, and all 16
local official v3.1 references have pinned SHA-256, matching run and RAW
size, and 67 native datasets. `cohort.json` records the run-to-node
mapping. All 16 Condor dry-runs and the read-only `preflight.log` passed,
including queue/history duplicate, archive occupancy and unclaimed
resource-fit checks. There are no submission intents.

The profile is COMPACT with one CPU, 4,608 MiB memory, 32 GiB slot disk,
15 GiB worker scratch and a 4,096 MiB total output-transfer cap. The
controller allows up to 16 jobs on the 16 mapped nodes. It waits for the
preceding job's GFAL stage-in checkpoint before each admission, so actual
overlap depends on staging and reconstruction times. It keeps the
campaign lock, records exclusive intent before submission and checks
identity, resources, node, exit and restart state. It halts on a hold,
failed transfer or ambiguous acknowledgement. Preserve existing
evidence and reconcile queue, history, event log and spool before any
restart or retry. A transient input-spool hold still requires
reconciliation of the same cluster.

From the cohort directory, `python3 execute-authorized.py` performs
preflight only. After submission authorization, run
`python3 -u execute-authorized.py --submit >> stage-a-reconciled.log 2>&1`
as the single operator. Once retrieval is verified, use
`bash finish-authorized.sh >> stage-a-validation.log 2>&1`. Its serial
independent FULL builds reuse the pinned reference code. The scientific
gate requires all 67 native datasets, all 84 ordered extension branches,
direct RAW waveform audit matching the worker count, EOR identity, ROOT
SHA-256 and verified experimental receipt readback. Finish these gates
before advancing beyond the cohort.

**Canonical writes NO-GO.** Seven already validated experimental
products are prepared under
`run3-reprocessing-planning/canonical-promotion-8a3273b/`. Run 05001 is
FULL and runs 05002, 05003, 05050, 05052, 05155 and 05204 are COMPACT.
`manifest.json` pins the attempts, policies, same-policy independent
references and output digests. The existing publisher's scientific and
receipt gate passed for all seven through mounted reads. The mounted
canonical destinations were vacant. The shell's canonical GFAL listing
returned HTTP 401 and the shell lacks the worker `t1.use` file.

The minimum remaining operational condition is a single-writer window
confirmed by storage operations for both the ROOT and receipt target
paths, with the designated publisher running in a valid `t1` context
on the writer host. The existing endpoint qualification and journal are
sufficient for this coordinated workflow. A window for one run authorizes
only that run. Use the same writer state and reference paths across
retries. No new reconstruction, endpoint probes or broad infrastructure
investigation are needed.

In that context, set `PYTHONPATH` to the prepared `reference-deps` plus
the branch's `campaign/root_v32`, `examples` and `autoreco` directories.
Run `python3 run-publisher.py RUN` from the promotion directory for
GFAL validation and live target-absence checks. After explicit write
authorization, pass `--publish` one run at a time. The wrapper invokes
the existing publisher, which journals intent under its existing lock,
verifies the ROOT and installs the receipt last. The wrapper then checks
both objects via GFAL readback. Stop on conflict and reconcile the
journal and remote pair before continuing. No jobs were submitted and
no canonical objects were written during preparation.

### Authorized 16-run Stage A admission

A fresh preflight passed all 16 bundles and distinct node checks. The
first admission stopped on Condor input spooling for 05004. Queue
reconciliation verified the original attempt and assigned node.
`reconcile-8959.py` resumed monitoring cluster 8959.0. It pauses on
the active admission's confirmed input-spool hold before the first
worker start, and continues only after the same job reports successful
RAW staging. All other held or ambiguous states halt admission.
No run was resubmitted.

| Run | Cluster | Run | Cluster |
| --- | --- | --- | --- |
| 05004 | 8959.0 | 05012 | 8969.0 |
| 05005 | 8960.0 | 05013 | 8970.0 |
| 05006 | 8961.0 | 05014 | 8972.0 |
| 05007 | 8962.0 | 05015 | 8973.0 |
| 05008 | 8963.0 | 05016 | 8975.0 |
| 05009 | 8964.0 | 05017 | 8976.0 |
| 05010 | 8966.0 | 05018 | 8977.0 |
| 05011 | 8967.0 | 05019 | 8978.0 |

The runtime directory remains `stage-a-compact16-8a3273b/`.
`stage-a-reconciled.log` records admission and transfer verification.
Per-run ClassAd telemetry records resource use, stages and terminal
status. The serial post-processing pass records phase timing in
`postprocess-timing.tsv` and verifies experimental ROOT and receipt
readback. Only this cohort was admitted. Canonical and v3.1 writes
remain outside this action.
