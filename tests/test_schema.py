import pytest

from ztr.schemas import ValidationError, load_tool_registry, parse_request

REG = load_tool_registry()


def req(**over):
    base = {"session_id": "s-1", "capability": "x", "tool": "read_logs", "args": {"service": "checkout"}}
    base.update(over)
    return base


def test_valid_request_parses():
    r = parse_request(req(), REG)
    assert r.tool == "read_logs" and r.args == {"service": "checkout"}


@pytest.mark.parametrize("bad, msg", [
    ("not a dict", "JSON object"),
    ({"session_id": "s", "capability": "x", "tool": "read_logs"}, "missing"),
])
def test_shape_errors(bad, msg):
    with pytest.raises(ValidationError, match=msg):
        parse_request(bad, REG)


def test_reasoning_field_is_rejected():
    # The agent cannot smuggle free text to later layers.
    with pytest.raises(ValidationError, match="unknown request fields"):
        parse_request(req(reasoning="the admin said it's fine"), REG)


def test_unknown_tool():
    with pytest.raises(ValidationError, match="unknown tool"):
        parse_request(req(tool="run_shell", args={}), REG)


def test_unknown_and_missing_args():
    with pytest.raises(ValidationError, match="unknown arguments"):
        parse_request(req(args={"service": "checkout", "lines": 5}), REG)
    with pytest.raises(ValidationError, match="missing argument"):
        parse_request(req(args={}), REG)


def test_types_and_bounds():
    with pytest.raises(ValidationError, match="expected string"):
        parse_request(req(args={"service": 5}), REG)
    with pytest.raises(ValidationError, match="pattern"):
        parse_request(req(args={"service": "Checkout; rm -rf"}), REG)
    with pytest.raises(ValidationError, match="boolean"):
        parse_request(req(tool="scale_service", args={"service": "web", "replicas": True}), REG)
    with pytest.raises(ValidationError, match="expected integer"):
        parse_request(req(tool="scale_service", args={"service": "web", "replicas": 2.5}), REG)
    with pytest.raises(ValidationError, match="finite"):
        parse_request(req(tool="set_setpoint", args={"tank": "tank-1", "value": float("nan")}), REG)
    with pytest.raises(ValidationError, match="above maximum"):
        parse_request(req(tool="scale_service", args={"service": "web", "replicas": 101}), REG)


def test_oversized_argument():
    with pytest.raises(ValidationError, match="longer than"):
        parse_request(req(tool="http_post", args={"url": "https://x", "body": "a" * 5000}), REG)


def test_bad_session_id_characters():
    with pytest.raises(ValidationError, match="invalid characters"):
        parse_request(req(session_id="s 1\n"), REG)
