import pytest

from replay_debugger_lite import replay_on_crash, replay_capture
from replay_debugger_lite.storage import list_traces, load_trace


def accumulate(n):
    total = 0
    for i in range(n):
        total += i
        if i == 3:
            raise ValueError("boom at 3")
    return total


def test_decorator_captures_known_variable_progression(tmp_path):
    traced = replay_on_crash(output_dir=str(tmp_path))(accumulate)

    with pytest.raises(ValueError):
        traced(10)

    summaries = list_traces(str(tmp_path))
    assert len(summaries) == 1
    assert summaries[0].function_name == "accumulate"
    assert summaries[0].exception_type == "ValueError"

    record = load_trace(summaries[0].id, str(tmp_path))
    assert record.exception_type == "ValueError"
    assert record.exception_message == "boom at 3"
    assert len(record.steps) > 0

    # total accumulates 0+1+2+3 = 6 by the time i reaches 3 and raises
    crash_locals = [s.locals for s in record.steps if s.locals.get("i") == 3]
    assert any(loc.get("total") == 6 for loc in crash_locals)

    # earlier iterations should also have been captured with correct state
    i_values_seen = {s.locals.get("i") for s in record.steps if "i" in s.locals}
    assert {0, 1, 2, 3}.issubset(i_values_seen)


def test_decorator_does_not_save_trace_on_success(tmp_path):
    traced = replay_on_crash(output_dir=str(tmp_path))(accumulate)
    result = traced(2)
    assert result == 1  # 0 + 1
    assert list_traces(str(tmp_path)) == []


def test_decorator_saves_baseline_trace_when_requested(tmp_path):
    traced = replay_on_crash(output_dir=str(tmp_path), save_on_success=True)(accumulate)
    traced(2)
    summaries = list_traces(str(tmp_path))
    assert len(summaries) == 1
    assert summaries[0].exception_type == ""


def test_bare_decorator_without_parentheses(tmp_path):
    @replay_on_crash
    def divide(a, b):
        return a / b

    with pytest.raises(ZeroDivisionError):
        divide(1, 0)


def test_context_manager_captures_block_locals(tmp_path):
    with pytest.raises(KeyError):
        with replay_capture(name="block_test", output_dir=str(tmp_path)):
            data = {"a": 1}
            missing = data["does_not_exist"]

    summaries = list_traces(str(tmp_path))
    assert len(summaries) == 1
    record = load_trace(summaries[0].id, str(tmp_path))
    assert record.exception_type == "KeyError"
    assert any(s.locals.get("data") == "{'a': 1}" for s in record.steps)


def test_max_depth_limits_nested_call_tracing(tmp_path):
    def level3():
        raise RuntimeError("deep failure")

    def level2():
        level3()

    def level1():
        level2()

    traced = replay_on_crash(output_dir=str(tmp_path), max_depth=1)(level1)
    with pytest.raises(RuntimeError):
        traced()

    summaries = list_traces(str(tmp_path))
    record = load_trace(summaries[0].id, str(tmp_path))
    func_names = {s.func_name for s in record.steps}
    # depth=1 should only capture level1 itself, not level2/level3
    assert func_names == {"level1"}
