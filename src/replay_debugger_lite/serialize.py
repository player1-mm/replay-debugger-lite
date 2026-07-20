"""Safe conversion of arbitrary Python values into JSON-serializable, size-limited data.

Never lets a bad __repr__, a huge object, or a non-serializable value (file
handles, sockets, generators, ...) break trace capture. Anything that can't be
represented cleanly is replaced with a truncated/placeholder string and the
truncation is always visible in the output.
"""

from __future__ import annotations

_JSON_PRIMITIVES = (type(None), bool, int, float, str)

DEFAULT_MAX_REPR_LEN = 200
DEFAULT_MAX_VARS = 50


def safe_value(value, max_repr_len: int = DEFAULT_MAX_REPR_LEN):
    """Return a JSON-safe representation of ``value``, truncated if needed."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        return _truncate(value, max_repr_len, is_repr=False)

    try:
        text = repr(value)
    except Exception as exc:  # noqa: BLE001 - repr() can raise arbitrary exceptions
        return f"<unrepresentable {type(value).__name__}: {exc}>"

    return _truncate(text, max_repr_len, is_repr=True)


def _truncate(text: str, max_len: int, *, is_repr: bool) -> str:
    if len(text) <= max_len:
        return text
    suffix = f"...<truncated, {len(text)} chars total>"
    return text[:max_len] + suffix


def safe_locals(local_vars: dict, max_repr_len: int = DEFAULT_MAX_REPR_LEN,
                 max_vars: int = DEFAULT_MAX_VARS) -> dict:
    """Snapshot a locals() dict into a JSON-safe, size-limited dict."""
    result = {}
    for index, (name, value) in enumerate(local_vars.items()):
        if index >= max_vars:
            remaining = len(local_vars) - max_vars
            result["<truncated>"] = f"{remaining} more variable(s) omitted"
            break
        result[name] = safe_value(value, max_repr_len)
    return result
