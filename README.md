# Replay Debugger Lite

A lightweight, opt-in post-mortem debugger for Python. Wrap a function (or a
block of code) once, and if it ever raises, Replay Debugger Lite automatically
captures a real, line-by-line execution trace -- every local variable's value
at every executed line, leading right up to the crash -- and saves it to disk.
Afterwards you can inspect and step through exactly what happened without
needing to reproduce the bug live.

## The problem

A stack trace tells you *where* a crash happened. It doesn't tell you *how the
program got there* -- the sequence of variable states across the preceding
lines and calls. Developers routinely reconstruct that by hand: add print
statements, re-run, repeat, especially painful when the bug is intermittent or
depends on external/timing state you can't easily reproduce. Full time-travel
debuggers exist, but they're heavyweight, IDE-specific, and generally require
the crash to happen live, under the debugger.

Replay Debugger Lite sits in between: no IDE, no live reproduction required,
just an instrumentation layer built on Python's own `sys.settrace` that
captures the real execution history the moment something goes wrong, so you
can inspect it after the fact.

## Scope boundary -- read this before reaching for it

**This is a debugging tool for scripts and small services, meant to be turned
on deliberately while you're chasing a bug -- it is not, and is not meant to
be, an always-on production tracing layer.**

- Tracing is **opt-in and scoped**: only code inside a `@replay_on_crash`
  decorated function or a `with replay_capture():` block is ever traced.
  Nothing is traced globally, and nothing outside that dynamic call extent is
  touched.
- Line-level tracing via `sys.settrace` has **real, non-trivial CPU
  overhead** on every traced line -- this is genuine, well-known CPython
  behavior, not something this tool works around. Do not decorate hot paths
  in a production service with this and leave it on. Use it during a
  debugging session, on the specific function(s) you're actually
  investigating, then remove it (or gate it behind a flag/env var you control).
- Captured variable values are `repr()`-based snapshots, size-limited and
  truncated (see below) -- they are a diagnostic aid, not a full memory dump.

## Install

```bash
pip install -e .
```

This installs the `replay_debugger_lite` library and the `rdl` CLI
(`console_scripts` entry point) into your environment.

## Quickstart

```python
# examples/sample_crash.py (abridged -- see the real file for the full demo)
from replay_debugger_lite import replay_on_crash

DISCOUNT_RATES = {"WIDGET-1": 0.10, "WIDGET-2": 0.05, "WIDGET-3": 0.00}

def apply_rate(price, quantity, rate):
    return price * quantity * (1 - rate)

@replay_on_crash(save_on_success=True)
def total_after_discount(orders):
    total = 0.0
    for order in orders:
        rate = DISCOUNT_RATES[order["sku"]]  # <-- crashes if a rate is missing
        total += apply_rate(order["price"], order["quantity"], rate)
    return total
```

`examples/sample_crash.py` runs this twice with the *exact same* order batch:
once while `DISCOUNT_RATES` is complete (succeeds), then again after one
entry has been removed from that shared table (crashes) -- a stand-in for the
kind of intermittent, environment-dependent bug (a cache eviction, a partial
config reload, a race) that's genuinely hard to catch by staring at the input
alone.

```bash
python examples/sample_crash.py
```

```
[replay-debugger-lite] captured baseline trace -> .rdl\traces\88457ccfdfd3.json
[replay-debugger-lite] captured crash trace -> .rdl\traces\00922724e77c.json
good run OK: 47.522999999999996
bad run crashed as expected: missing discount rate for 'WIDGET-3'
```

Two real trace files, no reproduction needed -- inspect them:

```bash
rdl list
```

```
TRACE ID       CREATED (UTC)              FUNCTION                 EXCEPTION
88457ccfdfd3   2026-07-20T15:17:34.050816+00:00 total_after_discount     (success / baseline trace)
00922724e77c   2026-07-20T15:17:34.052763+00:00 total_after_discount     KeyError: 'WIDGET-3'
```

```bash
rdl show 00922724e77c
```

```
Trace 00922724e77c
  function   : total_after_discount  (__main__)
  created_at : 2026-07-20T15:17:34.052763+00:00
  exception  : KeyError: 'WIDGET-3'
  captured   : 11 step(s), max_depth=10, max_steps=2000

[0] .../examples/sample_crash.py:46 in total_after_discount() [depth=1]
    orders = "[{'sku': 'WIDGET-1', ...}, {'sku': 'WIDGET-2', ...}, {'sku': 'WIDGET-3', ...}]"
[1] .../examples/sample_crash.py:47 in total_after_discount() [depth=1]
    total = 0.0  (new)
[2] .../examples/sample_crash.py:48 in total_after_discount() [depth=1]
    order = "{'sku': 'WIDGET-1', 'price': 9.99, 'quantity': 3}"  (new)
[3] .../examples/sample_crash.py:49 in total_after_discount() [depth=1]
    rate = 0.1  (new)
[4]   .../examples/sample_crash.py:41 in apply_rate() [depth=2]
    price = 9.99
    quantity = 3
    rate = 0.1
[5] .../examples/sample_crash.py:47 in total_after_discount() [depth=1]
    total: 0.0 -> 26.973
[6] .../examples/sample_crash.py:48 in total_after_discount() [depth=1]
    order: "{'sku': 'WIDGET-1', ...}" -> "{'sku': 'WIDGET-2', ...}"
[7] .../examples/sample_crash.py:49 in total_after_discount() [depth=1]
    rate: 0.1 -> 0.05
[8]   .../examples/sample_crash.py:41 in apply_rate() [depth=2]
    price: 9.99 -> 4.5
    quantity: 3 -> 2
    rate: 0.1 -> 0.05
[9] .../examples/sample_crash.py:47 in total_after_discount() [depth=1]
    total: 26.973 -> 35.522999999999996
[10] .../examples/sample_crash.py:48 in total_after_discount() [depth=1]
    order: "{'sku': 'WIDGET-2', ...}" -> "{'sku': 'WIDGET-3', 'price': 12.0, 'quantity': 1}"

-- exception at crash point --
Traceback (most recent call last):
  ...
KeyError: 'WIDGET-3'
```

Note the nested call into `apply_rate()` at `[depth=2]` -- tracing follows
calls made from inside the decorated function, up to `max_depth`.

Step through it interactively (this replays **recorded data**, it does not
re-execute any code):

```bash
rdl replay 00922724e77c --step
```

```
[0] .../examples/sample_crash.py:46 in total_after_discount() [depth=1]
    orders = "..."
    -- press Enter for next step (Ctrl+C to stop) --
[1] .../examples/sample_crash.py:47 in total_after_discount() [depth=1]
    total = 0.0  (new)
    -- press Enter for next step (Ctrl+C to stop) --
...
```

And compare the good run against the bad run to find exactly where they
diverged:

```bash
rdl diff 88457ccfdfd3 00922724e77c
```

```
Trace A: 88457ccfdfd3  (total_after_discount, success / baseline)
Trace B: 00922724e77c  (total_after_discount, KeyError: 'WIDGET-3')

First divergence at step 11 (length_mismatch):

  A: .../examples/sample_crash.py:49 in total_after_discount() [depth=1]
  B: <trace ended>

  One trace ended while the other kept executing (different step counts).
```

Both runs processed `WIDGET-1` and `WIDGET-2` identically -- the diff
confirms that, then pinpoints exactly the step where the bad run's trace
stops short because the crash happened right there, while the good run's
trace kept going. That's the signal you want for an intermittent bug: same
input, same code, and here's precisely where the two runs' recorded state
parted ways.

## API

```python
from replay_debugger_lite import replay_on_crash, replay_capture

@replay_on_crash                          # bare
@replay_on_crash(max_depth=5,             # or configured
                  max_steps=2000,
                  max_repr_len=200,
                  output_dir=".rdl/traces",
                  save_on_success=False)  # also save a trace when it *doesn't* crash
def my_function(...):
    ...

with replay_capture(name="import-job", max_depth=10):
    ...  # same behavior, for a block instead of a whole function
```

- `max_depth` -- how many call levels deep (from the decorated
  function/block) to actually record line-by-line state for. Deeper calls
  still execute normally; they're just not captured.
- `max_steps` -- captures the **most recent** `max_steps` line-events leading
  up to the crash (a bounded ring buffer), so a long-running loop doesn't
  grow the trace file without bound -- the lead-up to the actual crash is
  always what's kept.
- `max_repr_len` -- caps how long each captured value's `repr()` may be
  before it's truncated (with the original length recorded in the
  truncation marker).
- `output_dir` -- defaults to `.rdl/traces/`.
- `save_on_success=True` -- also persist a trace when the call *doesn't*
  raise. Off by default (only crashes are saved); turn it on when you want a
  known-good baseline trace to `rdl diff` against a failing one.

## CLI

- `rdl list` -- all captured traces (id, timestamp, function, exception).
- `rdl show <trace_id>` -- the full captured sequence, line by line, showing
  what changed in local state at each step, ending at the actual exception.
  `<trace_id>` may be a unique prefix of the full id.
- `rdl replay <trace_id> [--step]` -- walks the captured trace one recorded
  step at a time. `--step` pauses for Enter between steps. This replays
  **recorded data** -- it never re-executes your code.
- `rdl diff <trace_id_a> <trace_id_b>` -- walks both traces in lock-step and
  reports the first point they genuinely differ: a different line reached
  (`control_flow`), the same line but different variable values
  (`variable_state`), or one trace ending before the other
  (`length_mismatch`).

## What gets captured, and what doesn't

- Per traced line: the source location, the function name and call depth,
  every local variable's value at that point, and a timestamp.
- Values are captured via `repr()` (primitives are kept as real JSON
  numbers/strings/booleans/null). Anything whose `repr()` raises, or whose
  representation exceeds `max_repr_len`, is replaced with a truncated string
  that says so explicitly (`...<truncated, N chars total>` or
  `<unrepresentable Type: reason>`) -- trace files never fail to save because
  of a weird object (a socket, a file handle, a generator, ...), and they
  never silently misrepresent what was captured.
- Frames inside the standard library, `site-packages`, and this package
  itself are never traced -- only your own code, within `max_depth` call
  levels of the decorated function/block.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

Covers: capture accuracy against a function with known variable changes,
`max_depth` boundary behavior, truncation of oversized values, safe handling
of objects with a broken `__repr__`, and `diff` correctly locating a genuine
divergence point (variable-state, control-flow, and length-mismatch cases)
between constructed traces.

## License

MIT -- see [LICENSE](LICENSE).
