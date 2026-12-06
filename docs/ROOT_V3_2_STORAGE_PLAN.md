# Run 3 ROOT storage and migration plan

The canonical GPFS namespace for v3.2 will be
`analysis/autoreco/Run3/v3.2/`. Reserve one canonical
`runNNNNN_iq_v3.2.root` per run and a sibling
`runNNNNN_iq_v3.2.publication.json` commit marker. Store the waveform
policy in the receipt and ROOT retention metadata. Keep FULL as the
default and require an explicit COMPACT selection. A policy change
after publication requires a separately approved replacement policy.
Keep development and alternate products in the experimental attempt
namespace. Use separate destination configuration and write permissions
for canonical promotion.

## Canonical publication changes

- Add a dedicated v3.2 promotion entry point with a fixed versioned
  destination and a per-run lock covering lookup, promotion and receipt
  reconciliation. Keep the existing experimental publisher separate.
- Require a successful exact attempt and complete, validated output.
  Verify run, attempt, worker exit, software and configuration identity,
  RAW checksum and EOR, native dataset compatibility, ordered Burst
  science and policy-specific waveform/reference validation. Check the
  declared policy against both the worker receipt and ROOT schema.
- Stage the ROOT and receipt under unique hidden names on the destination
  filesystem. Verify the staged ROOT size and SHA-256 by readback.
  Atomically promote the complete ROOT with a backend-tested
  no-overwrite operation. Verify the final object identity, then atomically
  install the receipt as the commit marker. Readers require the matching
  receipt before treating a ROOT as published. Each promotion is atomic,
  and the receipt defines visibility of the two-file publication.
- Record run, attempt and job identity, software commit and bundle,
  configuration digest, RAW URI and checksum, ROOT size and SHA-256,
  native and extension schema, FULL or COMPACT policy and validation
  evidence in the receipt. Exact retries are idempotent. Conflicting
  files or receipts stop promotion. Reconcile a ROOT without a receipt
  against the durable promotion journal and verified digest before
  installing the missing receipt.
- Test the actual native GPFS or authorized storage endpoint for atomic
  no-overwrite promotion, including concurrent writers and interruption
  before receipt installation. The existing experimental publisher
  streams directly to its final filename; its exclusive create alone
  does not prevent partial visibility. The v3.1 GFAL staging and rename
  implementation is a reference. Verify semantics for the chosen backend;
  the submit-host archive view is an rclone FUSE mount.

## v3.1 consumer audit

The archive listing showed 4,047 flat v3.1 ROOT filenames. Both version
subdirectories were absent on the mounted view. The audit covered the
official and experimental checkouts. External notebooks, scheduled jobs
outside the checked repositories, and other collaborators' consumers
remain to be inventoried.

| Consumer | Migration change and risk |
| --- | --- |
| Official `autoreco/run3_cycle.py` | Resolve v3.1 paths for existence checks, flat discovery, producer destination, persisted attempts and logbook reconciliation together. An exact URI comparison or flat scan can miss migrated products and admit duplicates. |
| `autoreco/run3_storage.py`, official worker and config | Centralize the version-aware destination used for GFAL URL construction, publication and verification. Honor already-pinned destination URIs for in-flight work and historical receipts. |
| Experimental `campaign/root_v32/compare_recovery.py` | Resolve the versioned v3.1 reference first with an explicit legacy fallback. When both exist, require identity agreement or stop validation. |
| `examples/analyze_iq_history.py` | Its directory globs are nonrecursive. Accept the versioned directory explicitly and deduplicate by run and version if both locations are supplied. |
| Temperature exporters and ROOT PSD macros under `examples/tool` or `examples/tools` | Update input directories, examples, saved invocations and reports. Readers accepting an explicit file path retain their interfaces. Flat legacy globs do not find nested files. |
| Logbook, receipts, runbooks and tests | Preserve original URI provenance. Verify compatibility for saved paths, duplicate prevention, rollback and old/new identity before changing any live pointer. |

## Staged v3.1 migration

1. Inventory files and checksums, reconcile run/logbook and archived
   receipt URIs, and identify external consumers and in-flight attempts.
   Freeze a manifest mapping flat paths to `Run3/v3.1/`.
2. In an isolated test namespace, exercise dual-path reads, conflict
   handling, v3.1-only globbing, duplicate prevention and rollback.
   Preserve stored historical URIs. Make the producer destination
   switch independent of reader rollout.
3. With separate approval, create the versioned namespace and copy
   verified products in batches. Keep flat files readable during the
   cutover. Match sizes and SHA-256 and reconcile manifest coverage.
   Compare discovery, run counts, reader output, and logbook behavior
   before switching defaults.
4. Switch the writer and reconciliation under the existing production
   lock after in-flight attempts are reconciled. Use the existing
   migration controls for any logbook pointer updates. Monitor both
   paths and retain the flat copy through a rollback window. Retire
   legacy paths only after consumer signoff and explicit approval.

This is a plan. Archive paths and production settings were left as found.

## Implemented promotion command

`campaign/root_v32/promote_canonical.py` is separate from the
experimental publisher. It requires a completed, validated experimental
attempt, both matching experimental receipts and the experimental
archive SHA-256. It reruns native and exact same-policy ROOT comparisons
against the official native reference and an independently approved
same-policy ROOT reference supplied with SHA-256. It checks worker
exit, policy, run, inventory configuration, software, RAW and EOR
identity, and the independent waveform audit count. Historical worker
receipts without an explicit waveform policy are treated as FULL.

The canonical writer accepts `--gpfs-root` only for an existing native
GPFS destination. Under a per-run lock it persists a hidden intent record,
installs a verified file via no-overwrite hard link, then installs the
public receipt last. Files and directory entries are synchronized.
The intent binds any interrupted publication to the same attempt, policy,
reference and output identity. Unknown or conflicting state stops writes.

Use `--validate-only` to exercise the scientific gate without a GPFS
destination. Set `PYTHONPATH` to the worker dependencies,
`examples` and `autoreco` before invoking the command. The experiment
remains the source of record.

Native GPFS qualification is pending. On an authorized GPFS scratch
directory, run `test_promote_canonical` with
`FLASH_V32_PROMOTION_TEST_DIR` pointing at that directory, and check
contention between clients on separate hosts before activating
canonical writes. Local XFS tests cover no-overwrite hard links,
conflicting writers, idempotency, digest rejection, and abrupt process
exit after the ROOT link and before the receipt.
