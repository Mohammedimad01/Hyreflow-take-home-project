# One command: `make rebuild`. Without make: `docker compose run --rm --build pipeline`
.DEFAULT_GOAL := help
COMPOSE := docker compose

.PHONY: help rebuild build profile psql down clean lock fingerprint check-problems verify

help: ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

rebuild: build ## drop and rebuild everything from raw/ (load -> dbt build -> reports, charts, README)
	$(COMPOSE) run --rm pipeline

verify: ## from an empty database: rebuild twice, prove every table and generated file is identical (docs/VERIFICATION.md)
	./scripts/verify.sh

build: ## build the pipeline image (pinned dependencies)
	$(COMPOSE) build pipeline

profile: build ## regenerate docs/PROFILE_REPORT.md and docs/DATA_PROBLEMS.md from raw/
	$(COMPOSE) run --rm --no-deps pipeline python profiling/profile_raw.py

psql: ## open psql on the analytics database
	$(COMPOSE) exec db psql -U hyreflow -d analytics

down: ## stop containers (keeps the database volume)
	$(COMPOSE) down

clean: ## stop containers and delete the database volume and local image
	$(COMPOSE) down -v --rmi local

lock: ## re-resolve requirements.txt into requirements.lock
	$(COMPOSE) run --rm -T --no-deps pipeline sh -c 'python -m venv /tmp/v && /tmp/v/bin/pip install -q -r requirements.txt && /tmp/v/bin/pip freeze' > requirements.lock.new && mv requirements.lock.new requirements.lock

fingerprint: ## print row count + checksum of every table built (compare two rebuilds)
	@$(COMPOSE) run --rm -T pipeline python -m pipeline.fingerprint

check-problems: ## compare profiler (Python) and dbt (SQL) counts for every data problem
	@$(COMPOSE) run --rm -T pipeline python -m pipeline.check_problem_counts
