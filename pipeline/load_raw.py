"""Load every file in raw/ into the `raw` schema exactly as it is, as text.

No cleaning happens here: every fix lives in the dbt staging models, so the
raw schema always shows what the source files actually contained.

* CSV  -> one table per file, one text column per header column, values kept
          verbatim (an empty field stays '' and is never turned into NULL).
* JSONL -> one row per line in a single `line` text column; staging parses it.
          All provider_calls/*.jsonl files go into one table.

Each row carries `_source_file` and `_row_number` (1-based data row / line number)
so any value can be traced back to the exact line of the file it came from.
`raw._load_manifest` records rows and the SHA-256 of every file loaded.

The load runs in a single transaction: either every file is loaded or nothing is.
"""
from __future__ import annotations

import csv
import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

from pipeline.config import RAW_DIR, conninfo

log = logging.getLogger(__name__)

# raw table -> (glob under raw/, format). Every file in raw/ must match exactly one entry.
SOURCES: dict[str, tuple[str, str]] = {
    "workspaces": ("workspaces.csv", "csv"),
    "workspace_plan_history": ("workspace_plan_history.csv", "csv"),
    "users": ("users.csv", "csv"),
    "plans": ("plans.csv", "csv"),
    "provider_quotas": ("provider_quotas.csv", "csv"),
    "enrich_runs": ("enrich_runs.csv", "csv"),
    "credit_ledger": ("credit_ledger.csv", "csv"),
    "product_events": ("product_events.csv", "csv"),
    "provider_calls": ("provider_calls/*.jsonl", "jsonl"),
    "signup_attribution": ("marketing/signup_attribution.csv", "csv"),
    "ad_spend": ("marketing/ad_spend.csv", "csv"),
    "subscriptions": ("billing/subscriptions.csv", "csv"),
    "invoices": ("billing/invoices.csv", "csv"),
    "vendor_people": ("people/vendor_people.jsonl", "jsonl"),
    "crm_contacts": ("people/crm_contacts.csv", "csv"),
    "scraped_profiles": ("people/scraped_profiles.csv", "csv"),
}

IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class Loaded:
    table: str
    source_file: str
    rows: int
    sha256: str


def resolve_files(raw_dir: Path = RAW_DIR) -> dict[str, list[Path]]:
    """Map each raw table to its files (sorted) and fail if any file is unaccounted for."""
    files = {t: sorted(raw_dir.glob(pattern)) for t, (pattern, _) in SOURCES.items()}
    for table, paths in files.items():
        if not paths:
            raise FileNotFoundError(f"no file for raw.{table} ({SOURCES[table][0]})")
    claimed = [p for paths in files.values() for p in paths]
    if len(claimed) != len(set(claimed)):
        raise ValueError("a raw file matches more than one source pattern")
    on_disk = {p for p in raw_dir.rglob("*") if p.is_file() and not p.name.startswith(".")}
    unclaimed = sorted(on_disk - set(claimed))
    if unclaimed:
        raise ValueError(f"raw files with no loader entry: {[str(p.relative_to(raw_dir)) for p in unclaimed]}")
    return files


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_table(cur: psycopg.Cursor, table: str, columns: list[str]) -> None:
    for c in columns:
        if not IDENT.match(c):
            raise ValueError(f"unexpected column name {c!r} for raw.{table}")
    cols = [sql.SQL("{} text").format(sql.Identifier(c)) for c in columns]
    cols += [sql.SQL("_source_file text not null"), sql.SQL("_row_number integer not null")]
    cur.execute(sql.SQL("create table raw.{} ({})").format(sql.Identifier(table), sql.SQL(", ").join(cols)))


def _copy(cur: psycopg.Cursor, table: str, columns: list[str], rows) -> int:
    stmt = sql.SQL("copy raw.{} ({}) from stdin").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, columns + ["_source_file", "_row_number"])),
    )
    n = 0
    with cur.copy(stmt) as cp:
        for row in rows:
            cp.write_row(row)
            n += 1
    return n


def load_csv(cur: psycopg.Cursor, table: str, path: Path, rel: str) -> int:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        _create_table(cur, table, header)

        def rows():
            for i, rec in enumerate(reader, start=1):
                if len(rec) != len(header):
                    raise ValueError(f"{rel} data row {i}: {len(rec)} fields, header has {len(header)}")
                yield [*rec, rel, i]

        return _copy(cur, table, header, rows())


def load_jsonl(cur: psycopg.Cursor, table: str, paths: list[Path]) -> list[tuple[str, int]]:
    _create_table(cur, table, ["line"])
    counts = []
    for path in paths:
        rel = path.relative_to(RAW_DIR).as_posix()
        with path.open(encoding="utf-8") as fh:
            lines = ([line.rstrip("\r\n"), rel, i] for i, line in enumerate(fh, start=1))
            counts.append((rel, _copy(cur, table, ["line"], lines)))
    return counts


def load_all(dsn: str | None = None) -> list[Loaded]:
    """Drop and recreate the raw schema, load every file, verify row counts. Returns the manifest."""
    files = resolve_files()
    manifest: list[Loaded] = []
    with psycopg.connect(dsn or conninfo()) as conn, conn.cursor() as cur:
        cur.execute("drop schema if exists raw cascade")
        cur.execute("create schema raw")
        for table, paths in files.items():
            fmt = SOURCES[table][1]
            if fmt == "csv":
                (path,) = paths
                rel = path.relative_to(RAW_DIR).as_posix()
                counts = [(rel, load_csv(cur, table, path, rel))]
            else:
                counts = load_jsonl(cur, table, paths)
            for (rel, n), path in zip(counts, paths):
                manifest.append(Loaded(table, rel, n, sha256(path)))
            log.info("raw.%s: %s rows from %d file(s)", table, f"{sum(n for _, n in counts):,}", len(paths))

        cur.execute(
            "create table raw._load_manifest (table_name text not null, source_file text primary key, "
            "rows_loaded integer not null, sha256 text not null)"
        )
        with cur.copy("copy raw._load_manifest from stdin") as cp:
            for m in manifest:
                cp.write_row([m.table, m.source_file, m.rows, m.sha256])

        # Independent check: what landed in the database equals what was read from disk.
        for table in files:
            cur.execute(
                sql.SQL("select _source_file, count(*) from raw.{} group by 1").format(sql.Identifier(table))
            )
            in_db = dict(cur.fetchall())
            expected = {m.source_file: m.rows for m in manifest if m.table == table}
            if in_db != expected:
                raise RuntimeError(f"row count mismatch in raw.{table}")
    return manifest


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    m = load_all()
    print(f"loaded {len(m)} files, {sum(x.rows for x in m):,} rows")
