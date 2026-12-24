"""Structured offline logging configuration."""

import logging
import sys


def configure_logging(level: str = "INFO") -> None:
    """Configure root and application logging cleanly without external services."""
    normalized = level.upper()
    log_level = getattr(logging, normalized, logging.INFO)

    logging.basicConfig(
        level=log_level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True,
    )
