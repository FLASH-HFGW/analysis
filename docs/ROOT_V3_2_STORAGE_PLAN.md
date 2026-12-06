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

## Production transfer and publication contract

**All production storage transfers use GFAL.** Use `gfal-copy` and the
appropriate `gfal-*` operations with the existing Run 3 DAVS endpoint,
Tier-1 bearer credential and certificate configuration. rclone FUSE
is for interactive inspection and testing only. Native GPFS mounts
are not required for publishing.

- Use the dedicated v3.2 promotion entry point with the fixed versioned
  destination and one authorized writer. Give only that writer's
  credential canonical write access. Every invocation uses the same
  durable local state directory and per-run lock. An existence check
  and a remote rename do not provide compare-and-swap protection against
  writers that bypass this lock.
- Require a successful exact attempt and complete, validated output.
  Verify run, attempt, worker exit, software and configuration identity,
  RAW checksum and EOR, native dataset compatibility, ordered Burst
  science and policy-specific waveform/reference validation. Check the
  declared policy against both the worker receipt and ROOT schema.
- Upload ROOT and receipt under unique hidden endpoint names using
  GFAL. Check transport size and Adler-32 and download each staged
  object with GFAL to confirm SHA-256. Under the writer lock, check
  destination absence before rename, read the final ROOT back, and
  promote the receipt last. Readers require a parseable matching
  receipt and verified object identity before accepting publication.
  Qualify actual rename visibility on the endpoint before activation.
- Record run, attempt and job identity, software commit and bundle,
  configuration digest, RAW URI and checksum, ROOT size and SHA-256,
  schemas, FULL or COMPACT policy and validation evidence in the
  receipt. Exact retries are idempotent. Conflicts stop promotion.
  A ROOT without a receipt requires a matching durable intent and
  verified digest before the receipt can be installed.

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

The writer uses the fixed DAVS `Run3/v3.2` endpoint. Its state and locks
live in `analysis-runtime/root-v32/canonical-publisher` on the existing
submit host. Provision this directory for the designated writer and
verify the canonical endpoint ACL before activation. Official reference
and experimental publication reads use GFAL in the validation gate.
Use `--validate-only` for the scientific gate without canonical writes.

The isolated test command is:

```bash
PYTHONPATH="/path/to/worker-dependencies:$PWD/examples:$PWD/autoreco" \
  python3.9 campaign/root_v32/promote_canonical.py --probe-endpoint > endpoint-report.json
```

Run it with the existing `_CONDOR_CREDS/t1.use` bearer credential
context. It writes tiny fixtures in a uniquely named subdirectory of
the experimental `.gfal-qualification` namespace, tests vacant and
occupied rename targets, reads back both outcomes, and reconciles a
ROOT-only fixture by installing its receipt last. It preserves those
fixtures as evidence. Verify that endpoint readers see complete objects
during promotion and confirm exclusive writer permissions before
accepting the report for canonical use. Local tests model both rejecting
and overwriting endpoints, validation failures, concurrent writers and
process interruption. An unauthenticated GFAL stat returned HTTP 401
and no Tier-1 bearer credential was available, so remote rename and
visibility semantics remain unverified. Canonical promotion remains
NO-GO.
