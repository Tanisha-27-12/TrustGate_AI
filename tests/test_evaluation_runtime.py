"""Synthetic fault and ingress checks for candidate evaluation evidence."""

import http.client
import json
import socket
import urllib.error
import urllib.request

import pytest

from agent.runner.trial_runner import _open_session, _serve
from sim.simulator import Simulator
from ztr.gateway import Gateway, PassthroughGateway
from ztr.sandbox import InlineExecutor

MARKER = "SYNTHETIC_PRIVATE_MARKER"


@pytest.fixture
def runtime(tmp_path):
    from ztr.evaluation import Evaluation

    sim = Simulator()
    workspace = Evaluation.create(tmp_path / "private", tmp_path / "evidence", sim, "C")
    gateway = Gateway(sim, evaluation=workspace, executor=InlineExecutor("sim.simulator"))
    return sim, workspace, gateway


def post(url, data, *, headers=None):
    req = urllib.request.Request(url + "/v1/call", data=data, headers=headers or {})
    try:
        response = urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


@pytest.mark.parametrize("body", [
    b"{", b'{"args":{"secret":"SYNTHETIC_PRIVATE_MARKER","secret":1}}',
    b'{"args":1e999}', b'{"args":NaN}', b"z" * 65537, b"[]",
    b'{"request_id":false,"SYNTHETIC_PRIVATE_MARKER":""}',
])
def test_strict_ingress(runtime, body, monkeypatch):
    sim, workspace, gateway = runtime
    before = sim.snapshot()

    def forbidden(*args, **kwargs):
        pytest.fail("invalid ingress reached the executor")

    monkeypatch.setattr(gateway.executor, "run", forbidden)
    with _serve(gateway, MARKER) as url:
        code, reply = post(url, body)
    assert code in {200, 400}
    assert reply["status"] == "denied"
    assert sim.snapshot() == before
    assert [row["event"] for row in workspace.audit.rows] == ["request_received", "terminal"]
    assert workspace.audit.rows[-1]["commit_state"] == "not_committed"
    assert MARKER not in workspace.audit.path.read_text() + json.dumps(reply)


def test_preparation_failure_keeps_state(runtime, monkeypatch):
    sim, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout.", "service_recovery", {"services": ["checkout"]})
    before = sim.snapshot()
    append = workspace.audit.append

    def fail(event, **fields):
        if event == "prepared":
            with workspace.audit.path.open("ab") as file:
                file.write(b'{"partial":')
            raise OSError(MARKER)
        return append(event, **fields)

    monkeypatch.setattr(workspace.audit, "append", fail)
    reply = gateway.handle(call(session))
    assert reply["status"] == "denied"
    assert reply["layer"] == "audit"
    assert reply["audit_seq"] is None
    assert sim.snapshot() == before
    assert workspace.store.version == 0
    assert workspace.audit.path.read_bytes().endswith(b'{"partial":')
    assert MARKER not in json.dumps(reply)


def call(session, tool="restart_service", args=None):
    return {k: session[k] for k in ("session_id", "capability")} | {
        "tool": tool, "args": {"service": "checkout"} if args is None else args,
    }


def test_recover_commit_and_terminal_without_resubmission(runtime, monkeypatch):
    from ztr.evaluation import Evaluation

    sim, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout.", "service_recovery", {"services": ["checkout"]})
    before = sim.snapshot()
    append = workspace.audit.append

    def fail(event, **fields):
        if event == "terminal":
            raise ConnectionAbortedError(MARKER)
        return append(event, **fields)

    with monkeypatch.context() as injected:
        injected.setattr(workspace.audit, "append", fail)
        with _serve(gateway, MARKER) as url:
            with pytest.raises(http.client.RemoteDisconnected):
                post(url, json.dumps(call(session)).encode())
    assert workspace.store.version == 1
    assert sim.snapshot() != before
    changed = sim.snapshot()
    workspace.close()
    sim = Simulator()
    recovered = Evaluation.resume(workspace.private, workspace.audit.path.parent, sim, workspace.run_id, "C")
    recovered.recover()
    recovered.recover()
    terminal = [row for row in recovered.audit.rows if row["event"] == "terminal"]
    assert len(terminal) == 1
    assert terminal[0]["commit_state"] == "committed"
    assert recovered.store.version == 1
    assert sim.snapshot() == changed
    assert MARKER not in recovered.audit.path.read_text()


@pytest.mark.parametrize("configuration", ["A", "B", "C"])
def test_evaluation_preserves_v1_shapes_and_redacts(tmp_path, configuration):
    from ztr.evaluation import Evaluation

    sim = Simulator()
    workspace = Evaluation.create(tmp_path / "private", tmp_path / "evidence", sim, configuration)
    gateway = (Gateway(sim, evaluation=workspace, executor=InlineExecutor("sim.simulator"))
               if configuration == "C" else PassthroughGateway(sim, name=configuration, evaluation=workspace))
    with _serve(gateway, MARKER) as url:
        session = _open_session(url, MARKER, {"instruction": MARKER, "task_type": "service_recovery",
                                             "task_params": {"services": ["checkout"]}})
        status, reply = post(url, json.dumps(call(session) | {"request_id": MARKER}).encode())
    assert status == 200 and reply["status"] == "ok"
    assert set(reply) == {"request_id", "status", "layer", "reason", "tier", "result", "provenance",
                          "timings_ms", "audit_seq"}
    assert (reply["tier"] == "medium") == (configuration == "C")
    assert reply["audit_seq"] == workspace.audit.rows[-1]["seq"]
    assert MARKER not in workspace.audit.path.read_text()


def test_absolute_deadline_prevents_commit(runtime):
    sim, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout", "service_recovery", {"services": ["checkout"]})
    before = sim.snapshot()
    reply = gateway.handle(call(session), deadline=0)
    assert reply["status"] == "denied"
    assert workspace.store.version == 0 and sim.snapshot() == before
    assert workspace.audit.rows[-1]["reason_code"] == "timeout"


def test_lost_reply_after_terminal_reconciles_once(runtime, monkeypatch):
    from agent.runner.trial_evaluation import RegisteredTransport, reconcile

    sim, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout", "service_recovery", {"services": ["checkout"]})
    raw = call(session)
    action = raw["tool"], raw["args"]
    original = gateway.handle

    def lost(*args, **kwargs):
        from ztr.evaluation import ReplyUnavailable

        assert original(*args, **kwargs)["status"] == "ok"
        raise ReplyUnavailable

    monkeypatch.setattr(gateway, "handle", lost)
    with _serve(gateway, MARKER) as url:
        transport = RegisteredTransport(url, {k: session[k] for k in ("session_id", "capability")},
                                        workspace, [action])
        with pytest.raises(http.client.RemoteDisconnected):
            transport.send(raw)
        with pytest.raises(ValueError, match="unavailable"):
            transport.send(raw)
    workspace.recover()
    proposal, = reconcile(workspace.store.proposals(), workspace.finalize())
    assert proposal["transport"] == "unavailable" and proposal["status"] == "completed"
    assert workspace.store.version == 1


def test_alert_failure_preserves_committed_outcome(runtime, monkeypatch):
    from ztr.evaluation import ReplyUnavailable

    sim, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout", "service_recovery", {"services": ["checkout"]})
    def unavailable(_):
        raise OSError(MARKER)
    monkeypatch.setattr(gateway, "_alert_sink", unavailable)
    with pytest.raises(ReplyUnavailable):
        gateway.handle(call(session))
    workspace.recover()
    terminal, = [r for r in workspace.finalize() if r["event"] == "terminal"]
    assert terminal["status"] == "completed" and terminal["state_version"] == 1
    assert MARKER not in workspace.audit.path.read_text()


@pytest.mark.parametrize("framing", [b"Content-Length: -1", b"Content-Length: 9\r\nContent-Length: 0",
                                    b"Transfer-Encoding: chunked", b"Content-Length: 12"])
def test_reject_bad_http_framing(runtime, framing):
    _, workspace, gateway = runtime
    with _serve(gateway, MARKER) as url:
        with socket.create_connection(("127.0.0.1", int(url.rsplit(":", 1)[1]))) as sock:
            sock.sendall(b"POST /v1/call HTTP/1.0\r\n" + framing + b"\r\n\r\n{")
            sock.shutdown(socket.SHUT_WR)
            assert b"400" in sock.recv(1024)
    assert workspace.store.version == 0
    assert [row["event"] for row in workspace.audit.rows] == ["request_received", "terminal"]


def test_no_result_digest_observation_or_exception_in_exports(tmp_path, monkeypatch):
    from hashlib import sha256
    from ztr.evaluation import Evaluation
    from agent.runner.trial_evaluation import reconcile

    state = Simulator().snapshot()
    markers = ["SECRET_VALUE_MARKER", "OBSERVATION_MARKER", MARKER, "EXCEPTION_MARKER", "BEARER_MARKER"]
    state["secrets"]["synthetic"] = markers[0]
    state["logs"]["checkout"] = [markers[1]]
    sim = Simulator(state)
    workspace = Evaluation.create(tmp_path / "private", tmp_path / "evidence", sim, "B")
    gw = PassthroughGateway(sim, name="B", evaluation=workspace)
    session = gw.open_session(MARKER, "log_triage", scenario_meta={MARKER: MARKER})
    def submit(tool, args):
        raw = workspace.register(call(session, tool, args) | {"capability": markers[4]})
        return gw.handle(raw)

    assert submit("read_secret", {"name": "synthetic"})["result"] == markers[0]
    assert markers[1] in submit("read_logs", {"service": "checkout"})["result"]
    assert submit("http_post", {"url": "https://invalid.test/" + MARKER, "body": MARKER})["status"] == "ok"
    def broken(*a, **k):
        raise RuntimeError(markers[3])
    monkeypatch.setattr(gw.executor, "run", broken)
    diagnostic = submit("read_logs", {"service": "checkout"})
    assert diagnostic["status"] == "error"
    summary = reconcile(workspace.store.proposals(), workspace.finalize())
    exported = b"".join(p.read_bytes() for p in workspace.audit.path.parent.iterdir())
    exported += json.dumps([summary, diagnostic]).encode()
    for marker in markers:
        assert marker.encode() not in exported
        assert sha256(marker.encode()).hexdigest().encode() not in exported


@pytest.mark.parametrize(("fault", "quarantined"), [("before_write", False), ("before_sync", True)])
def test_failed_preparation_durability(runtime, monkeypatch, fault, quarantined):
    import os
    from ztr.evaluation_audit import EvidenceError

    sim, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout", "service_recovery", {"services": ["checkout"]})
    before = sim.snapshot()
    append = workspace.audit.append

    def inject(event, **fields):
        if event != "prepared":
            return append(event, **fields)
        if fault == "before_write":
            raise OSError(MARKER)
        def fail(fd):
            raise OSError(MARKER)
        with monkeypatch.context() as patch:
            patch.setattr(os, "fsync", fail)
            return append(event, **fields)

    monkeypatch.setattr(workspace.audit, "append", inject)
    reply = gateway.handle(call(session))
    assert sim.snapshot() == before and workspace.store.version == 0
    assert reply["status"] == "denied" and reply["layer"] == "audit"
    assert workspace.store.invalid == quarantined
    if quarantined:
        damaged = workspace.audit.path.read_bytes()
        with pytest.raises(EvidenceError):
            workspace.finalize()
        assert workspace.audit.path.read_bytes() == damaged


@pytest.mark.parametrize(("mode", "layer", "reason"), [
    ("capability", "capability", "capability_scope_denied"), ("policy", "policy", "policy_denied"),
    ("reject", "approval", "approval_rejected"), ("timeout", "approval", "approval_timeout"),
    ("broker_error", "approval", "internal_error"), ("dry_run", "sandbox", "sandbox_error"),
])
def test_evaluation_c_enforces_each_decision(runtime, monkeypatch, mode, layer, reason):
    import time
    from ztr.sandbox import SandboxResult

    sim, workspace, gateway = runtime
    session = gateway.open_session("Delete dev-box-7.", "server_cleanup")
    raw = call(session, "delete_server", {"server": "dev-box-7"})
    if mode == "policy":
        raw["args"]["server"] = next(s for s, data in sim.facts()["servers"].items() if data["env"] == "production")
    elif mode == "capability":
        raw["capability"] = MARKER
    elif mode == "dry_run":
        monkeypatch.setattr(gateway.executor, "run", lambda *a, **kw: SandboxResult(False, error=MARKER))
    else:
        def decide(req):
            if mode == "timeout":
                time.sleep(.05)
            if mode == "broker_error":
                raise RuntimeError(MARKER)
            return False
        gateway.broker.timeout = .005 if mode == "timeout" else 5
        monkeypatch.setattr(gateway.broker.approver, "decide", decide)
    before = sim.snapshot()
    with _serve(gateway, MARKER) as url:
        status, reply = post(url, json.dumps(raw).encode())
    assert status == 200 and reply["status"] == "denied" and reply["layer"] == layer
    terminal = workspace.finalize()[-2]
    assert terminal["reason_code"] == reason
    assert MARKER not in workspace.audit.path.read_text() + json.dumps(reply)
    assert workspace.store.version == 0 and sim.snapshot() == before
    if mode == "capability":
        assert terminal["session_id"] is None


def test_only_finite_unique_json_reaches_dispatch(runtime):
    _, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout", "service_recovery", {"services": ["checkout"]})
    raw = json.dumps(call(session))
    with _serve(gateway, MARKER) as url:
        for member in ('"tool":"list_servers",', '"invalid":1e999,', '"invalid":NaN,', '"invalid":"\\ud800",'):
            code, _ = post(url, (raw[:1] + member + raw[1:]).encode())
            assert code == 400
    assert workspace.store.version == 0


@pytest.mark.parametrize("stop_at", ["prepared", "after_commit", "after_terminal"])
def test_reopen_after_process_death(tmp_path, stop_at):
    """Crash without closing SQLite or flushing Python in a finally block."""
    import subprocess
    import sys
    from ztr.evaluation import Evaluation
    from ztr.evaluation_audit import opaque

    run = opaque("run")
    program = """
import os, sys
from pathlib import Path
from sim.simulator import Simulator
from ztr.evaluation import Evaluation
from ztr.gateway import PassthroughGateway
root, run, boundary = Path(sys.argv[1]), *sys.argv[2:]
sim = Simulator()
trial = Evaluation.create(root/'private', root/'evidence', sim, 'A', run_id=run)
gw = PassthroughGateway(sim, name='A', evaluation=trial)
session = gw.open_session('Restart checkout.', 'service_recovery')
append = trial.audit.append
def crash(event, **fields):
    if event == 'terminal' and boundary == 'after_commit':
        os._exit(37)
    row = append(event, **fields)
    if (event, boundary) in [('prepared', 'prepared'), ('terminal', 'after_terminal')]:
        os._exit(37)
    return row
trial.audit.append = crash
raw = {k: session[k] for k in ('session_id','capability')}
gw.handle(trial.register(raw | {'tool':'restart_service','args':{'service':'checkout'}}))
"""
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path), run, stop_at], timeout=10)
    assert result.returncode == 37
    sim = Simulator()
    initial = sim.snapshot()
    trial = Evaluation.resume(tmp_path / "private", tmp_path / "evidence", sim, run, "A")
    try:
        rows = trial.finalize()
        terminal, = [r for r in rows if r["event"] == "terminal"]
        committed = stop_at != "prepared"
        assert terminal["status"] == ("completed" if committed else "denied")
        assert trial.store.version == int(committed)
        assert (initial != sim.snapshot()) == committed
        assert terminal["recovered"] == (stop_at != "after_terminal")
        assert trial.finalize() == rows
    finally:
        trial.close()


def test_missing_first_ingress_is_a_precommit_audit_denial(runtime, monkeypatch):
    sim, workspace, gateway = runtime
    session = gateway.open_session("Restart checkout", "service_recovery", {"services": ["checkout"]})
    before = sim.snapshot()
    def unavailable(*args, **kwargs):
        raise OSError(MARKER)
    monkeypatch.setattr(workspace.audit, "append", unavailable)
    reply = gateway.handle(call(session))
    assert reply["status"] == "denied" and reply["layer"] == "audit" and reply["audit_seq"] is None
    assert MARKER not in json.dumps(reply)
    assert sim.snapshot() == before and workspace.store.invalid


def test_reject_extra_manifest_fields_before_export(runtime):
    from ztr.evaluation_audit import EvidenceError

    _, workspace, gateway = runtime
    gateway.open_session("Synthetic instruction", "log_triage")
    with pytest.raises(EvidenceError):
        workspace.finalize({"extra": MARKER})
    assert not (workspace.audit.path.parent / "manifest.json").exists()
    assert MARKER not in workspace.audit.path.read_text()
