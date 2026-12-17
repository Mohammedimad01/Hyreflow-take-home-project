"""Compare the two rebuilds made by scripts/verify.sh and write docs/VERIFICATION.md.

Usage: python -m pipeline.verify .verify   (exits 1 if any check fails)
The report contains no timestamps, so it is itself reproducible.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from pipeline.config import ROOT

OUT = ROOT / "docs" / "VERIFICATION.md"


def read_tsv(p: Path) -> dict[str, tuple[str, str]]:
    rows = {}
    for line in p.read_text().splitlines():
        name, n, digest = line.split("\t")
        rows[name] = (n, digest)
    return rows


def read_sha(p: Path) -> dict[str, str]:
    return {line.split(maxsplit=1)[1].strip(): line.split()[0] for line in p.read_text().splitlines()}


def test_summary(p: Path) -> tuple[int, int, int]:
    results = json.loads(p.read_text())["results"]
    tests = [r for r in results if r["unique_id"].startswith("test.")]
    passed = sum(r["status"] == "pass" for r in tests)
    models = sum(r["unique_id"].startswith("model.") and r["status"] == "success" for r in results)
    return len(tests), passed, models


def main(vdir: str) -> int:
    v = ROOT / vdir
    t1, t2 = read_tsv(v / "tables_1.tsv"), read_tsv(v / "tables_2.tsv")
    f1, f2 = read_sha(v / "files_1.sha256"), read_sha(v / "files_2.sha256")
    tests1, pass1, models1 = test_summary(v / "run_results_1.json")
    tests2, pass2, models2 = test_summary(v / "run_results_2.json")
    tables_same = t1 == t2
    files_same = f1 == f2
    diff_tables = sorted(k for k in set(t1) | set(t2) if t1.get(k) != t2.get(k))
    diff_files = sorted(k for k in set(f1) | set(f2) if f1.get(k) != f2.get(k))
    git_checked = (v / "git_available").exists()
    git_dirty = (v / "git_status.txt").read_text().strip() if git_checked else ""

    checks = [
        ("Rebuild #1 from an empty database (volume deleted) completes", (v / "exit_1").read_text().strip() == "ok"),
        ("Rebuild #2 on top of #1 completes", (v / "exit_2").read_text().strip() == "ok"),
        (f"All dbt tests pass in both rebuilds ({pass1}/{tests1} and {pass2}/{tests2})",
         pass1 == tests1 and pass2 == tests2 and tests1 > 0),
        (f"Every table identical between rebuilds ({len(t1)} tables: row count and checksum)", tables_same),
        (f"Every generated file byte-identical between rebuilds ({len(f1)} files: README, docs, charts)", files_same),
        ("Profiler (pandas) and dbt audit (SQL) agree on every data-problem count",
         (v / "problems_exit").read_text().strip() == "ok"),
    ]
    if git_checked:
        checks.append(("Generated README and docs equal the committed versions (every number in them reproduces from raw/)",
                       git_dirty == ""))
    ok = all(c for _, c in checks)

    lines = ["# Verification", "",
             "Written by `make verify` (`scripts/verify.sh` + `pipeline/verify.py`). No timestamps, so the report is "
             "itself reproducible.", "",
             f"**Result: {'ALL CHECKS PASS' if ok else 'FAILED'}**", "",
             "| check | result |", "|---|---|"]
    lines += [f"| {name} | {'pass' if c else '**FAIL**'} |" for name, c in checks]
    if diff_tables or diff_files or git_dirty:
        lines += ["", "Differences:", "", "```", *diff_tables, *diff_files, git_dirty, "```"]
    lines += ["", f"dbt: {models2} models built, {tests2} tests.", "",
              "## Table fingerprints (rebuild #2)", "",
              "Row count and MD5 of the table's rows rendered as text and sorted (`pipeline/fingerprint.py`).", "",
              "| table | rows | checksum |", "|---|---|---|"]
    lines += [f"| `{k}` | {int(n):,} | `{d}` |" for k, (n, d) in sorted(t2.items())]
    lines += ["", "## Generated files (SHA-256, rebuild #2)", "", "| file | sha256 |", "|---|---|"]
    lines += [f"| `{k}` | `{d[:16]}...` |" for k, d in sorted(f2.items())]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for name, c in checks:
        print(("PASS  " if c else "FAIL  ") + name)
    print("wrote", OUT)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ".verify"))
