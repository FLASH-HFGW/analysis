# Full Run 3 ROOT v3.2 reprocessing

The project objective is to qualify ROOT v3.2, make it the official
Run 3 autoreconstruction version, and reprocess the full Run 3 dataset.
Keep v3.1 files, receipts, and release pointers available for rollback.
The canonical destination is `analysis/autoreco/Run3/v3.2/`. Production
storage transfers use GFAL exclusively. FULL remains the default while
COMPACT is evaluated across representative runs.

## Discovery snapshot

The read-only inventory at
`/home/mazzitel/HFGW/analysis-runtime/root-v32/run3-reprocessing-planning/discovery-20261206.json`
unions the live logbook with interactive RAW and flat v3.1 archive
listings, starting at the official minimum run 01148. It includes
4,068 observed run identities through 05240, 4,067 logbook runs,
4,055 RAW names, 4,047 flat v3.1 products and 4,048 discovery candidates.
Two candidates have no listed v3.1 reference. Twenty identities have
blocking discovery conditions. Counts by cause overlap. The manifest
has a verified SHA-256 sidecar. Remote RAW identities, per-run BOR
configuration and canonical v3.2 receipts are still unqualified.
Review identities with missing/ambiguous logbook rows or references
against the source of record. Never silently omit them.

## Qualification and campaign sequence

1. Run the authenticated isolated GFAL endpoint probe and qualify
   exclusive writer permissions and reader visibility. Finish the
   offload-753 two-slot diagnostic before a paired low-memory pilot.
   Pin exact software, dependencies, configuration and policy.
2. Run the separately authorized 05002/05050 COMPACT pilot with
   one active RAW stage-in and two single-CPU workers only after
   provisioning, cgroup and scratch qualification. Require exact native
   and Burst science, independent MIDAS waveform audit, successful
   output transfer, and verified publication receipts. Keep FULL where
   low-threshold waveforms are required.
3. Qualify the entire snapshot in bounded batches. Reconcile logbook
   run, filename, release, BOR and EOR; fetch authoritative GFAL stat
   and Adler-32; validate and pin configuration; check exact queue,
   history and canonical publication receipt. Cohort by acquisition
   configuration and representative RAW/scratch sizes. Establish
   independent references for the two candidates missing v3.1, and
   preserve per-policy reference validation.
4. Use a separate durable controller and ledger. Uniquely key the
   reconstruction by run, RAW URI and checksum, configuration/software
   and policy. Permit one canonical product per run. Persist an exact
   attempt and submit intent before Condor submission, reconcile queue
   and history after restart, and carry the same attempt through
   returned, validated and receipt-committed states. Stop on ambiguous
   submissions, conflicting checksums or archive state; retry only
   conclusively terminal attempts under a new ID with preserved evidence.
5. Start with two active workers, one GFAL RAW stage-in and one
   publisher, with explicit scratch and output backpressure. Keep the
   validated one-CPU profile and use lower memory only where cgroup and
   representative-run evidence supports it. Raise limits in bounded
   steps after measured pool, I/O, cgroup and spool performance.
   Count held or unresolved attempts as occupied.
6. Verify all releases and audit the complete manifest against canonical
   receipts. Shadow reader and logbook behavior using the versioned
   namespace. Approve a separate cutover under the production lock,
   retaining v3.1 and its pointers for rollback. Reconcile in-flight jobs
   before switching the official publisher. Apply an explicit default
   policy decision after multi-run science and resource review.

This plan does not admit jobs or change current production.
