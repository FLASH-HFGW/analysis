# ROOT v3.2 Stage A recovery on 4 December 2026

All eight original Stage A jobs reached HOLD 26/0 on the site policy
“Second start not allowed.” Each made one start. The user logs record
event 022 with an unexpected socket close between the submit and execute
hosts, event 024 after the 2,400-second lease expired, and eviction code
1008. The policy prevented another start of each original job.

| Execute host | Clusters | Socket close CET |
| --- | --- | --- |
| offload-17561 | 8524, 8525 | 14:13:15 |
| offload-23140 | 8526, 8527 | 14:14:24 |
| offload-5874 | 8534, 8535 | 14:17:42 |
| offload-29988 | 8532, 8533 | 14:19:43 |

The paired closes on four execute hosts establish the execution failure
at the starter/shadow connection. User-side evidence leaves the reason
for the socket closures unresolved. The administrator correlation needs
the four starter and startd logs, the corresponding shadow logs, CCB and
network events, hypervisor or node lifecycle events, and kernel or cgroup
memory and I/O events around the timestamps above. Compare each host
pair and the later lease expiry times in the user logs.

The CEDAR input sandbox was approximately 4.7 MB per job. The 9.56–9.60
GB RAW acquisitions were staged directly by GFAL on the execute hosts,
with a campaign limit of two simultaneous downloads. Each original job
confirmed staging before its socket closed. The replacement target,
8525, reported 17,522,251 KiB of disk use against 30,408,704 KiB
allocated and recorded 1,266 MB RSS at its last sampled update.
Its output sandbox held no results directory. A Condor retrieval
returned the user event log and reported missing output files. This
sequence provides no evidence of input spool exhaustion or a failure
in the initial GFAL transfers.

The same acquisition completed the official v3.1 path as cluster 8514
on offload-21233 in 19 minutes 14 seconds, including its recorded output
transfer. Cluster 8666 also completed v3.1 on the pool. Cluster 8370
exited with code 1 and was held for output transfer, code 12/2, because
the execution point lacked publication.json. Its evidence establishes
a separate failure on offload-23140.

The controller reserves exactly one replacement after checking the
original attempt by exact ClassAd, confirming the lease-expiry eviction,
checking the archive for output, and preserving the original in HOLD.
The replacement for Run 05001 is cluster 8684. It uses 4 GB of memory
and excludes the four affected hosts. The worker keeps GFAL stage-in
and CEDAR result transfer. Its software bundle is unchanged. The
controller now recognizes the normal input-spool hold and handles a
missing reconnect counter during ordinary execution.

Stage A admission requires all of the following from the replacement.
The job must return a successful worker receipt, the v3.2 product
must pass EOR and independent retained-waveform validation, and all
native datasets must compare byte for byte with the official Run 05001
product. Publication then uses a unique experimental attempt directory
with a verified SHA-256 and receipt. Only after these checks may the
same controller authorize the other expired Stage A holds. The site
second-start protection and the original held clusters are preserved.

## Cluster 8684 diagnostic at 17:12 CET

Cluster 8684 started on offload-15388 at 16:26:04 CET. The schedd
recorded a starter-shadow disconnection at 17:08:25 and five reconnect
attempts by 17:12. The last reported lease renewal was 17:08:50,
with a 2,400-second lease. Exact attempt
`4af05eb07474408a9d5aad5a99c524aa` remained in the queue, with zero
completions, no matching history record, and no output transfer
statistics. The local attempt directory contained only input files.
There was no publication. The user event log and worker streams
were unavailable while the starter was unreachable.

The last resource update accounted for 709 seconds of user CPU,
125 seconds of system CPU, 3,974,152 KiB RSS and 16,658,001 KiB
scratch usage. The starter allocated 4,224 MB memory and 30,408,704
KiB scratch. RSS was close enough to the allocation to check the
cgroup peak and OOM counters. The snapshot by itself does not
establish an OOM kill. The retained collector ad was last heard
at 17:03:51 CET.

Both the official same-run job 8514 and cluster 8684 used Condor
spooling and staged RAW directly via GFAL. The official job used
one CPU, 4 GB of requested memory and 100 GiB of scratch on
offload-21233. It published ROOT from the worker and returned a
small status/receipt sandbox. The v3.2 replacement used one CPU,
4 GB of requested memory and 29 GiB of scratch on offload-15388.
It used a lossless deferred ADC cache to extend the native ROOT
product, required an independent retained-waveform audit, and
would return the ROOT and receipt via CEDAR for submit-side
comparison and publication. The replacement disconnected before
any reported CEDAR output transfer. Its input sandbox was about
4.7 MB, and GFAL RAW staging had finished.

Please correlate cluster 8684.0 at 17:08:25 CET on offload-15388
with the startd/starter logs, the access-point shadow and CCB logs,
host lifecycle and network records, and kernel or cgroup OOM
events. Confirm whether the starter and job survived, and whether
any output sandbox was retained. The same-run v3.1 success and
the original four paired socket closures bound the comparison.
The failure mode is loss of starter contact. Its underlying
host or transport cause remains unconfirmed.

The queue and history snapshot is in
`diagnosis-8684.KhsqA3Vt/` under the campaign runtime. The existing
single-job controller retains responsibility for validating and
publishing any returned result. Stage A admission remains closed.

## Memory audit at 17:22 CET

Cluster 8684 requested 4,096 MiB and received a 4,224 MiB slot. Its
last raw RSS sample was 3,974,152 KiB, about 3,881 MiB. Condor exposed
no memory-limit hold or OOM event. The eight original user logs
record 658–1,952 MB of memory use against 2,560 MB allocated.
Those are last reported samples, and the per-job and host OOM
counters were unavailable. Request the execute-point cgroup memory
limit, peak, OOM counters, and kernel log for offload-15388 at
17:08:25 CET and for the four original paired disconnects.

The deferred ADC cache reads and decompresses one frame at a time.
The replay keeps event-sized buffers, while threshold, coincidence
and serialization catalogs can grow with the full run. The waveform
audit also retained the entire six-channel ADC tree in memory before
independently decoding MIDAS. The audit now reads only the stored
ADC interval needed for each MIDAS block and compares the same
samples bit for bit. The evidence cannot assign 8684's last RSS to
a specific processing phase.

The next worker bundle can record phase timing, sampled process-tree
RSS, allocated scratch bytes and accessible cgroup v2 memory counters
in results/resources.json. It samples every two seconds and allocates
no data-sized telemetry arrays. Process-tree RSS can count shared
pages more than once. Scratch sampling can miss brief peaks and
tracks visible allocated files. The producer's existing exact cache
and spool accounting remains available in the reconstruction receipt.

At the checkpoint, 8684 was still reconnecting, with no history entry,
returned output or publication. The pool advertised a maximum slot
memory of 6,000 MiB and no slot suitable for an 8,192 MiB request.
A future controlled attempt requires conclusive termination and output
reconciliation for 8684 plus a compatible slot with at least 8,192
MiB RAM and the existing 29 GiB scratch reservation. No replacement
was submitted. The scope remains one reconstruction with full native
ROOT comparison and the independent waveform audit.

Evidence is in the campaign runtime under
memory-audit-8684.f9HADS2Z.
