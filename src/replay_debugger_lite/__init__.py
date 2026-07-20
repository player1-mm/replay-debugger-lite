"""Replay Debugger Lite: opt-in post-mortem execution tracing for Python.

See README.md for the scope boundary (a debugging tool for scripts and small
services, not always-on production tracing) and performance overhead notes.
"""

from .capture import replay_on_crash, replay_capture
from .models import TraceRecord, TraceStep
from .diff import find_divergence, diff_locals, DivergenceResult, VariableChange

__all__ = [
    "replay_on_crash",
    "replay_capture",
    "TraceRecord",
    "TraceStep",
    "find_divergence",
    "diff_locals",
    "DivergenceResult",
    "VariableChange",
]

__version__ = "0.1.0"
