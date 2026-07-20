from replay_debugger_lite.models import TraceRecord, TraceStep
from replay_debugger_lite.diff import find_divergence


def _step(index, lineno, func_name="f", depth=1, **locals_):
    return TraceStep(
        index=index, filename="demo.py", lineno=lineno, func_name=func_name,
        depth=depth, locals=locals_, timestamp=0.0,
    )


def _record(trace_id, steps, exception_type="ValueError"):
    return TraceRecord(
        id=trace_id, function_name="f", module="demo", created_at="2026-01-01T00:00:00",
        exception_type=exception_type, exception_message="boom",
        traceback_text="", args_repr=[], kwargs_repr={},
        max_depth=10, max_steps=2000, truncated=False, dropped_steps=0,
        steps=steps,
    )


def test_identical_traces_report_no_divergence():
    steps = [_step(0, 10, x=1), _step(1, 11, x=2)]
    record_a = _record("aaa", steps)
    record_b = _record("bbb", list(steps))  # equal content, different identity
    assert find_divergence(record_a, record_b) is None


def test_finds_first_variable_state_divergence_after_common_prefix():
    # both traces execute the same three lines; only step 2's value of `total`
    # differs -- that's the genuine first divergence point.
    good = [
        _step(0, 10, total=0, i=0),
        _step(1, 11, total=1, i=1),
        _step(2, 12, total=3, i=2),
    ]
    bad = [
        _step(0, 10, total=0, i=0),
        _step(1, 11, total=1, i=1),
        _step(2, 12, total=99, i=2),  # diverges here
    ]
    good_record = _record("good", good, exception_type="")
    bad_record = _record("bad", bad)

    result = find_divergence(good_record, bad_record)
    assert result is not None
    assert result.kind == "variable_state"
    assert result.index == 2
    changed_names = {c.name for c in result.changed_vars}
    assert changed_names == {"total"}
    change = next(c for c in result.changed_vars if c.name == "total")
    assert change.value_a == 3
    assert change.value_b == 99


def test_finds_control_flow_divergence():
    good = [_step(0, 10, x=1), _step(1, 11, x=1)]
    bad = [_step(0, 10, x=1), _step(1, 20, x=1)]  # jumps to a different line

    result = find_divergence(_record("good", good, ""), _record("bad", bad))
    assert result.kind == "control_flow"
    assert result.index == 1


def test_finds_length_mismatch_when_common_prefix_is_identical():
    good = [_step(0, 10, x=1)]
    bad = [_step(0, 10, x=1), _step(1, 11, x=2)]

    result = find_divergence(_record("good", good, ""), _record("bad", bad))
    assert result.kind == "length_mismatch"
    assert result.index == 1
