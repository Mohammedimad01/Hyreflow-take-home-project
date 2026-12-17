# Hyreflow analytics take-home

**The seven answers, with charts: [`docs/ANSWERS.md`](docs/ANSWERS.md)** (generated on every rebuild).

Work in progress, built in stages (see commit history). Final README comes in Stage 7.

## Rebuild everything (one command)

Needs only Docker (with Compose v2).

```bash
make rebuild
```

Without `make`:

```bash
docker compose run --rm --build pipeline
```

This starts Postgres 16, drops every schema the pipeline owns, loads all of `raw/` into the `raw`
schema verbatim, runs `dbt build` (all models and tests), writes the people-merge report and draws
the charts. About 40 seconds after the image is built. Running it again
gives the same result: `make fingerprint` prints a row count and checksum for every table, so two
runs can be compared.

Check that the SQL fixes and the profiler agree on every data-problem count: `make check-problems`.

Connect to the database: `make psql`, or any client on `localhost:5433` (user / password `hyreflow`,
database `analytics`).

## Layout

| path | what |
|---|---|
| `raw/` | source data exactly as delivered; mounted read-only into the container |
| `pipeline/load_raw.py` | loads every raw file as text into the `raw` schema |
| `pipeline/flow.py` | Prefect flow: reset schemas → load raw → dbt build → people report → answers and charts |
| `dbt/` | dbt project: staging → intermediate → marts (+ audit) |
| `dbt/models/marts/` | one folder per subject: core, product, providers, finance, marketing, people (grain + definitions in `_marts.yml`) |
| `dbt/seeds/` | reviewed mapping tables (cities, titles, UTM channels, FX, internal workspaces) |
| `profiling/profile_raw.py` | Stage 1 profiler; `make profile` regenerates the two reports below |
| `docs/PROFILE_REPORT.md` | profile of every raw file |
| `docs/DATA_PROBLEMS.md` | every data problem found, rows affected, proposed fix |
| `docs/ANSWERS.md`, `docs/charts/` | the seven answers and their 14 charts (generated on every rebuild) |
| `pipeline/analysis.py` | every query behind the answers |
| `docs/PEOPLE_MERGE.md` | people merge statistics and 10 tricky examples (generated on every rebuild) |
| `docs/DECISIONS.md` | decision log |
