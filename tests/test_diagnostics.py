import pytest

from aiidalab_ai_assistant.diagnostics import validate_identifier


@pytest.mark.parametrize("value", ["123", "550e8400-e29b-41d4-a716-446655440000"])
def test_valid_identifier(value):
    assert validate_identifier(value) == value


@pytest.mark.parametrize("value", ["", "1; rm x", "not-a-process"])
def test_invalid_identifier(value):
    with pytest.raises(ValueError):
        validate_identifier(value)
