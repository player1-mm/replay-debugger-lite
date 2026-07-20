"""``rdl`` command-line interface: list / show / replay / diff captured traces."""

from __future__ import annotations

import argparse
import sys
from typing import Optional

from .diff import UNSET, diff_locals, find_divergence
from .models import TraceRecord, TraceStep
from .storage import list_traces, load_trace


def _format_location(step: TraceStep) -> str:
    indent = "  " * (step.depth - 1) if step.depth > 0 else ""
    return f"{indent}{step.filename}:{step.lineno} in {step.func_name}() [depth={step.depth}]"


def _print_step(step: TraceStep, prev_locals: Optional[dict]) -> None:
    print(f"[{step.index}] {_format_location(step)}")
    if prev_locals is None:
        if step.locals:
            for name, value in step.locals.items():
                print(f"    {name} = {value!r}")
        else:
            print("    (no locals)")
    else:
        changes = diff_locals(prev_locals, step.locals)
        if changes:
            for change in changes:
                if change.value_a == UNSET:
                    print(f"    {change.name} = {change.value_b!r}  (new)")
                else:
                    print(f"    {change.name}: {change.value_a!r} -> {change.value_b!r}")
        else:
            print("    (no change)")


def _print_header(record: TraceRecord) -> None:
    print(f"Trace {record.id}")
    print(f"  function   : {record.function_name}  ({record.module})")
    print(f"  created_at : {record.created_at}")
    if record.exception_type:
        print(f"  exception  : {record.exception_type}: {record.exception_message}")
    else:
        print("  exception  : (none -- this is a successful/baseline trace)")
    print(f"  captured   : {len(record.steps)} step(s), max_depth={record.max_depth}, "
          f"max_steps={record.max_steps}")
    if record.truncated:
        print(f"  NOTE       : trace was truncated -- {record.dropped_steps} earlier "
              f"step(s) were dropped to stay within max_steps (most recent steps kept)")
    print()


def _print_footer(record: TraceRecord) -> None:
    print()
    if record.exception_type:
        print("-- exception at crash point --")
        print(record.traceback_text.rstrip())
    else:
        print("-- end of trace (no exception -- successful/baseline run) --")


def cmd_list(args: argparse.Namespace) -> int:
    summaries = list_traces(args.dir)
    if not summaries:
        print(f"No traces found in {args.dir or '.rdl/traces'}")
        return 0
    print(f"{'TRACE ID':<14} {'CREATED (UTC)':<26} {'FUNCTION':<24} EXCEPTION")
    for summary in summaries:
        if summary.exception_type:
            exc = f"{summary.exception_type}: {summary.exception_message}"
        else:
            exc = "(success / baseline trace)"
        print(f"{summary.id:<14} {summary.created_at:<26} {summary.function_name:<24} {exc}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    record = load_trace(args.trace_id, args.dir)
    _print_header(record)

    prev_by_depth = {}
    for step in record.steps:
        _print_step(step, prev_by_depth.get(step.depth))
        prev_by_depth[step.depth] = step.locals

    _print_footer(record)
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    record = load_trace(args.trace_id, args.dir)
    _print_header(record)
    print("Replaying captured state -- this walks through RECORDED data, it does not")
    print("re-execute any code.")
    print()

    prev_by_depth = {}
    for step in record.steps:
        _print_step(step, prev_by_depth.get(step.depth))
        prev_by_depth[step.depth] = step.locals
        if args.step:
            try:
                input("    -- press Enter for next step (Ctrl+C to stop) --")
            except (EOFError, KeyboardInterrupt):
                print("\n(replay stopped early)")
                return 0
        else:
            print()

    _print_footer(record)
    return 0


def _trace_outcome(record: TraceRecord) -> str:
    if record.exception_type:
        return f"{record.exception_type}: {record.exception_message}"
    return "success / baseline"


def cmd_diff(args: argparse.Namespace) -> int:
    record_a = load_trace(args.trace_id_a, args.dir)
    record_b = load_trace(args.trace_id_b, args.dir)

    print(f"Trace A: {record_a.id}  ({record_a.function_name}, {_trace_outcome(record_a)})")
    print(f"Trace B: {record_b.id}  ({record_b.function_name}, {_trace_outcome(record_b)})")
    print()

    result = find_divergence(record_a, record_b)
    if result is None:
        print("No divergence found -- traces are identical.")
        return 0

    print(f"First divergence at step {result.index} ({result.kind}):")
    print()
    if result.step_a is not None:
        print(f"  A: {_format_location(result.step_a)}")
    else:
        print("  A: <trace ended>")
    if result.step_b is not None:
        print(f"  B: {_format_location(result.step_b)}")
    else:
        print("  B: <trace ended>")

    if result.kind == "variable_state":
        print()
        print("  Changed variables:")
        for change in result.changed_vars:
            print(f"    {change.name}: A={change.value_a!r}  B={change.value_b!r}")
    elif result.kind == "control_flow":
        print()
        print("  Execution took different lines -- control flow diverged before "
              "any variable comparison was possible at this step.")
    elif result.kind == "length_mismatch":
        print()
        print("  One trace ended while the other kept executing (different step counts).")

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rdl",
        description="Replay Debugger Lite -- inspect crash traces captured by "
                     "@replay_on_crash / replay_capture().",
    )
    parser.add_argument("--dir", default=None,
                         help="trace directory (default: .rdl/traces)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="list captured traces")
    list_parser.set_defaults(func=cmd_list)

    show_parser = subparsers.add_parser("show", help="print a full captured trace")
    show_parser.add_argument("trace_id")
    show_parser.set_defaults(func=cmd_show)

    replay_parser = subparsers.add_parser(
        "replay", help="step through a captured trace (replays recorded data, "
                        "does not re-execute code)")
    replay_parser.add_argument("trace_id")
    replay_parser.add_argument("--step", action="store_true",
                                help="pause for Enter between each recorded step")
    replay_parser.set_defaults(func=cmd_replay)

    diff_parser = subparsers.add_parser(
        "diff", help="find the first point where two traces diverge")
    diff_parser.add_argument("trace_id_a")
    diff_parser.add_argument("trace_id_b")
    diff_parser.set_defaults(func=cmd_diff)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
