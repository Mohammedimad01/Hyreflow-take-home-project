#!/usr/bin/env bash
# Prove the rebuild is reproducible (make verify):
#   1. delete the database volume (clean state) and rebuild from raw/
#   2. snapshot every table (row count + checksum) and every generated file (SHA-256)
#   3. rebuild again and snapshot again
#   4. compare: every table and generated file must be identical; all dbt tests must pass;
#      profiler and SQL problem counts must agree; generated docs must equal the committed ones
# Writes docs/VERIFICATION.md. Exits non-zero if any check fails.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=.verify
rm -rf "$OUT" && mkdir -p "$OUT"
GENERATED=(README.md docs/ANSWERS.md docs/PEOPLE_MERGE.md docs/charts/*.png)

snapshot() {  # $1 = run number
  docker compose run --rm -T pipeline python -m pipeline.fingerprint > "$OUT/tables_$1.tsv"
  sha256sum "${GENERATED[@]}" > "$OUT/files_$1.sha256"
  cp dbt/target/run_results.json "$OUT/run_results_$1.json"
}

echo "== 1/4 clean state: removing containers and the database volume"
docker compose down -v --remove-orphans

for run in 1 2; do
  echo "== $((run + 1))/4 rebuild #$run"
  if docker compose run --rm --build pipeline > "$OUT/rebuild_$run.log" 2>&1; then echo ok > "$OUT/exit_$run"; else echo failed > "$OUT/exit_$run"; fi
  snapshot "$run"
done

echo "== 4/4 compare"
docker compose run --rm -T pipeline python -m pipeline.check_problem_counts > "$OUT/problems.txt" 2>&1 \
  && echo ok > "$OUT/problems_exit" || echo failed > "$OUT/problems_exit"
if command -v git > /dev/null && git rev-parse --git-dir > /dev/null 2>&1; then
  git status --porcelain -- README.md docs ':!docs/VERIFICATION.md' > "$OUT/git_status.txt"
  echo git > "$OUT/git_available"
fi
docker compose run --rm -T pipeline python -m pipeline.verify "$OUT"
