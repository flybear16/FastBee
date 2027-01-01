#!/usr/bin/env python3
"""Database helpers for the conformance harness.

Every command runs inside the MySQL container, so no local MySQL client is
needed.  Dumps used for comparison are canonical: one row per INSERT, rows
ordered by primary key, no dump date, timestamps replaced by a placeholder.

The development database (`fastbee`) is never a restore or clone target: the
harness works on copies only.

Usage (from the fastapi/ project dir):
    uv run tools/dbkit.py clone    --source fastbee --target fastbee_seed --sql "update ..."
    uv run tools/dbkit.py snapshot --source fastbee_seed --out snapshots/seed.sql.gz
    uv run tools/dbkit.py restore  --target fastbee_oracle --from snapshots/seed.sql.gz
    uv run tools/dbkit.py diff     --a fastbee_oracle --b fastbee_candidate
"""

from __future__ import annotations

import argparse
import difflib
import gzip
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / ".run"
CONTAINER = "fastbee-mysql"
USER, PASSWORD = "root", "fastbee"
DEV_DATABASE = "fastbee"
MYSQL = ["docker", "exec", "-i", CONTAINER, "mysql", f"-u{USER}", f"-p{PASSWORD}", "--default-character-set=utf8mb4"]
DUMP = ["docker", "exec", CONTAINER, "mysqldump", f"-u{USER}", f"-p{PASSWORD}", "--single-transaction", "--set-gtid-purged=OFF", "--hex-blob"]
CANONICAL = ["--skip-extended-insert", "--order-by-primary", "--skip-dump-date", "--no-create-info"]
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
TABLE_HEADER = re.compile(r"^-- Dumping data for table `([^`]+)`", re.MULTILINE)


def run(command: list[str], stdin: bytes | None = None) -> bytes:
    return subprocess.run(command, input=stdin, check=True, capture_output=True).stdout


def dump(database: str, flags: list[str]) -> bytes:
    return run(DUMP + flags + [database])


def guard(database: str) -> None:
    if database == DEV_DATABASE:
        sys.exit(f"refusing to overwrite the development database {DEV_DATABASE}")


def create_empty(database: str) -> None:
    run(MYSQL, f"DROP DATABASE IF EXISTS `{database}`; CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;".encode())


def cmd_clone(args) -> int:
    guard(args.target)
    create_empty(args.target)
    run(MYSQL + [args.target], dump(args.source, []))
    if args.sql:
        run(MYSQL + [args.target], args.sql.encode())
    print(f"cloned {args.source} -> {args.target}" + (" (+sql)" if args.sql else ""))
    return 0


def cmd_snapshot(args) -> int:
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(gzip.compress(dump(args.source, []), mtime=0))
    print(f"snapshot of {args.source} -> {args.out} ({args.out.stat().st_size} bytes)")
    return 0


PYTHON_ONLY_SCHEMA = ROOT / "fastbee" / "db" / "python_only_schema.sql"


def database_exists(database: str) -> bool:
    return bool(run(MYSQL + ["-N", "-e", f"select 1 from information_schema.schemata where schema_name = '{database}';"]).strip())


def restore_sql(src: Path) -> Path:
    """The statements that put a database back to the snapshot's rows: every table emptied and
    refilled in one transaction, then the auto-increment counters set where the snapshot left
    them.  Built once per snapshot from a copy loaded from the file; the file is named after the
    snapshot's digest, so a new snapshot gets its own.  The build-time template carries the pid
    and is dropped afterwards: concurrent restores of the same snapshot used to race on a shared
    template database (each other's drop pulled the ground out mid-dump)."""
    digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
    cached = RUN / f"reload-{digest}.sql"
    if cached.exists():
        return cached
    template = f"fastbee_tpl_{digest}_{os.getpid()}"
    guard(template)
    create_empty(template)
    try:
        run(MYSQL + [template], gzip.decompress(src.read_bytes()))
        tables = run(MYSQL + ["-N", "-e", f"select table_name from information_schema.tables where table_schema = '{template}' and table_type = 'BASE TABLE';"]).decode().split()
        data = run(DUMP + ["--no-create-info", "--skip-dump-date", "--set-gtid-purged=OFF", template]).decode("utf-8", "backslashreplace")
        counters = run(MYSQL + ["-N", "-e", f"select table_name, auto_increment from information_schema.tables where table_schema = '{template}' and auto_increment is not null;"]).decode().splitlines()
    finally:
        run(MYSQL, f"DROP DATABASE IF EXISTS `{template}`;".encode())
    inserts = [f"{statement.strip()};" for statement in data.split(";\n") if statement.strip().startswith("INSERT")]
    statements = ["SET FOREIGN_KEY_CHECKS = 0;", "SET UNIQUE_CHECKS = 0;", "SET autocommit = 0;"]
    statements += [f"DELETE FROM `{table}`;" for table in tables]
    statements += inserts
    statements.append("COMMIT;")
    statements += [f"ALTER TABLE `{table}` AUTO_INCREMENT = {counter};" for table, counter in (line.split("\t") for line in counters)]
    RUN.mkdir(exist_ok=True)
    cached.write_text("\n".join(statements) + "\n", encoding="utf-8")
    return cached


def fresh_load(database: str, src: Path) -> None:
    create_empty(database)
    run(MYSQL + [database], gzip.decompress(src.read_bytes()))
    RUN.mkdir(exist_ok=True)


def cmd_restore(args) -> int:
    """Put a target back to the snapshot's rows.  The first restore (or any restore whose
    target database is missing — a stale marker from a dropped database heals here) drops
    and reloads it from the file; when the target already holds the snapshot's tables the
    rows are replayed, which is several times faster, and a replay that fails for any other
    reason falls back to the fresh load instead of leaving the target broken.  The
    python-only tables (fastbee/db/python_only_schema.sql) are applied afterwards on every
    path: the seed does not contain them, so both the fresh load and — after a database
    that lost them — the replay would otherwise leave them missing."""
    guard(args.target)
    marker = RUN / f"restored-{args.target}-{hashlib.sha256(args.src.read_bytes()).hexdigest()[:12]}"
    sql = restore_sql(args.src)
    if marker.exists() and database_exists(args.target):
        try:
            run(MYSQL + [args.target], sql.read_bytes())
        except subprocess.CalledProcessError as exc:
            sys.stderr.write(
                f"replaying the snapshot into the existing tables failed (exit {exc.returncode}); "
                f"reloading {args.src} from scratch instead\n"
            )
            fresh_load(args.target, args.src)
    else:
        fresh_load(args.target, args.src)
        marker.touch()
    run(MYSQL + [args.target], PYTHON_ONLY_SCHEMA.read_bytes())
    print(f"restored {args.src} -> {args.target}")
    return 0


def canonical(database: str, ignored: set[str]) -> list[str]:
    text = dump(database, CANONICAL).decode("utf-8", errors="backslashreplace")
    for table in ignored:
        text = re.sub(rf"-- Dumping data for table `{re.escape(table)}`.*?(?=\n-- Dumping data for table |\Z)", "", text, flags=re.DOTALL)
    text = text.replace(f"Database: {database}", "Database: <db>")
    return [TIMESTAMP.sub("<ts>", line) for line in text.splitlines() if line.strip()]


def cmd_diff(args) -> int:
    ignored = set(args.ignore_table)
    left, right = canonical(args.a, ignored), canonical(args.b, ignored)
    changed = [line for line in difflib.unified_diff(left, right, args.a, args.b, lineterm="", n=0) if line[:1] in "+-" and line[:3] not in ("+++", "---")]
    print(f"{args.a} vs {args.b}: {len(changed)} differing lines")
    for line in changed[: args.max_lines]:
        print(f"  {line[:300]}")
    if len(changed) > args.max_lines:
        print(f"  ... {len(changed) - args.max_lines} more")
    return 1 if changed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("clone", help="copy one database to another and optionally apply SQL")
    p.add_argument("--source", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--sql", help="SQL statements applied to the target after the copy")
    p = sub.add_parser("snapshot", help="write a gzipped dump")
    p.add_argument("--source", required=True)
    p.add_argument("--out", required=True, type=Path)
    p = sub.add_parser("restore", help="drop, recreate and load a database from a snapshot")
    p.add_argument("--target", required=True)
    p.add_argument("--from", dest="src", required=True, type=Path)
    p = sub.add_parser("diff", help="compare two databases row by row")
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.add_argument("--ignore-table", action="append", default=[])
    p.add_argument("--max-lines", type=int, default=40)
    args = parser.parse_args()
    return {"clone": cmd_clone, "snapshot": cmd_snapshot, "restore": cmd_restore, "diff": cmd_diff}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
