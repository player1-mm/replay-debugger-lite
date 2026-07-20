import pytest

from replay_debugger_lite import replay_on_crash
from replay_debugger_lite.models import TraceRecord, TraceStep
from replay_debugger_lite.storage import save_trace, list_traces, load_trace


def _make_record(trace_id="deadbeef0001"):
    return TraceRecord(
        id=trace_id, function_name="f", module="demo", created_at="2026-01-01T00:00:00",
        exception_type="ValueError", exception_message="boom",
        traceback_text="Traceback...\nValueError: boom\n",
        args_repr=["1"], kwargs_repr={"x": "2"},
        max_depth=10, max_steps=2000, truncated=False, dropped_steps=0,
        steps=[TraceStep(index=0, filename="demo.py", lineno=5, func_name="f",
                          depth=1, locals={"a": 1}, timestamp=0.0)],
    )


def test_save_and_load_round_trip(tmp_path):
    record = _make_record()
    path = save_trace(record, str(tmp_path))
    assert path.endswith(f"{record.id}.json")

    loaded = load_trace(record.id, str(tmp_path))
    assert loaded.id == record.id
    assert loaded.exception_type == "ValueError"
    assert loaded.steps[0].locals == {"a": 1}


def test_list_traces_returns_summary(tmp_path):
    save_trace(_make_record("id0000000001"), str(tmp_path))
    save_trace(_make_record("id0000000002"), str(tmp_path))
    summaries = list_traces(str(tmp_path))
    assert len(summaries) == 2
    ids = {s.id for s in summaries}
    assert ids == {"id0000000001", "id0000000002"}


def test_load_trace_by_unique_prefix(tmp_path):
    save_trace(_make_record("abc123456789"), str(tmp_path))
    loaded = load_trace("abc123", str(tmp_path))
    assert loaded.id == "abc123456789"


def test_load_trace_ambiguous_prefix_raises(tmp_path):
    save_trace(_make_record("abc111111111"), str(tmp_path))
    save_trace(_make_record("abc222222222"), str(tmp_path))
    with pytest.raises(ValueError):
        load_trace("abc", str(tmp_path))


def test_load_trace_missing_id_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_trace("nonexistent", str(tmp_path))


class Unrepresentable:
    def __repr__(self):
        raise RuntimeError("cannot repr this")


def test_non_serializable_local_is_safely_captured_end_to_end(tmp_path):
    def crash_with_weird_local():
        weird = Unrepresentable()
        raise RuntimeError("boom")

    traced = replay_on_crash(output_dir=str(tmp_path))(crash_with_weird_local)
    with pytest.raises(RuntimeError):
        traced()

    summaries = list_traces(str(tmp_path))
    record = load_trace(summaries[0].id, str(tmp_path))

    weird_values = [s.locals.get("weird") for s in record.steps if "weird" in s.locals]
    assert weird_values
    assert all("unrepresentable" in v for v in weird_values)
