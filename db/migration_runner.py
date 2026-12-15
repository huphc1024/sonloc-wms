"""Local PostgreSQL runner. See migration_runner.md for the profile trust boundary."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess

from . import schema_manifest, wms_pilot_baseline


class Blocked(ValueError):
    """No safe plan for this source, profile or database state."""


@dataclass(frozen=True)
class Checks:
    catalog: str
    data: str
    history: str


@dataclass(frozen=True)
class Profile:
    name: str
    revision: str
    origin: str  # snapshot or adopted
    covered_through: int | None  # None covers no migrations
    evidence: str
    baseline: Checks
    # An entry explicitly allows this revision's SQL and defines its postconditions.
    tail: dict[int, Checks]
    empty_check: str = ""
    snapshot_only: bool = False


# This profile records only the fresh snapshot. Existing databases require independent adoption evidence.
PROFILES: tuple[Profile, ...] = (
    Profile(
        name=wms_pilot_baseline.PROFILE_NAME,
        revision=wms_pilot_baseline.SOURCE_REVISION,
        origin="snapshot",
        covered_through=None,
        evidence=wms_pilot_baseline.EVIDENCE,
        baseline=Checks(wms_pilot_baseline.CATALOG, wms_pilot_baseline.DATA, wms_pilot_baseline.HISTORY),
        tail={},
        empty_check=wms_pilot_baseline.EMPTY,
        snapshot_only=True,
    ),
)


@dataclass(frozen=True)
class Entry:
    identifier: int
    filename: str
    digest: str
    status: str


@dataclass(frozen=True)
class Step:
    entries: tuple[Entry, ...]
    sql: bytes | None
    checks: Checks


def _source(db_dir, revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise Blocked("a full trusted Git commit SHA is required")

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(db_dir.parent), *args],
            stderr=subprocess.PIPE,
        )

    if git("cat-file", "-t", revision).strip() != b"commit":
        raise Blocked("expected a commit")
    tree = git("rev-parse", "--verify", revision + "^{tree}").strip().decode("ascii")
    expected = json.loads(git("cat-file", "blob", f"{tree}:{db_dir.name}/schema_manifest.json"))
    files = dict(schema_manifest.git_files(db_dir, tree))
    actual = schema_manifest.build_manifest(files.items())
    drift = schema_manifest.check_manifest(expected, actual)
    if drift or expected != actual:
        raise Blocked(", ".join(drift) or "noncanonical manifest")
    return actual, files


def _preflight(step):
    if not step.sql:
        raise Blocked("empty SQL")
    try:
        from pglast import parse_sql
        from pglast.parser import ParseError
    except ImportError as exc:
        raise Blocked("SQL preflight requires pglast 7.25") from exc

    # This is an additional guard on reviewed blobs, not a sandbox for arbitrary SQL.
    allowed = {
        "CreateStmt", "IndexStmt", "AlterTableStmt", "InsertStmt", "UpdateStmt",
        "DeleteStmt", "CommentStmt", "CreateExtensionStmt", "CreateSeqStmt",
    }
    # Only the approved bootstrap snapshot can install functions and triggers.
    first_entry = step.entries[0]
    if first_entry.identifier == -1 and first_entry.status == "snapshot":
        allowed.update(("CreateFunctionStmt", "CreateTrigStmt"))
    try:
        if b"\0" in step.sql:
            raise Blocked("NUL in SQL")
        statements = parse_sql(step.sql.decode("utf-8"))
    except (UnicodeError, ParseError) as exc:
        raise Blocked(f"invalid SQL in {step.entries[0].filename}") from exc
    if not statements:
        raise Blocked("empty SQL")
    for statement in statements:
        kind = type(statement.stmt).__name__
        if kind not in allowed:
            raise Blocked(f"{step.entries[0].filename}: unsupported {kind}")


LOCK = "SELECT pg_catalog.pg_try_advisory_lock(1397509453, 8)"
SETTINGS = """
SET LOCAL search_path = public, pg_temp;
SET LOCAL standard_conforming_strings = on
"""
STATE = """
SELECT pg_catalog.to_regclass('public.wms_migration_ledger') IS NOT NULL,
       NOT EXISTS (SELECT FROM pg_catalog.pg_namespace
                   WHERE nspname NOT IN ('public', 'information_schema')
                     AND nspname !~ '^pg_')
       AND NOT EXISTS (SELECT FROM pg_catalog.pg_depend
                       WHERE refclassid = 'pg_catalog.pg_namespace'::regclass
                         AND refobjid = 'public'::regnamespace)
"""
CREATE = """
CREATE TABLE public.wms_migration_ledger (
    id bigint PRIMARY KEY, filename text NOT NULL, sha256 text NOT NULL,
    status text NOT NULL CHECK (status IN ('snapshot','adopted','covered','executed')),
    profile text NOT NULL, revision text NOT NULL, evidence text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
LEDGER_SHAPE = """
SELECT relkind = 'r' AND relpersistence = 'p' AND NOT relrowsecurity
       AND NOT relhasrules AND NOT relhastriggers AND NOT relhassubclass
       AND NOT relispartition
       AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits WHERE inhrelid = c.oid)
       AND EXISTS (SELECT FROM pg_catalog.pg_constraint
                   WHERE conrelid = c.oid AND contype = 'p' AND conkey = ARRAY[1]::smallint[])
       AND (SELECT bool_and(attnotnull AND NOT attisdropped)
                   AND array_agg(attname::text ORDER BY attnum) =
                       ARRAY['id','filename','sha256','status','profile','revision','evidence','recorded_at']
                   AND array_agg(atttypid ORDER BY attnum) =
                       ARRAY[20,25,25,25,25,25,25,1184]::oid[]
            FROM pg_catalog.pg_attribute WHERE attrelid = c.oid AND attnum > 0)
FROM pg_catalog.pg_class c WHERE c.oid = 'public.wms_migration_ledger'::regclass
"""
READ = """
SELECT id, filename, sha256, status, profile, revision, evidence
FROM ONLY public.wms_migration_ledger ORDER BY id
"""
INSERT = """
INSERT INTO public.wms_migration_ledger
    (id, filename, sha256, status, profile, revision, evidence)
VALUES (%s, %s, %s, %s, %s, %s, %s)
"""


def _require(cursor, query, label):
    cursor.execute(query)
    if cursor.fetchall() != [(True,)] or cursor.description[0][1] != 16:  # PostgreSQL bool
        raise Blocked(f"{label} validation failed")


def _validate(cursor, checks):
    for name in ("catalog", "data", "history"):
        _require(cursor, getattr(checks, name), name)


def _rows(profile, entries):
    return [(e.identifier, e.filename, e.digest, e.status,
             profile.name, profile.revision, profile.evidence) for e in entries]


def _inspect(cursor, profile, entries, covered, approval):
    cursor.execute(STATE)
    exists, empty = cursor.fetchone()
    if not exists:
        if approval != profile.name:
            raise Blocked("missing ledger: explicit baseline approval required")
        if empty and profile.origin == "snapshot":
            _require(cursor, profile.empty_check, "empty database")
        elif not empty and profile.origin == "adopted":
            _validate(cursor, profile.baseline)
        else:
            raise Blocked("database state incompatible with baseline")
        return 0

    _require(cursor, LEDGER_SHAPE, "ledger table")
    cursor.execute(READ)
    rows = cursor.fetchall()
    size = len(rows)
    if size < covered or rows != _rows(profile, entries[:size]):
        raise Blocked("unknown, partial or mismatched ledger prefix")
    checks = profile.baseline if size == covered else profile.tail[entries[size - 1].identifier]
    _validate(cursor, checks)
    return size


def _prepare(profile, manifest):
    schema = manifest["schema"]
    migrations = manifest["migrations"]
    ids = [item["id"] for item in migrations]
    last = profile.covered_through
    if (profile.origin not in ("snapshot", "adopted") or not profile.evidence.strip()
            or not profile.name.strip() or (last is not None and last not in ids)
            or (profile.origin == "snapshot" and not profile.empty_check.strip())):
        raise Blocked("incomplete baseline evidence")
    for checks in (profile.baseline, *profile.tail.values()):
        if not all(q.strip() for q in (checks.catalog, checks.data, checks.history)):
            raise Blocked("missing validation evidence")
    entries = [Entry(-1, schema["filename"], schema["sha256"], profile.origin)]
    if profile.snapshot_only:
        if profile.origin != "snapshot" or last is not None or profile.tail:
            raise Blocked("snapshot-only profile cannot adopt or claim migrations")
        return tuple(entries), 1

    covered = 1 if last is None else ids.index(last) + 2
    for pos, item in enumerate(migrations, 1):
        identifier = item["id"]
        if pos >= covered:
            if identifier in (20, 59, 91, 93) or identifier not in profile.tail:
                raise Blocked(f"unsupported migration {item['filename']}")
        entries.append(Entry(identifier, item["filename"], item["sha256"],
                             "covered" if pos < covered else "executed"))
    if set(profile.tail) != set(ids[covered - 1:]):
        raise Blocked("unexpected tail approvals")
    return tuple(entries), covered


def run(connect, revision, profile_name, *, approve_baseline=None, dry_run=True,
        db_dir=Path(__file__).resolve().parent):
    """Use a fresh, dedicated psycopg2 connection. Return planned entries or raise."""
    manifest, files = _source(db_dir, revision)
    matches = [p for p in PROFILES if (p.revision, p.name) == (revision, profile_name)]
    if len(matches) != 1:
        raise Blocked("missing or ambiguous approved profile for this revision")
    profile = matches[0]
    entries, covered = _prepare(profile, manifest)

    with closing(connect()) as connection:
        connection.set_client_encoding("UTF8")
        connection.set_session(readonly=True, autocommit=False, isolation_level="REPEATABLE READ")
        with connection.cursor() as cursor:
            # End the lock transaction so the state snapshot starts after acquisition.
            with connection:
                _require(cursor, LOCK, "session lock")
            with connection:
                cursor.execute(SETTINGS)
                size = _inspect(cursor, profile, entries, covered, approve_baseline)

            steps = []
            if not size:
                sql = files["schema.sql"] if profile.origin == "snapshot" else None
                steps.append(Step(entries[:covered], sql, profile.baseline))
            for entry in entries[max(size, covered):]:
                steps.append(Step((entry,), files["migrations/" + entry.filename],
                                  profile.tail[entry.identifier]))
            for step in steps:
                if step.sql is not None:
                    _preflight(step)

            pending = entries[size:]
            if dry_run is not False or not steps:
                return pending
            connection.set_session(readonly=False)
            for step in steps:
                with connection:
                    cursor.execute(SETTINGS)
                    if _inspect(cursor, profile, entries, covered, approve_baseline) != size:
                        raise Blocked("state changed after planning")
                    if step.sql is not None:
                        cursor.execute(step.sql)
                    if not size:
                        cursor.execute(CREATE)
                    for row in _rows(profile, step.entries):
                        cursor.execute(INSERT, row)
                    size += len(step.entries)
                    # Read back the exact prefix and validate before committing.
                    if _inspect(cursor, profile, entries, covered, approve_baseline) != size:
                        raise Blocked("ledger write failed")
            return pending
