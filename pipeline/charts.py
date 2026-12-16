"""Draw the answer charts from the marts into docs/charts/ (filled in at Stage 6)."""
from __future__ import annotations

import logging

from pipeline.config import CHARTS_DIR

log = logging.getLogger(__name__)


def generate_all() -> list[str]:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    log.info("no charts defined yet")
    return []


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    generate_all()
