#!/usr/bin/env python3
"""Generate or check SHA-256 hashes for the schema snapshot and migration files."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TypedDict


class SqlFile(TypedDict):
    filename: str
    sha256: str


class Migration(SqlFile):
    id: int


class Manifest(TypedDict):
    schema: SqlFile | None
    migrations: list[Migration]


def worktree_files(db_dir: Path) -> Iterator[tuple[str, bytes]]:
    schema = db_dir / "schema.sql"
    migrations = db_dir / "migrations"
    if migrations.is_symlink():
        raise ValueError("migrations must be a regular directory")

    paths = [schema, *sorted(migrations.glob("*"))]
    for path in paths:
        if path.suffix.lower() != ".sql":
            continue
        if path.is_symlink():
            raise ValueError(f"SQL file must not be a symbolic link: {path.name}")
        if path.is_file():
            yield path.relative_to(db_dir).as_posix(), path.read_bytes()


def git_files(db_dir: Path, ref: str) -> Iterator[tuple[str, bytes]]:
    def git(*args: str, input_data: bytes | None = None) -> bytes:
        return subprocess.check_output(
            ["git", "-C", str(db_dir.parent), *args], stderr=subprocess.PIPE, input=input_data
        )

    tree = git(
        "rev-parse", "--verify", "--end-of-options", f"{ref}^{{tree}}"
    ).strip().decode("ascii")
    prefix = f"{db_dir.name}/"
    entries = git(
        "ls-tree", "-rz", "--full-tree", tree, "--", f"{prefix}schema.sql", f"{prefix}migrations"
    )
    blobs = []
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        path = raw_path.decode("utf-8", errors="surrogateescape").removeprefix(prefix)
        if path != "schema.sql" and (
            not path.startswith("migrations/")
            or path.count("/") != 1
            or not path.lower().endswith(".sql")
        ):
            continue
        mode, _, oid = metadata.split()
        if mode not in (b"100644", b"100755"):
            raise ValueError(f"SQL file must be a regular file: {path}")
        blobs.append((path, oid))

    blob_ids = b"".join(oid + b"\n" for _, oid in blobs)
    stream = io.BytesIO(git("cat-file", "--batch", input_data=blob_ids))
    for path, oid in blobs:
        header = stream.readline().split()
        if len(header) != 3 or header[:2] != [oid, b"blob"]:
            raise ValueError(f"cannot read Git blob: {path}")
        size = int(header[2])
        contents = stream.read(size)
        if len(contents) != size or stream.read(1) != b"\n":
            raise ValueError(f"incomplete Git blob: {path}")
        yield path, contents


def migration_id(filename: str) -> int:
    match = re.fullmatch(r"([0-9]+)_.+\.sql", filename, flags=re.IGNORECASE)
    if match is None:
        raise ValueError(f"invalid migration filename: {filename} (expected <id>_<name>.sql)")
    return int(match[1])


def index_migrations(migrations: Iterable[Migration]) -> dict[int, Migration]:
    indexed = {}
    for migration in migrations:
        identifier = migration["id"]
        filename = migration["filename"]
        if type(identifier) is not int or identifier != migration_id(filename):
            raise ValueError(f"migration ID does not match filename: {filename}")
        if identifier in indexed:
            previous = indexed[identifier]["filename"]
            raise ValueError(f"duplicate migration ID {identifier}: {previous}, {filename}")
        indexed[identifier] = migration
    return indexed


def build_manifest(files: Iterable[tuple[str, bytes]]) -> Manifest:
    schema = None
    migrations: list[Migration] = []
    for path, contents in files:
        filename = path.rsplit("/", 1)[-1]
        digest = hashlib.sha256(contents).hexdigest()
        if path == "schema.sql":
            schema = {"filename": filename, "sha256": digest}
        else:
            migrations.append({"id": migration_id(filename), "filename": filename, "sha256": digest})

    indexed = index_migrations(migrations)
    return {"schema": schema, "migrations": [indexed[identifier] for identifier in sorted(indexed)]}


def check_manifest(expected: Manifest, actual: Manifest) -> list[str]:
    snapshot = expected["schema"]
    if snapshot is None or snapshot["filename"] != "schema.sql":
        raise ValueError("expected manifest must contain a schema.sql snapshot")

    drift = []
    if actual["schema"] is None:
        drift.append("missing schema snapshot: schema.sql")
    elif snapshot["sha256"] != actual["schema"]["sha256"]:
        drift.append("modified schema snapshot: schema.sql")

    before = index_migrations(expected["migrations"])
    after = index_migrations(actual["migrations"])
    for identifier in sorted(before.keys() | after.keys()):
        old = before.get(identifier)
        new = after.get(identifier)
        if old is None:
            drift.append(f"added migration: {new['filename']}")
        elif new is None:
            drift.append(f"missing migration: {old['filename']}")
        else:
            if old["filename"] != new["filename"]:
                drift.append(f"renamed migration: {old['filename']} -> {new['filename']}")
            if old["sha256"] != new["sha256"]:
                drift.append(f"modified migration: {new['filename']}")
    return drift


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="The expected manifest records committed bytes. A filename change retains "
        "migration identity when its numeric ID stays the same.",
    )
    parser.add_argument("command", choices=("generate", "check"), help="print JSON or check schema_manifest.json")
    parser.add_argument(
        "--db-dir", type=Path, default=Path(__file__).resolve().parent,
        help="directory containing schema.sql, migrations and schema_manifest.json (default: repo db)",
    )
    parser.add_argument(
        "--git-ref",
        help="read raw Git blobs from this ref (db directory must be directly under the Git root)",
    )
    args = parser.parse_args()

    try:
        db_dir = args.db_dir.resolve()
        files = git_files(db_dir, args.git_ref) if args.git_ref else worktree_files(db_dir)
        actual = build_manifest(files)
        if args.command == "generate":
            if actual["schema"] is None:
                raise ValueError("missing schema snapshot: schema.sql")
            print(json.dumps(actual, indent=2))
            return 0

        expected = json.loads((db_dir / "schema_manifest.json").read_text(encoding="utf-8"))
        drift = check_manifest(expected, actual)
    except subprocess.CalledProcessError as exc:
        print(f"error: {exc.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if drift:
        print("\n".join(drift), file=sys.stderr)
        return 1
    print(f"Schema snapshot and {len(actual['migrations'])} migrations match the expected manifest.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
