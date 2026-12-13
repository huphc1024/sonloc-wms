import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from db import schema_manifest


class SchemaManifestTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_dir = Path(directory.name) / "db"
        self.migrations = self.db_dir / "migrations"
        self.migrations.mkdir(parents=True)
        self.schema = self.db_dir / "schema.sql"
        self.schema.write_bytes(b"-- schema\r\n")
        self.expected = self.db_dir / "schema_manifest.json"

    def run_cli(self, command, *args):
        return subprocess.run(
            [
                sys.executable, "-B", schema_manifest.__file__, command,
                "--db-dir", str(self.db_dir), *args,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def save_expected(self, *args):
        result = self.run_cli("generate", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.expected.exists())
        self.expected.write_text(result.stdout, encoding="utf-8")
        return json.loads(result.stdout)

    def test_generate_orders_numeric_ids_and_hashes_original_bytes(self):
        first = b"\xef\xbb\xbfSELECT 1;\r\n"
        second = b"SELECT 2;\n"
        (self.migrations / "10_second.sql").write_bytes(second)
        (self.migrations / "002_first.sql").write_bytes(first)
        (self.migrations / "README.md").write_bytes(b"ignored")
        manifest = self.save_expected()

        self.assertEqual(manifest["schema"], {
            "filename": "schema.sql",
            "sha256": hashlib.sha256(b"-- schema\r\n").hexdigest(),
        })
        self.assertEqual(manifest["migrations"], [
            {"id": 2, "filename": "002_first.sql", "sha256": hashlib.sha256(first).hexdigest()},
            {"id": 10, "filename": "10_second.sql", "sha256": hashlib.sha256(second).hexdigest()},
        ])
        checked = self.run_cli("check")
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_check_reports_drift_and_leaves_expected_manifest_unchanged(self):
        for name in ("001_old.sql", "003_removed.sql", "004_modified.sql"):
            (self.migrations / name).write_bytes(b"SELECT 1;\r\n")
        self.save_expected()
        expected_bytes = self.expected.read_bytes()

        self.schema.write_bytes(b"-- schema\n")
        (self.migrations / "001_old.sql").rename(self.migrations / "001_new.sql")
        (self.migrations / "002_added.sql").write_bytes(b"SELECT 2;\r\n")
        (self.migrations / "003_removed.sql").unlink()
        (self.migrations / "004_modified.sql").write_bytes(b"SELECT 1;\n")

        result = self.run_cli("check")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.splitlines(), [
            "modified schema snapshot: schema.sql",
            "renamed migration: 001_old.sql -> 001_new.sql",
            "added migration: 002_added.sql",
            "missing migration: 003_removed.sql",
            "modified migration: 004_modified.sql",
        ])
        self.assertEqual(self.expected.read_bytes(), expected_bytes)

        self.schema.unlink()
        result = self.run_cli("check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing schema snapshot: schema.sql", result.stderr)

    def test_duplicate_numeric_id_fails_generation_and_check(self):
        (self.migrations / "008_first.sql").write_bytes(b"SELECT 1;")
        self.save_expected()
        (self.migrations / "8_second.sql").write_bytes(b"SELECT 2;")

        for command in ("generate", "check"):
            with self.subTest(command=command):
                result = self.run_cli(command)
                self.assertEqual(result.returncode, 2)
                self.assertIn("duplicate migration ID 8: 008_first.sql, 8_second.sql", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_git_ref_hashes_committed_bytes_before_checkout_conversion(self):
        def git(*args):
            return subprocess.check_output(
                ["git", "-C", str(self.db_dir.parent), *args],
                stderr=subprocess.PIPE, text=True,
            )

        git("init", "--quiet")
        (self.db_dir.parent / ".gitattributes").write_bytes(b"*.sql text eol=crlf\n")
        (self.migrations / "001 test.txt").write_bytes(b"ignored")
        (self.migrations / "001_example migration.sql").write_bytes(b"SELECT 1;\r\n")
        git("-c", "core.safecrlf=false", "add", "--", ".gitattributes", "db")
        tree = git("write-tree").strip()

        manifest = self.save_expected("--git-ref", tree)
        self.assertEqual(manifest["schema"]["sha256"], hashlib.sha256(b"-- schema\n").hexdigest())
        self.assertEqual(manifest["migrations"], [{
            "id": 1,
            "filename": "001_example migration.sql",
            "sha256": hashlib.sha256(b"SELECT 1;\n").hexdigest(),
        }])
        checked = self.run_cli("check", "--git-ref", tree)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        worktree = self.run_cli("check")
        self.assertEqual(worktree.returncode, 1)
        self.assertIn("modified schema snapshot: schema.sql", worktree.stderr)
        self.assertIn("modified migration: 001_example migration.sql", worktree.stderr)


if __name__ == "__main__":
    unittest.main()
