from replay_debugger_lite.serialize import safe_value, safe_locals


def test_short_string_passes_through_unchanged():
    assert safe_value("hello") == "hello"


def test_primitive_types_pass_through():
    assert safe_value(42) == 42
    assert safe_value(3.14) == 3.14
    assert safe_value(True) is True
    assert safe_value(None) is None


def test_long_string_is_truncated_with_marker():
    long_string = "x" * 500
    result = safe_value(long_string, max_repr_len=50)
    assert len(result) < 500
    assert result.startswith("x" * 50)
    assert "truncated" in result
    assert "500 chars total" in result


def test_long_repr_of_container_is_truncated():
    big_list = list(range(1000))
    result = safe_value(big_list, max_repr_len=50)
    assert isinstance(result, str)
    assert "truncated" in result


class ExplodingRepr:
    def __repr__(self):
        raise RuntimeError("repr blew up")


def test_object_with_broken_repr_does_not_raise():
    result = safe_value(ExplodingRepr())
    assert "unrepresentable" in result
    assert "ExplodingRepr" in result


def test_safe_locals_truncates_variable_count():
    local_vars = {f"var_{i}": i for i in range(10)}
    result = safe_locals(local_vars, max_vars=3)
    assert len(result) == 4  # 3 real vars + the truncation marker
    assert "<truncated>" in result
    assert "7 more variable" in result["<truncated>"]


def test_safe_locals_preserves_all_when_under_limit():
    local_vars = {"a": 1, "b": "two", "c": None}
    result = safe_locals(local_vars, max_vars=10)
    assert result == {"a": 1, "b": "two", "c": None}
