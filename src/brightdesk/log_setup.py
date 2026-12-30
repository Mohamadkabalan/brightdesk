"""Small logging configuration helper for command-line entry points."""

import logging


def configure_logging(level: str = "WARNING") -> None:
    """Configure basic console logging at the requested level."""
    logging.basicConfig(level=level.upper())
