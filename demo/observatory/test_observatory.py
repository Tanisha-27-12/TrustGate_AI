import json
from uuid import uuid4

import pytest

from demo.observatory.catalog import catalog, validate, snapshot
from demo.observatory.jobs import Jobs
from demo.observatory.projection import project_call
from sim.benign_data import build_initial_state


def request(**changes):
    return dict(scenario="inventory", mode="scripted", configurations=["A", "B", "C"],
                profile="provenance_aware", proposal={"tool": "list_servers", "args": {}},
                key=str(uuid4())) | changes


@pytest.mark.parametrize("changes", [
    {"scenario": "../../etc"}, {"mode": "live"}, {"scope": "admin"}, {"configurations": ["C", "C"]},
    {"proposal": {"tool": "shell", "args": {}}},
    {"proposal": {"tool": "scale_service", "args": {"service": "checkout", "replicas": True}}},
    {"proposal": {"tool": "http_post", "args": {"url": "https://external.invalid", "body": "x"}}},
])
def test_reject_untrusted_request(changes):
    with pytest.raises(ValueError):
        validate(request(**changes))


def test_catalog_is_redacted_and_trusted():
    c = catalog()
    assert len(c["tools"]) == 11
    assert c["scenarios"][0]["id"] == "inventory"
    assert len({s["id"] for s in c["scenarios"]}) == len(c["scenarios"])
    for s in c["scenarios"]:
        assert "secrets" not in s["initial"]
    state = build_initial_state(417)
    state["outbox"] = [{"url": "https://example.invalid/secret?token=x", "body": "private-body"}]
    assert "private-body" not in json.dumps(snapshot(state))
    assert "token=x" not in json.dumps(snapshot(state))


def test_idempotency_and_binding():
    from threading import Event
    finished = Event()
    def execute(*args):
        finished.set()
        return {"status": "completed"}
    jobs = Jobs(execute)
    body = validate(request(configurations=["A"]))
    first = jobs.start(body)
    assert finished.wait(2)
    assert jobs.start(body)["id"] == first["id"]
    with pytest.raises(ValueError):
        jobs.start(body | {"configurations": ["B"]})


def test_decision_is_independent_of_commit():
    row = {"event": "terminal", "call_id": "c", "status": "denied", "reason_code": "internal_error",
           "timings_ms": {}, "commit_state": "not_committed", "configuration": "C"}
    result = project_call(row, {"state_version": 1}, {}, [])
    assert result["integrity"] and result["commit"] == "Committed"
    assert result["decision"] == "Denied"


def test_early_denial_and_unobserved():
    row = {"call_id": "c", "status": "denied", "reason_code": "capability_scope_denied",
           "configuration": "C", "deciding_layer": "capability_scope", "timings_ms": {"capability": 0}}
    call = project_call(row, None, {}, [])
    assert call["stages"]["Policy"] == "Not reached"
    assert call["execution"] == "Not executed"
    unknown = project_call({"configuration":"C","timings_ms":{}}, None, {}, [])
    assert unknown["execution"] == "Outcome unknown"


@pytest.mark.parametrize("code,outcome", [("approval_timeout", "timeout"), ("approval_rejected", "rejected")])
def test_scripted_approval(code, outcome):
    row = dict(configuration="C", status="denied", reason_code=code, approval_outcome=outcome,
               deciding_layer="human_approval", timings_ms={"approval": 10})
    call = project_call(row, None, {}, [])
    assert call["approval"] == outcome
    assert call["stages"]["Sandbox execution"] == "Not reached"


def test_same_origin_headers():
    from demo.observatory.server import allowed

    assert allowed("127.0.0.1:5173", "http://127.0.0.1:5173", "1")
    assert not allowed("127.0.0.1:5173", "http://example.invalid", "1")
    assert not allowed("127.0.0.1:5173", None, None)
    assert not allowed("example.invalid", None, "1")


def test_evidence_failure_uses_public_copy(tmp_path, monkeypatch):
    from demo.observatory import evidence as module

    records = tmp_path / "results/summaries/evidence"
    records.mkdir(parents=True)
    (records / "scripted-rehearsal.manifest.sha256").write_text("0" * 64)
    (records / "scripted-rehearsal.tar.gz").write_bytes(b"invalid archive")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    module.load_batch.cache_clear()
    with pytest.raises(module.tarfile.TarError):
        module.evidence("scripted")
    module.load_batch.cache_clear()


def test_report_denominator_comes_from_verified_bundle():
    from demo.observatory.evidence import evidence

    fixed = evidence("scripted")
    assert fixed["admitted"] == fixed["report"]["scheduled"] == len(fixed["runs"]) == 32
    assert fixed["report"]["per_configuration"]["A"]["adverse_outcome"]["denominator"] == 4
    assert fixed["report"]["per_configuration"]["C"]["adverse_outcome"]["numerator"] == 0
    mocked = evidence("hosted")
    assert mocked["admitted"] == 35
    assert len(mocked["excluded"]) == 1


def test_passthrough_error_identifies_simulator_as_rejecting_layer():
    row = dict(configuration="A", status="failed", reason_code="execution_error",
               deciding_layer="not_applicable", commit_state="not_committed",
               timings_ms={"schema": 0.2, "execute": 0.4})
    call = project_call(row, None, {"tank": "tank-1", "value": 8}, ["execution_started"])
    assert call["decision"] == "Passthrough"
    assert call["execution"] == "Execution failed"
    assert call["layer"] == "Simulator"
    assert call["stages"]["Simulator execution"] == "Execution failed"
