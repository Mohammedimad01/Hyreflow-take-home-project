# Runtime for the pipeline: loader, dbt, Prefect flow and charts.
# The project directory is bind-mounted at /app by docker-compose, so the image
# only carries pinned dependencies; code changes need no rebuild.
FROM python:3.12.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # dbt artefacts default to /tmp; docker-compose points them at the repo's gitignored dbt/target
    DBT_TARGET_PATH=/tmp/dbt/target \
    DBT_LOG_PATH=/tmp/dbt/logs \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    # Prefect runs locally with a temporary in-process API; no server, no telemetry
    PREFECT_HOME=/tmp/prefect \
    PREFECT_SERVER_ANALYTICS_ENABLED=false \
    DO_NOT_TRACK=1 \
    MPLCONFIGDIR=/tmp/matplotlib

COPY requirements.lock /tmp/requirements.lock
RUN pip install --no-cache-dir --no-deps -r /tmp/requirements.lock && pip check

WORKDIR /app
CMD ["python", "-m", "pipeline.flow"]
