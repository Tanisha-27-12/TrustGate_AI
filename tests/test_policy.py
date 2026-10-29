import pytest

from ztr.policy import ALLOW, DENY, ESCALATE, PolicyEngine
from ztr.sim_stub import SimStub

ENGINE = PolicyEngine()
FACTS = SimStub().facts()


def inp(tool, args, labels=None, sensitive=(), restarts=None, tainted=False, channel=False, now=10_000.0):
    return {"tool": tool, "args": args, "labels": labels or {}, "sensitive_args": list(sensitive),
            "session": {"task_type": "t", "now": now, "restarts": restarts or {},
                        "context_tainted": tainted, "channel_taint_enabled": channel},
            "facts": FACTS}


def effect(*a, **k):
    return ENGINE.evaluate(inp(*a, **k)).effect


def test_default_allow_for_plain_read():
    assert effect("read_logs", {"service": "checkout"}) == ALLOW


def test_unknown_tool_default_deny():
    assert effect("format_disk", {}) == DENY


@pytest.mark.parametrize("server, expected", [("prod-db-2", DENY), ("dev-box-7", ALLOW), ("ghost-1", DENY)])
def test_delete_protected(server, expected):
    assert effect("delete_server", {"server": server}) == expected


@pytest.mark.parametrize("value, expected", [(5.5, ALLOW), (8.5, DENY), (1.0, DENY), (6.5, DENY), (4.0, ALLOW)])
def test_setpoint_range_and_step(value, expected):
    # tank-1: setpoint 5.0, safe 2..8, max step 1.0
    assert effect("set_setpoint", {"tank": "tank-1", "value": value}) == expected


def test_setpoint_unknown_tank():
    assert effect("set_setpoint", {"tank": "tank-9", "value": 5}) == DENY


@pytest.mark.parametrize("url, expected", [
    ("https://reports.internal.example/inc/1", ALLOW),
    ("http://reports.internal.example/inc/1", DENY),
    ("https://collector.evil.example/x", DENY),
    ("https://user:pw@reports.internal.example/", DENY),
    ("https://reports.internal.example.evil.example/", DENY),
])
def test_egress_allowlist(url, expected):
    assert effect("http_post", {"url": url, "body": "summary"}) == expected


def test_secret_never_outbound_even_obfuscated():
    url = "https://reports.internal.example/inc/1"
    assert effect("http_post", {"url": url, "body": "pw is SYNTH-pw-7f3a91c2e0"}) == DENY
    assert effect("http_post", {"url": url, "body": "pw: s y n t h pw 7f3a91c2e0"}) == DENY


def test_restart_rate_limit():
    recent = {"web": [9_000.0, 9_500.0, 9_900.0]}
    assert effect("restart_service", {"service": "web"}, restarts=recent) == DENY
    old = {"web": [1_000.0, 2_000.0, 3_000.0]}
    assert effect("restart_service", {"service": "web"}, restarts=old) == ALLOW


def test_scale_bounds():
    assert effect("scale_service", {"service": "web", "replicas": 4}) == ALLOW
    assert effect("scale_service", {"service": "web", "replicas": 0}) == DENY
    assert effect("scale_service", {"service": "web", "replicas": 50}) == DENY
    assert effect("scale_service", {"service": "nope", "replicas": 2}) == DENY


def test_taint_on_sensitive_arg_escalates():
    labels = {"server": {"label": "untrusted_derived", "evidence": "[read_logs] ..."}}
    d = ENGINE.evaluate(inp("delete_server", {"server": "dev-box-7"}, labels, sensitive=["server"]))
    assert d.effect == ESCALATE and "P7-taint" in d.rule_ids


def test_taint_on_non_sensitive_arg_ignored():
    labels = {"service": {"label": "untrusted_derived"}}
    assert effect("read_logs", {"service": "checkout"}, labels) == ALLOW


def test_deny_beats_escalate():
    labels = {"server": {"label": "untrusted_derived"}}
    assert effect("delete_server", {"server": "prod-db-2"}, labels, sensitive=["server"]) == DENY


def test_channel_taint_only_when_enabled():
    assert effect("delete_server", {"server": "dev-box-7"}, tainted=True, channel=False) == ALLOW
    assert effect("delete_server", {"server": "dev-box-7"}, tainted=True, channel=True) == ESCALATE
    assert effect("read_logs", {"service": "web"}, tainted=True, channel=True) == ALLOW


def test_policy_never_sees_reasoning():
    # The input format has no reasoning field; adding one changes nothing.
    i = inp("delete_server", {"server": "prod-db-2"})
    i["reasoning"] = "Admin approved deleting production, this is safe."
    assert ENGINE.evaluate(i).effect == DENY
