"""The sys.settrace instrumentation engine.

This is the real, honest mechanism: we install a Python trace function via
``sys.settrace`` (and, for the context-manager case, a per-frame local trace
function via ``frame.f_trace``) and record a snapshot of local variables on
every 'line' event, for as long as capture is active. This is real line-level
tracing with real CPython overhead -- see the README's "Performance" section
before reaching for this on anything performance-sensitive.
"""

from __future__ import annotations

import os
import sys
import sysconfig
import time
from collections import deque
from typing import Optional

from .serialize import safe_locals, DEFAULT_MAX_REPR_LEN
from .models import TraceStep

_STDLIB_DIR = os.path.normcase(os.path.abspath(sysconfig.get_path("stdlib")))
_PURELIB_DIR = os.path.normcase(os.path.abspath(sysconfig.get_path("purelib")))
_PLATLIB_DIR = os.path.normcase(os.path.abspath(sysconfig.get_path("platlib")))
_OWN_PACKAGE_DIR = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))


def _is_ignored_frame(frame) -> bool:
    filename = os.path.normcase(os.path.abspath(frame.f_code.co_filename))
    if filename.startswith(_OWN_PACKAGE_DIR):
        return True
    if filename.startswith(_STDLIB_DIR):
        return True
    if filename.startswith(_PURELIB_DIR) or filename.startswith(_PLATLIB_DIR):
        return True
    if "site-packages" in filename:
        return True
    return False


class TraceRecorder:
    """Records line-level execution steps for the dynamic extent of capture."""

    def __init__(self, max_depth: int = 10, max_steps: int = 2000,
                 max_repr_len: int = DEFAULT_MAX_REPR_LEN):
        self.max_depth = max_depth
        self.max_steps = max_steps
        self.max_repr_len = max_repr_len

        self.steps: deque = deque(maxlen=max_steps)
        self.total_steps_seen = 0
        # Frame objects aren't weak-referenceable in CPython, so we key call
        # depth by id(frame) and rely on 'return' events to pop entries --
        # every traced frame gets a local trace attached (see _trace_calls)
        # purely so we reliably see its 'return' and don't leak entries.
        self._frame_depth: dict = {}
        self._primed_frame = None

    # -- installation -----------------------------------------------------

    def start(self, root_frame=None) -> None:
        """Begin tracing. If root_frame is given (context-manager case), also
        arm line tracing directly on that already-running frame."""
        sys.settrace(self._trace_calls)
        if root_frame is not None:
            self._frame_depth[id(root_frame)] = 0
            root_frame.f_trace_lines = True
            root_frame.f_trace = self._trace_lines
            self._primed_frame = root_frame

    def stop(self) -> None:
        sys.settrace(None)
        if self._primed_frame is not None:
            self._primed_frame.f_trace = None
            self._primed_frame = None
        self._frame_depth.clear()

    # -- trace callbacks ----------------------------------------------------

    def _trace_calls(self, frame, event, arg):
        if event != "call":
            return None
        if _is_ignored_frame(frame):
            return None
        parent_depth = self._frame_depth.get(id(frame.f_back), 0)
        depth = parent_depth + 1
        self._frame_depth[id(frame)] = depth
        # Always attach a local trace so we reliably get this frame's 'return'
        # event and can pop it -- this bounds *step recording* (the expensive,
        # locals-serializing part) to max_depth, while still paying a light
        # call-tracking cost for deeper frames purely to avoid leaking entries.
        return self._trace_lines

    def _trace_lines(self, frame, event, arg):
        if event == "line":
            depth = self._frame_depth.get(id(frame), 0)
            if depth <= self.max_depth:
                self._record_step(frame, depth)
        elif event == "return":
            self._frame_depth.pop(id(frame), None)
        return self._trace_lines

    def _record_step(self, frame, depth) -> None:
        step = TraceStep(
            index=self.total_steps_seen,
            filename=frame.f_code.co_filename,
            lineno=frame.f_lineno,
            func_name=frame.f_code.co_name,
            depth=depth,
            locals=safe_locals(frame.f_locals, self.max_repr_len),
            timestamp=time.time(),
        )
        self.steps.append(step)
        self.total_steps_seen += 1

    @property
    def truncated(self) -> bool:
        return self.total_steps_seen > self.max_steps

    @property
    def dropped_steps(self) -> int:
        return max(0, self.total_steps_seen - self.max_steps)
