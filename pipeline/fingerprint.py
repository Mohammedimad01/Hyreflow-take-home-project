"""Print a fingerprint of every table the pipeline builds: row count + MD5 of its contents.

Used to prove the rebuild is idempotent and deterministic: run `make rebuild`
twice, fingerprint after each, and the two outputs must be identical.

The checksum is order-independent of how Postgres stores rows: each row is
rendered as text and the rows are sorted before hashing.
"""
from __future__ import annotations

import sys

import psycopg
from psycopg import sql

from pipeline.config import MANAGED_SCHEMAS, conninfo


def fingerprints(dsn: str | None = None) -> list[tuple[str, int, str]]:
    out = []
    with psycopg.connect(dsn or conninfo()) as conn:
        tables = conn.execute(
            "select table_schema, table_name from information_schema.tables "
            "where table_schema = any(%s) order by 1, 2",
            (list(MANAGED_SCHEMAS),),
        ).fetchall()
        for schema, table in tables:
            ident = sql.Identifier(schema, table)
            n, digest = conn.execute(
                sql.SQL("select count(*), coalesce(md5(string_agg(r, E'\\n' order by r)), '-') "
                        "from (select t::text as r from {} as t) s").format(ident)
            ).fetchone()
            out.append((f"{schema}.{table}", n, digest))
    return out


if __name__ == "__main__":
    for name, n, digest in fingerprints():
        sys.stdout.write(f"{name}\t{n}\t{digest}\n")
