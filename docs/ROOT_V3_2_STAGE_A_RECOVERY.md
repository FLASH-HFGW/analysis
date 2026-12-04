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
