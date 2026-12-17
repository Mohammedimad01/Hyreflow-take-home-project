"""The rebuild flow: reset schemas -> load raw -> dbt build -> people report -> answers and charts.

Runs locally with Prefect's temporary in-process API (no server to install).
Each step is a Prefect task, so the log shows which step ran, how long it took
and exactly where a failure happened. Any failing step stops the flow with a
non-zero exit code, so `make rebuild` fails loudly.
"""
from __future__ import annotations

import subprocess

import psycopg
from prefect import flow, get_run_logger, task
from psycopg import sql

from pipeline import analysis, answers, charts, load_raw, people_report
from pipeline.config import DBT_DIR, MANAGED_SCHEMAS, conninfo


@task(name="reset schemas")
def reset_schemas() -> None:
    """Drop every schema the pipeline owns, so the rebuild starts from nothing."""
    with psycopg.connect(conninfo()) as conn:
        for schema in MANAGED_SCHEMAS:
            conn.execute(sql.SQL("drop schema if exists {} cascade").format(sql.Identifier(schema)))
    get_run_logger().info("dropped schemas: %s", ", ".join(MANAGED_SCHEMAS))


@task(name="load raw")
def load_raw_files() -> int:
    log = get_run_logger()
    manifest = load_raw.load_all()
    by_table: dict[str, int] = {}
    for m in manifest:
        by_table[m.table] = by_table.get(m.table, 0) + m.rows
    for table, rows in by_table.items():
        log.info("raw.%-24s %10s rows", table, f"{rows:,}")
    total = sum(by_table.values())
    log.info("loaded %d files, %s rows", len(manifest), f"{total:,}")
    return total


@task(name="dbt build")
def dbt_build() -> None:
    """dbt build = run every model and every test, in dependency order."""
    log = get_run_logger()
    cmd = ["dbt", "--no-use-colors", "build", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert proc.stdout is not None
    for line in proc.stdout:
        log.info(line.rstrip())
    if proc.wait() != 0:
        raise RuntimeError("dbt build failed (see log above)")


@task(name="people merge report")
def write_people_report() -> str:
    path = people_report.write()
    get_run_logger().info("wrote %s", path)
    return path


@task(name="answers and charts")
def answers_and_charts() -> list[str]:
    """Run every answer query once, then draw the charts and write docs/ANSWERS.md from the results."""
    results = analysis.run_all()
    files = charts.generate_all(results)
    files.append(answers.write(results))
    get_run_logger().info("written: %d charts + docs/ANSWERS.md", len(files) - 1)
    return files


@flow(name="hyreflow-rebuild", log_prints=True)
def rebuild() -> None:
    reset_schemas()
    load_raw_files()
    dbt_build()
    write_people_report()
    answers_and_charts()


if __name__ == "__main__":
    rebuild()
