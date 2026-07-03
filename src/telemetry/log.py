"""Telemetry (§8), stage 1: structured logging.

Cost/token accounting lives in the LiteLLM proxy (per key, per model, per day —
see its /spend endpoints). TODO(v4.x): kernel-hook trace spans (PreToolUse /
PostToolUse timing), optional self-hosted Langfuse behind an env flag.
"""
from __future__ import annotations

import logging
import sys


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        stream=sys.stdout,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("discord").setLevel(logging.WARNING)
