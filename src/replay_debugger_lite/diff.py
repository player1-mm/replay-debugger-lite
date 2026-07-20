"""Find the first point where two captured traces genuinely diverge.

Intended use: capture a failing run and a known-good run of the same
function, then find exactly where their recorded state first differs --
the most useful signal for an intermittent or input-dependent bug.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

from .models import TraceRecord, TraceStep

UNSET = "<unset>"


@dataclass
class VariableChange:
    name: str
    value_a: Any
    value_b: Any


@dataclass
class DivergenceResult:
    kind: str  # "control_flow" | "variable_state" | "length_mismatch"
    index: int
    step_a: Optional[TraceStep]
    step_b: Optional[TraceStep]
    changed_vars: List[VariableChange]


def _location(step: TraceStep) -> Tuple[str, int, str, int]:
    return (step.filename, step.lineno, step.func_name, step.depth)


def diff_locals(locals_a: dict, locals_b: dict) -> List[VariableChange]:
    """Return the variables whose value differs between two locals snapshots."""
    changed = []
    for name in sorted(set(locals_a) | set(locals_b)):
        value_a = locals_a.get(name, UNSET)
        value_b = locals_b.get(name, UNSET)
        if value_a != value_b:
            changed.append(VariableChange(name=name, value_a=value_a, value_b=value_b))
    return changed


def find_divergence(record_a: TraceRecord, record_b: TraceRecord) -> Optional[DivergenceResult]:
    """Walk both traces in lock-step and return the first point they differ.

    Returns None if the two traces are identical (same locations and same
    variable state at every shared step and equal length).
    """
    steps_a, steps_b = record_a.steps, record_b.steps
    shared_len = min(len(steps_a), len(steps_b))

    for i in range(shared_len):
        step_a, step_b = steps_a[i], steps_b[i]

        if _location(step_a) != _location(step_b):
            return DivergenceResult(
                kind="control_flow", index=i, step_a=step_a, step_b=step_b, changed_vars=[],
            )

        changed_vars = diff_locals(step_a.locals, step_b.locals)
        if changed_vars:
            return DivergenceResult(
                kind="variable_state", index=i, step_a=step_a, step_b=step_b,
                changed_vars=changed_vars,
            )

    if len(steps_a) != len(steps_b):
        return DivergenceResult(
            kind="length_mismatch",
            index=shared_len,
            step_a=steps_a[shared_len] if shared_len < len(steps_a) else None,
            step_b=steps_b[shared_len] if shared_len < len(steps_b) else None,
            changed_vars=[],
        )

    return None
