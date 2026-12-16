# Hyreflow analytics take-home

Work in progress, built in stages (see commit history).

- `BRIEF.md`, `DATA.md`: the assignment and data dictionary (as delivered)
- `raw/`: the source data, unchanged
- `profiling/profile_raw.py`: Stage 1 profiler; regenerates the two reports below
- `docs/PROFILE_REPORT.md`: profile of every raw file
- `docs/DATA_PROBLEMS.md`: every data problem found, rows affected, proposed fix
- `docs/DECISIONS.md`: decision log

```bash
python profiling/profile_raw.py   # needs pandas; will run inside Docker from Stage 2
```
