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

TP-007 pins the snapshot and 90 migrations. The built-in WMS pilot profile allows
a fresh snapshot. Adoption and migration tails require separate profiles backed
by execution history. Review profiles in code, independent of the input SQL tree. Pin a full commit, unique name,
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


## WMS pilot fresh PG18

Profile `wms-pilot-fresh-pg18` installs the snapshot pinned to Git revision
`70e43fab223f71e36c4a2cf27d0fd021ad935b36`. The ledger receives one snapshot row
(ID `-1`). All 90 historical migration files are checksummed by the manifest
and remain outside this execution plan.

1. Create a dedicated UTF-8 PostgreSQL 18 database from `template0`. The database
   name must be `wms_pilot_<tenant>` and its owner role must have the same name.
   The role needs permission to install `pgcrypto` in that database.
2. After verifying the database is newly created, record its provenance as its
   owner. For tenant Alpha, run the following in the new database.

   ```sql
   COMMENT ON DATABASE wms_pilot_alpha IS 'TP-022 fresh snapshot: wms_pilot_alpha';
   ```

3. From the repository root, use a dedicated connection authenticated as that
   owner. Supply the DSN through your environment. The default call below is a
   dry run. After reviewing its single planned snapshot entry, repeat with
   `dry_run=False` to apply it.

   ```python
   import os

   import psycopg2

   from db.migration_runner import run
   from db.wms_pilot_baseline import PROFILE_NAME, SOURCE_REVISION

   def connect():
       return psycopg2.connect(os.environ["WMS_PILOT_BASELINE_DSN"])

   plan = run(connect, SOURCE_REVISION, PROFILE_NAME, approve_baseline=PROFILE_NAME)
   for entry in plan:
       print(entry.filename, entry.status)
   ```

4. Verify a repeat plan returns zero entries. Provision the first admin or
   import demo fixtures separately after successful bootstrap. Existing
   provisioned tenants remain on their existing bootstrap history.

The checks verify the target identity and provenance before execution, verify
the public table and trigger inventory, key index definitions and validated foreign keys, and
require the persistent singleton rows and baseline setting. The target database
comment remains part of the profile evidence on reruns. Customer DB upgrades,
adoption of existing databases and validation on PostgreSQL 16 require separate
evidence.
