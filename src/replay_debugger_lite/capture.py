"""Public capture API: @replay_on_crash decorator and replay_capture context manager."""

from __future__ import annotations

import functools
import sys
import traceback
import uuid
from datetime import datetime, timezone
from typing import Optional

from .models import TraceRecord
from .serialize import safe_value, DEFAULT_MAX_REPR_LEN
from .storage import save_trace
from .tracer import TraceRecorder

DEFAULT_MAX_DEPTH = 10
DEFAULT_MAX_STEPS = 2000


class TraceSession:
    """Ties a TraceRecorder to the metadata needed to persist a TraceRecord."""

    def __init__(self, function_name: str, module: str, max_depth: int,
                 max_steps: int, max_repr_len: int, output_dir: Optional[str]):
        self.function_name = function_name
        self.module = module
        self.output_dir = output_dir
        self.recorder = TraceRecorder(max_depth=max_depth, max_steps=max_steps,
                                       max_repr_len=max_repr_len)

    def start(self, root_frame=None) -> None:
        self.recorder.start(root_frame=root_frame)

    def stop(self) -> None:
        self.recorder.stop()

    def finalize_and_save(self, exc: Optional[BaseException], args=(), kwargs=None) -> str:
        kwargs = kwargs or {}
        max_repr_len = self.recorder.max_repr_len
        if exc is not None:
            exception_type = type(exc).__name__
            exception_message = str(exc)
            traceback_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        else:
            exception_type = ""
            exception_message = ""
            traceback_text = ""
        record = TraceRecord(
            id=uuid.uuid4().hex[:12],
            function_name=self.function_name,
            module=self.module,
            created_at=datetime.now(timezone.utc).isoformat(),
            exception_type=exception_type,
            exception_message=exception_message,
            traceback_text=traceback_text,
            args_repr=[str(safe_value(a, max_repr_len)) for a in args],
            kwargs_repr={k: str(safe_value(v, max_repr_len)) for k, v in kwargs.items()},
            max_depth=self.recorder.max_depth,
            max_steps=self.recorder.max_steps,
            truncated=self.recorder.truncated,
            dropped_steps=self.recorder.dropped_steps,
            steps=list(self.recorder.steps),
        )
        return save_trace(record, self.output_dir)


def replay_on_crash(func=None, *, max_depth: int = DEFAULT_MAX_DEPTH,
                     max_steps: int = DEFAULT_MAX_STEPS,
                     max_repr_len: int = DEFAULT_MAX_REPR_LEN,
                     output_dir: Optional[str] = None,
                     save_on_success: bool = False):
    """Decorator: on any exception raised by the wrapped function, save a full
    execution trace (this function and calls it makes, up to max_depth) before
    letting the exception propagate.

    Usable bare (``@replay_on_crash``) or as a factory
    (``@replay_on_crash(max_depth=5)``).

    ``save_on_success=True`` also saves a trace when the call succeeds --
    useful for capturing a known-good baseline to compare against a failing
    run with ``rdl diff``. Off by default: normal successful calls are never
    written to disk.
    """

    def decorator(f):
        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            session = TraceSession(
                function_name=f.__qualname__,
                module=f.__module__,
                max_depth=max_depth,
                max_steps=max_steps,
                max_repr_len=max_repr_len,
                output_dir=output_dir,
            )
            session.start()
            try:
                result = f(*args, **kwargs)
            except BaseException as exc:
                session.stop()
                path = session.finalize_and_save(exc, args, kwargs)
                sys.stderr.write(f"[replay-debugger-lite] captured crash trace -> {path}\n")
                raise
            else:
                session.stop()
                if save_on_success:
                    path = session.finalize_and_save(None, args, kwargs)
                    sys.stderr.write(f"[replay-debugger-lite] captured baseline trace -> {path}\n")
                return result
        return wrapper

    if func is not None and callable(func):
        return decorator(func)
    return decorator


class replay_capture:
    """Context manager: same crash-capture behavior as @replay_on_crash, for a
    block of code rather than a whole function.
    """

    def __init__(self, name: str = "block", max_depth: int = DEFAULT_MAX_DEPTH,
                 max_steps: int = DEFAULT_MAX_STEPS,
                 max_repr_len: int = DEFAULT_MAX_REPR_LEN,
                 output_dir: Optional[str] = None,
                 save_on_success: bool = False):
        self.name = name
        self.max_depth = max_depth
        self.max_steps = max_steps
        self.max_repr_len = max_repr_len
        self.output_dir = output_dir
        self.save_on_success = save_on_success
        self._session: Optional[TraceSession] = None
        self.last_trace_path: Optional[str] = None

    def __enter__(self):
        caller_frame = sys._getframe(1)
        module = caller_frame.f_globals.get("__name__", "__main__")
        self._session = TraceSession(
            function_name=self.name,
            module=module,
            max_depth=self.max_depth,
            max_steps=self.max_steps,
            max_repr_len=self.max_repr_len,
            output_dir=self.output_dir,
        )
        self._session.start(root_frame=caller_frame)
        return self

    def __exit__(self, exc_type, exc, tb):
        assert self._session is not None
        self._session.stop()
        if exc is not None:
            path = self._session.finalize_and_save(exc)
            self.last_trace_path = path
            sys.stderr.write(f"[replay-debugger-lite] captured crash trace -> {path}\n")
        elif self.save_on_success:
            path = self._session.finalize_and_save(None)
            self.last_trace_path = path
            sys.stderr.write(f"[replay-debugger-lite] captured baseline trace -> {path}\n")
        return False
