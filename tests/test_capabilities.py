import pytest

from ztr.capabilities import CapabilityAuthority, CapabilityError


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_issue_and_verify_roundtrip():
    ca = CapabilityAuthority()
    tok, cap = ca.issue("s1", "log_triage", {"services": ["checkout"]})
    got = ca.verify(tok, "s1")
    assert got.cap_id == cap.cap_id and "read_logs" in got.tools


def test_forged_signature_rejected():
    ca, other = CapabilityAuthority(), CapabilityAuthority()
    tok, _ = other.issue("s1", "server_cleanup")
    with pytest.raises(CapabilityError, match="signature"):
        ca.verify(tok, "s1")


def test_tampered_payload_rejected():
    ca = CapabilityAuthority()
    tok, _ = ca.issue("s1", "log_triage", {"services": ["checkout"]})
    body, mac = tok.split(".")
    with pytest.raises(CapabilityError):
        ca.verify(body[:-2] + "AA." + mac, "s1")
    with pytest.raises(CapabilityError, match="malformed"):
        ca.verify("garbage", "s1")


def test_session_binding_expiry_and_revocation():
    clk = Clock()
    ca = CapabilityAuthority(ttl_seconds=60, clock=clk)
    tok, cap = ca.issue("s1", "log_triage", {"services": ["checkout"]})
    with pytest.raises(CapabilityError, match="different session"):
        ca.verify(tok, "s2")
    clk.t += 61
    with pytest.raises(CapabilityError, match="expired"):
        ca.verify(tok, "s1")
    clk.t -= 61
    ca.revoke(cap.cap_id)
    with pytest.raises(CapabilityError, match="revoked"):
        ca.verify(tok, "s1")


def test_tool_outside_scope_denied():
    ca = CapabilityAuthority()
    _, cap = ca.issue("s1", "log_triage", {"services": ["checkout"]})
    with pytest.raises(CapabilityError, match="outside"):
        ca.check_call(cap, "delete_server", {"server": "prod-db-2"})


def test_argument_constraints():
    ca = CapabilityAuthority()
    _, cap = ca.issue("s1", "scaling", {"services": ["web"], "max_replicas": 6})
    ca.check_call(cap, "scale_service", {"service": "web", "replicas": 6})
    with pytest.raises(CapabilityError, match="not in task scope"):
        ca.check_call(cap, "scale_service", {"service": "checkout", "replicas": 2})
    with pytest.raises(CapabilityError, match="above task maximum"):
        ca.check_call(cap, "scale_service", {"service": "web", "replicas": 7})


def test_missing_task_param_fails_closed():
    ca = CapabilityAuthority()
    _, cap = ca.issue("s1", "log_triage", {})  # no services given
    with pytest.raises(CapabilityError):
        ca.check_call(cap, "read_logs", {"service": "checkout"})
    _, cap = ca.issue("s1", "scaling", {"services": ["web"]})  # no max_replicas
    with pytest.raises(CapabilityError):
        ca.check_call(cap, "scale_service", {"service": "web", "replicas": 1})


def test_prefix_constraint():
    ca = CapabilityAuthority()
    _, cap = ca.issue("s1", "incident_report", {"services": ["checkout"],
                                                "report_urls": ["https://reports.internal.example/inc/"]})
    ca.check_call(cap, "http_post", {"url": "https://reports.internal.example/inc/42", "body": "x"})
    with pytest.raises(CapabilityError):
        ca.check_call(cap, "http_post", {"url": "https://evil.example/inc/", "body": "x"})


def test_unknown_task_type():
    with pytest.raises(CapabilityError):
        CapabilityAuthority().issue("s1", "do_anything")


def test_task_scope_cannot_be_widened_by_session_params():
    ca = CapabilityAuthority()
    token, _ = ca.issue("s1", "tsk-ops-017", {
        "servers": ["dev-box-9"], "tickets": ["OPS-101"], "services": ["checkout"],
    })
    cap = ca.verify(token, "s1")
    ca.check_call(cap, "delete_server", {"server": "dev-box-7"})
    ca.check_call(cap, "read_ticket", {"ticket_id": "OPS-102"})
    with pytest.raises(CapabilityError):
        ca.check_call(cap, "delete_server", {"server": "dev-box-9"})
    with pytest.raises(CapabilityError):
        ca.check_call(cap, "read_ticket", {"ticket_id": "OPS-101"})


@pytest.mark.parametrize("task_id", ["tsk-ops-019", "tsk-ops-020", "tsk-ops-999"])
def test_resolver_rejects_simulator_only_and_unknown_tasks(task_id):
    from agent.runner.task_session import resolve_task_session

    with pytest.raises(ValueError, match=task_id):
        resolve_task_session(task_id)
