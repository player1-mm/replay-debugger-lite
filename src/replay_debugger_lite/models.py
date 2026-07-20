"""Data structures for a captured execution trace."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


@dataclass
class TraceStep:
    """One recorded line-execution event."""

    index: int
    filename: str
    lineno: int
    func_name: str
    depth: int
    locals: Dict[str, Any]
    timestamp: float

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TraceStep":
        return cls(**data)


@dataclass
class TraceRecord:
    """A full captured trace for a single crashed function/block invocation."""

    id: str
    function_name: str
    module: str
    created_at: str
    exception_type: str
    exception_message: str
    traceback_text: str
    args_repr: List[str]
    kwargs_repr: Dict[str, str]
    max_depth: int
    max_steps: int
    truncated: bool
    dropped_steps: int
    steps: List[TraceStep] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "TraceRecord":
        steps = [TraceStep.from_dict(s) for s in data.get("steps", [])]
        kwargs = dict(data)
        kwargs["steps"] = steps
        return cls(**kwargs)
