# FLASH and QUAX ROOT v3.2 campaign for Runs 05000–05205

This finite experiment uses the autonomous single-pass producer and
a separate HTCondor queue tag and runtime. The official v3.1 cron and
official logbook retain operational ownership of production.

## Acquisition and calibration evidence

The read-only logbook records 206 completed SubRun48 entries, from the
BOR at 2026-12-03 19:38:49 UTC to the final EOR at 2026-12-04 07:50:22
UTC. There are 205 eligible inputs covering 43,067 logbook seconds and
256,472 logbook events. The mounted canonical compressed files range from
9,558,622,793 to 9,597,283,754 bytes and have matching MIDAS BOR epochs.
Run 05072 has a nonzero Rucio upload error and lacks the canonical RAW.
Archive Adler-32 is obtained through GFAL at worker stage-in and compared
with the staged bytes. The worker checks ODB EOR against the recorded
logbook epoch before it accepts the product.

The essential configuration boundary is at Run 05001. Run 05000 has
nominal digital centers of 1.628, 1.600 and 1.540 MHz. From the next
eligible run through Run 05205 the observed BOR tuple uses 1.250 MHz
for all three modes. The observed CryoSwitch and LO configuration
changed across that boundary. The recorded pump remained on at
7.891 GHz and −6.1 dBm. The ADC reports 5 MS/s and the existing lane
pairs 0/1, 2/3 and 4/5 with the I minus iQ convention. Consistent BOR
snapshots support comparisons within the later configuration, with
within-run EOR state checked as products become available.

The calibration evidence is based on the frozen Phase C refresh,
original trace SHA-256 digests and an independent read of the Run 05000
BOR. At 19:38:49 UTC, all six stored VNA array write epochs and trace
prefixes match TM011 session `3fad3c30f5e04c06`. Its three traces were
written at 19:32:54, 19:33:01 and 19:34:15 UTC. The sweep midpoint and
ODB setpoint were both 8.803585 GHz. The conditional association
documents stored measurement identity. Operational applicability still
depends on the sweep-time routing and mode selection.

| Mode | Session | Local sweep time on 3 December | Resonance (GHz) | Loaded Q | Relative residual per degree of freedom | Campaign evidence |
| --- | --- | --- | ---: | ---: | ---: | --- |
| TM010 | `396bd5ddbb3d5885` | 20:16:16–20:17:37 | 8.761493364 | 19,004 | 2.983 | Unassigned |
| TM011 | `4f6515102b8f6612` | 20:18:14–20:19:35 | 8.803584142 | 19,124 | 2.045 | Unassigned |
| TM012 | `b1ff0f9c7cfb3641` | 20:19:56–20:21:17 | 8.856688093 | 10,277 | 1.091 | Unassigned |
| TM011 | `927bcdf9404b3b61` | 20:27:02–20:28:23 | 8.803583894 | 19,145 | 2.152 | Unassigned |
| TM011 | `3fad3c30f5e04c06` | 20:32:54–20:34:15 | 8.803583774 | 20,621 | 1.791 | Conditional at Run 05000 BOR |

SubRun47 ended at 19:06:46 UTC. Under the Rome timestamp interpretation
these sweeps fall between that EOR and the Run 05000 BOR. The Rome
clock is independently witnessed for the last TM011 session.
The other rows retain both timestamp interpretations in
`calibration_provenance.json`. This file also records the exact
frequency ranges, trace hashes, ODB content match, fit diagnostics and
BOR changes. The first TM010 candidate passed the Phase C numerical
criteria and lies close to the residual cut. Its association remains
unassigned. Run 05001 changes routing and LO, so the first-run
association supplies no interval-wide calibration. The filter keeps
the provisional 2 µs impulse at each run's recorded nominal digital
coordinate. Trigger and coincidence counts describe the search output.

## Commissioning and restart

The runtime is
`/home/mazzitel/HFGW/analysis-runtime/root-v32/run05000-05205/`. The
scheduler holds the campaign lock, reconciles each attempt by its exact
ClassAd and writes state before submitting. It counts every unconfirmed
transfer against a two-operation admission cap. A worker releases its
permit only after staging and checking the RAW size and BOR digest.
Unknown submission outcomes and held or failed jobs stop admission.
Authentication challenge diagnostics are kept in the attempt directory.
The known pre-reconstruction bootstrap failure has a one-time retry
path that requires a different bundle and a conclusively failed cluster.

The eight Stage A selections include the configuration boundary and
span the eligible interval. Only successful reconstruction, EOR
matching, per-retained-waveform validation against MIDAS and returned
ROOT SHA-256 verification unlock Stage B. Each job requests one CPU and a scratch reservation based on the
compressed input plus a scaled byte-plane cap and margin. The first
pilot requested 2.5 GB RAM. Future admissions request 4 GB to preserve
memory headroom and avoid placing two v3.2 jobs on a 6 GB worker. Byte-plane is the default from the
01429 benchmark, where it reduced ADC cache peak by 1.078 GB while
preserving the ADC words. Stage C requires measured archive-I/O review
and a current capacity check before increasing the ceiling to 24.
Resource requests should be compared with the campaign receipts.

A validated result can be copied to the isolated namespace
`flash/analysis/users/mazzitel/experimental/root-v32/run05000-05205`.
Publications are serialized and use a unique attempt directory. The
publisher checks exclusive creation and verifies the copied size and
SHA-256 before writing the publication receipt. The receipt marks a
complete publication. A conflicting or partial copy is retained for
inspection and cannot be overwritten by the publisher.

Stop the foreground scheduler to halt admission. Already accepted jobs
retain their Condor identity and may finish. Use the same runtime and
bundle to reconcile on restart. The worker and audit produce no writes
to the official reconstruction logbook. Keep the attempt directories
and receipts through any software rollback.

## Live commissioning status on 4 December 2026

The pilot selected Runs 05000, 05001, 05051, 05077, 05103, 05128,
05154 and 05205. The first two jobs were accepted as 8519 and 8520.
They staged RAW and then exited before reconstruction because the
worker's Python executable path was empty. After their terminal
failures were reconciled, the corrected source bundle at
`c19bc4b` used an absolute interpreter path.

The eight current clusters are 8524, 8525, 8526, 8527, 8532, 8533,
8534 and 8535 in run order. All staged RAW. At 14:24 CET all had
entered starter reconnection on four offload hosts. The queue retains
their assigned ClusterIds. They continue to occupy eight slots and
admission is paused. The cause of the starter disconnections is
unconfirmed. Condor advertised 94 unclaimed slots during the pilot,
which did not establish the health of the assigned workers.
The snapshot recorded up to 20,000,000 KiB of reported job disk
usage including compressed RAW. No held cluster or validated
production-scale result was observed at that point.

The commissioning recommendation is **NO-GO for routine parallel
production** while the starter disconnects and Stage A validation
remain unresolved. Zero products have been accepted for publication.
The access and exclusive-create probe in the experimental archive
succeeded. There is no measured campaign throughput or validated
cross-run scientific comparison at this checkpoint. The same-run
v3.1 production files were unavailable during the preflight. Existing
tests and the reference benchmark cover native schema round-trip and
waveform preservation. The real pilot's independent waveform and EOR
checks remain pending.

The input inventory represents 1.96 TB of compressed RAW. Using the
Run 01429 cold byte-plane benchmark for planning gives roughly 40 CPU
hours and 38 GB of output for 205 inputs, conditional on comparable
run sizes and output rates. This excludes the pilot waveform audit,
transfer, retries and publication readback. A concurrency ceiling of
16 remains gated on full Stage A validation. The 24-job ceiling
also requires measured archive-I/O evidence.

The finite scheduler, serialized publisher and reporting process use
`campaign.log`, `publication.log`, and `report.log` in the
runtime. The report follows campaign and publication completion.
The current ClassAds are in `condor_reconnect_snapshot.json`. The
checkpoint summary uses only validated products. Existing cluster
IDs remain the authoritative recovery keys.

## Reproduction

Run from the experimental worktree on the submit host. Bind the
dependency directory and bundle commit recorded in the runtime and
verify the bundle's SHA256SUMS before submission.

```bash
runtime=/home/mazzitel/HFGW/analysis-runtime/root-v32/run05000-05205
raw=/home/mazzitel/flash-data/data/LNF
vna=/home/mazzitel/HFGW/analysis-work/vna-phase-c-refresh-20261204
export PYTHONPATH="/tmp/flash-v32-results/deps:/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages"
python3 -m unittest discover -s campaign/root_v32
PYTHONPATH="$PYTHONPATH:$PWD/examples" python3 -m unittest discover -s examples -p 'test_iq_v32*.py'
python3 campaign/root_v32/inventory.py "$raw" /tmp/fresh-root-v32-inventory.json
python3 campaign/root_v32/calibration.py "$runtime/inventory.json" "$vna" /tmp/fresh-root-v32-calibration.json
python3 campaign/root_v32/schedule.py "$runtime" --status
python3 campaign/root_v32/publish.py "$runtime" --limit 1
python3 campaign/root_v32/summarize.py "$runtime" /tmp/fresh-root-v32-science
```
