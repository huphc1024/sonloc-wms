"""Synthetic Git blobs and a transaction-aware fake only. No PostgreSQL connections."""

from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from db import migration_runner as runner
from db import schema_manifest


SCHEMA = b"CREATE TABLE demo (id int);\n"
TAIL = b"INSERT INTO demo VALUES (1);\n"
BASE = runner.Checks("catalog0", "data0", "history0")
AFTER = runner.Checks("catalog1", "data1", "history1")


class Database:
    empty = True
    rows = None
    busy = False
    fail = None
    lose_commit = False

    def __init__(self):
        self.writes = []
        self.applied = []
        self.sessions = []

    def connect(self):
        session = Session(self)
        self.sessions.append(session)
        return session


class Session:
    locked = False
    closed = False
    readonly = True
    description = [("result", 16)]

    def __init__(self, db):
        self.db = db

    def set_client_encoding(self, encoding):
        assert encoding == "UTF8"

    def set_session(self, readonly, **kwargs):
        self.readonly = readonly

    def cursor(self):
        return nullcontext(self)

    def close(self):
        self.closed = True
        self.locked = False

    def __enter__(self):
        db = self.db
        self.rows = None if db.rows is None else db.rows.copy()
        self.sql = []
        return self

    def __exit__(self, error, *args):
        if error or self.readonly:
            return
        self.db.rows = self.rows
        self.db.empty = False
        self.db.applied.extend(self.sql)
        if self.db.lose_commit:
            self.db.lose_commit = False
            raise ConnectionError("commit acknowledgement lost")

    def execute(self, query, values=None):
        assert not self.closed
        if query == runner.LOCK:
            assert self.readonly
            self.locked = not self.db.busy
            self.result = [(self.locked,)]
            return
        assert self.locked
        if query == runner.STATE:
            self.result = [(self.rows is not None, self.db.empty)]
        elif query == runner.READ:
            self.result = self.rows
        elif isinstance(query, bytes) or query in (runner.CREATE, runner.INSERT):
            assert not self.readonly
            self.db.writes.append(query)
            if query == runner.CREATE:
                assert self.rows is None
                self.rows = []
            elif query == runner.INSERT:
                self.rows.append(values)
            else:
                self.sql.append(query)
        elif query == runner.SETTINGS:
            pass
        elif query == runner.LEDGER_SHAPE or query in (
            "empty", "catalog0", "data0", "history0", "catalog1", "data1", "history1"
        ):
            self.result = [(query != self.db.fail,)]
        else:
            raise AssertionError(query)

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result[0]


class MigrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Database()
        self.directory = self.root / "db"
        self.tail = self.directory / "migrations/009_tail.sql"
        self.tail.parent.mkdir(parents=True)
        self.manifest = self.directory / "schema_manifest.json"
        self.git("init", "-q")
        (self.directory / "schema.sql").write_bytes(SCHEMA)
        (self.tail.parent / "008_old.sql").write_bytes(b"BEGIN; COMMIT;")
        self.tail.write_bytes(TAIL)
        self.save()
        self.profile = runner.Profile("fixture", self.revision, "snapshot", 8,
                                      "review-1", BASE, {9: AFTER}, "empty")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), "-c",
            "core.autocrlf=false", "-c", "user.name=Fixture", "-c",
            "user.email=fixture@example.invalid", *args]).decode().strip()

    def save(self, regenerate=True):
        if regenerate:
            manifest = schema_manifest.build_manifest(schema_manifest.worktree_files(self.directory))
            self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        self.git("add", "db")
        self.git("commit", "-qm", "fixture", "--no-gpg-sign")
        self.revision = self.git("rev-parse", "HEAD")

    def invoke(self, *, approve=True, dry=False, profiles=None):
        with patch.object(runner, "PROFILES", (self.profile,) if profiles is None else profiles):
            return runner.run(self.db.connect, self.revision, "fixture", dry_run=dry,
                              approve_baseline="fixture" if approve else None, db_dir=self.directory)

    def test_pinned_raw_bytes_read_only_plan_and_rerun(self):
        self.manifest.write_bytes(b"broken checkout")
        self.tail.write_bytes(TAIL.replace(b"\n", b"\r\n"))
        (self.directory / "schema.sql").write_bytes(b"wrong")
        plan = self.invoke(dry=True)
        self.assertEqual(["snapshot", "covered", "executed"], [e.status for e in plan])
        self.assertFalse(self.db.writes)
        self.assertTrue(self.db.sessions[-1].readonly)
        self.assertEqual(plan, self.invoke())
        self.assertEqual([SCHEMA, TAIL], self.db.applied)
        self.db.writes.clear()
        self.assertEqual((), self.invoke(approve=False))
        self.assertFalse(self.db.writes)
        self.assertTrue(all(s.closed for s in self.db.sessions))

    def test_source_drift_before_connect(self):
        self.tail.write_bytes(TAIL + b" ")
        self.save(regenerate=False)
        with self.assertRaisesRegex(runner.Blocked, "modified migration"):
            self.invoke()
        self.revision = "HEAD"
        with self.assertRaisesRegex(runner.Blocked, "full trusted"):
            self.invoke()
        self.assertFalse(self.db.sessions)

    def test_missing_ambiguous_or_incomplete_profile(self):
        for profiles in ((), (self.profile,) * 2, (replace(self.profile, tail={}),),
                         (replace(self.profile, baseline=replace(BASE, history="")),)):
            with self.assertRaises(runner.Blocked):
                self.invoke(profiles=profiles)
        self.assertFalse(self.db.sessions)

    def test_lock_or_unapproved_baseline(self):
        self.db.busy = True
        with self.assertRaisesRegex(runner.Blocked, "lock"):
            self.invoke()
        self.assertTrue(self.db.sessions[-1].closed)
        self.db.busy = False
        with self.assertRaisesRegex(runner.Blocked, "approval"):
            self.invoke(approve=False)
        self.db.empty = False
        with self.assertRaisesRegex(runner.Blocked, "incompatible"):
            self.invoke()
        self.assertFalse(self.db.writes)

    def test_adoption_requires_independent_history_and_data(self):
        self.db.empty = False
        self.profile = replace(self.profile, origin="adopted")
        for failure in ("catalog0", "data0", "history0"):
            self.db.fail = failure
            with self.assertRaises(runner.Blocked):
                self.invoke()
        self.assertFalse(self.db.writes)
        self.db.fail = None
        self.invoke()
        self.assertEqual([TAIL], self.db.applied)
        self.assertEqual(["adopted", "covered", "executed"], [r[3] for r in self.db.rows])

    def test_validation_rollback_and_resume(self):
        self.db.fail = "data0"
        with self.assertRaises(runner.Blocked):
            self.invoke()
        self.assertIsNone(self.db.rows)
        self.assertEqual([], self.db.applied)
        self.db.fail = "data1"
        with self.assertRaises(runner.Blocked):
            self.invoke()
        self.assertEqual([SCHEMA], self.db.applied)
        self.assertEqual(2, len(self.db.rows))
        self.db.fail = None
        self.assertEqual([9], [e.identifier for e in self.invoke(approve=False)])
        self.assertEqual([SCHEMA, TAIL], self.db.applied)

    def test_lost_commit_reads_prefix_on_new_session(self):
        self.db.lose_commit = True
        with self.assertRaises(ConnectionError):
            self.invoke()
        self.invoke(approve=False)
        self.assertEqual([SCHEMA, TAIL], self.db.applied)

    def test_partial_unknown_drift_and_wrong_status(self):
        self.invoke()
        self.db.writes.clear()
        rows = self.db.rows
        for bad in ([], rows[:1], rows[::2], rows + [rows[-1]],
                    rows[:1] + [rows[1][:3] + ("executed",) + rows[1][4:]],
                    rows[:2] + [rows[2][:2] + ("wrong",) + rows[2][3:]]):
            self.db.rows = bad
            with self.assertRaisesRegex(runner.Blocked, "prefix"):
                self.invoke()
        self.db.rows = rows
        self.db.fail = runner.LEDGER_SHAPE
        with self.assertRaisesRegex(runner.Blocked, "ledger table"):
            self.invoke()
        self.db.fail = "catalog1"
        with self.assertRaisesRegex(runner.Blocked, "catalog"):
            self.invoke()
        self.assertFalse(self.db.writes)

    def test_reject_session_changes_and_unsupported_statements(self):
        entry = runner.Entry(9, "009_tail.sql", "digest", "executed")
        for sql in (b"SET statement_timeout = 0; BEGIN;", b"END;", b"DO $$BEGIN END$$;",
                    b"INSERT INTO demo VALUES(1);\x00", b"-- empty"):
            with self.assertRaises(runner.Blocked):
                runner._preflight(runner.Step((entry,), sql, AFTER))

    def test_functions_and_triggers_are_only_allowed_in_approved_snapshot(self):
        snapshot = runner.Entry(-1, "schema.sql", "digest", "snapshot")
        tail = runner.Entry(9, "009_tail.sql", "digest", "executed")
        declarations = (
            b"CREATE FUNCTION demo_fn() RETURNS trigger LANGUAGE plpgsql "
            b"AS $$BEGIN RETURN NEW; END$$;",
            b"CREATE TRIGGER demo_trg BEFORE INSERT ON demo "
            b"FOR EACH ROW EXECUTE FUNCTION demo_fn();",
        )
        runner._preflight(runner.Step((snapshot,), b" ".join(declarations), AFTER))
        for sql in declarations:
            with self.assertRaisesRegex(runner.Blocked, "unsupported"):
                runner._preflight(runner.Step((tail,), sql, AFTER))

    def test_snapshot_only_records_snapshot_without_marking_migrations_covered(self):
        self.profile = replace(self.profile, covered_through=None, tail={}, snapshot_only=True)
        plan = self.invoke(dry=True)
        self.assertEqual([(-1, "snapshot")], [(entry.identifier, entry.status) for entry in plan])
        self.assertFalse(self.db.writes)
        self.assertEqual(plan, self.invoke())
        self.assertEqual([SCHEMA], self.db.applied)
        self.assertEqual(1, len(self.db.rows))
        self.assertEqual((), self.invoke(approve=False))

    def test_snapshot_only_rejects_adoption_and_history_claims(self):
        manifest = schema_manifest.build_manifest(schema_manifest.worktree_files(self.directory))
        profile = replace(self.profile, covered_through=None, tail={}, snapshot_only=True)
        for change in ({"origin": "adopted"}, {"covered_through": 8}, {"tail": {9: AFTER}}):
            with self.assertRaisesRegex(runner.Blocked, "snapshot-only"):
                runner._prepare(replace(profile, **change), manifest)

    def test_reject_wrappers_before_snapshot(self):
        self.tail.write_bytes(b"/* comment */ BeGiN; INSERT INTO demo VALUES(1); COMMIT;")
        self.save()
        self.profile = replace(self.profile, revision=self.revision)
        for dry in (True, False):
            with self.assertRaisesRegex(runner.Blocked, "TransactionStmt"):
                self.invoke(dry=dry)
        self.assertFalse(self.db.writes)

    def test_historical_blockers_even_with_tail_check(self):
        manifest = schema_manifest.build_manifest(schema_manifest.worktree_files(self.directory))
        for identifier in (20, 59, 91, 93):
            manifest["migrations"][1]["id"] = identifier
            with self.assertRaisesRegex(runner.Blocked, "unsupported migration"):
                runner._prepare(replace(self.profile, tail={identifier: AFTER}), manifest)
