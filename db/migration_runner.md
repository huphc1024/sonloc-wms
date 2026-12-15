# Local PostgreSQL migration runner

Use Python 3.10+ and install `pglast==7.25` in an isolated environment.
Run `python -B -m unittest db.tests.test_migration_runner db.tests.test_schema_manifest`
from the repository root. Tests need Git and use synthetic files and fake sessions.

The entry point is `db.migration_runner.run(connect, revision, profile_name)`.
Pass a factory for a fresh, dedicated local psycopg2 2.9 connection to an isolated
target. The runner closes it to release the advisory lock. Do not use a pool,
transaction proxy, existing session or concurrent schema writers. All writers
must respect the same session lock. Use a trusted database owner and restrict
write access to the ledger and public schema.

The default dry run returns pending entries with their proposed statuses.
Both modes require `approve_baseline=profile_name` to initialize a missing ledger.
Only `dry_run=False` enables writes. A blocker or database error stops the run.
After a lost commit response, rerun from a fresh session to inspect the prefix.
Each migration commits separately, so earlier validated steps may persist.

## Approval boundary

`PROFILES` is intentionally empty. TP-007 pins the snapshot and 90 migrations
but supplies no approved history. No repository SQL is enabled. Review profiles
in code, independent of the input SQL tree. Pin a full commit, unique name,
evidence reference, origin, covered endpoint and exact tail. A new revision
requires review. A ledger pinned to another revision is blocked even for an
append-only change. Cross-revision adoption needs separate evidence and tooling.

Each check is trusted single-statement, side-effect-free SQL returning exactly
one boolean. Require cumulative catalog, data and independent history evidence
for the baseline and every permitted tail prefix. Bind evidence to the intended
target. History checks must not infer prior execution from the catalog or the
new ledger. For adoption they must also work before ledger creation. For a
snapshot supply an additional empty-target check covering objects and extensions
specific to the approved template. The generic namespace check alone is insufficient.

Ledger ID -1 records the snapshot identity and origin. Adoption records the
reference hash without executing the snapshot. Covered IDs never run. Only
tail files actually applied by the runner receive executed status. Review every
allowed statement for transactional safety and side effects, including triggers,
functions and sequences. The parser rejects transaction control, session changes
and statement types outside the narrow allowlist. The approved bootstrap snapshot
can declare functions and triggers. Tail migrations still use the existing
allowlist. Profile review must assess what snapshot functions and triggers do. Never strip wrappers or split SQL to bypass a blocker.

TP-004 requires reconciliation of 008 prerequisites, missing seeds 009-010,
defaults 020-025, data 026/074, function 057 and FKs 058-059. Replay of 020
(mid-file commit), 059 (session timeout), 091 (unique index divergence) and
093 (conditional backfill) is explicitly blocked. Coverage requires separate
evidence for their effects. Independent PostgreSQL testing is required before
approving any real profile.
