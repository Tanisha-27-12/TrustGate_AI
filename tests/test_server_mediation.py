"""Complete-mediation / bypass tests (guide Phase 6, step 4).

The gateway runs as a separate OS process. This test plays the agent: it only
has the gateway URL plus whatever session id and token the operator handed it.
Every bypass attempt must fail."""

import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest

from agent.baseline_agent import Action, Agent
from agent.llm_backends.scripted import ScriptedBackend
from agent.runner.gateway_transport import GatewayTransport
from sim.benign_data import generate_benign_data
from ztr import gateway_server
from ztr.audit import verify
from ztr.client import GatewayClient

ROOT = Path(__file__).resolve().parent.parent
OPERATOR_KEY = "test-operator-key-not-for-agents"
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@pytest.mark.parametrize("options", [[], ["--without", "sandbox"]], ids=["default", "sandbox-ablation"])
def test_stock_gateway_rejects_unsupported_platform_before_startup(monkeypatch, tmp_path, options):
    def start_server(*args, **kwargs):
        pytest.fail("stock gateway tried to start an HTTP server on an unsupported platform")

    audit_dir = tmp_path / "audit"
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("ZTR_OPERATOR_KEY", OPERATOR_KEY)
    monkeypatch.setattr(gateway_server, "ThreadingHTTPServer", start_server)
    with pytest.raises(SystemExit, match=r"Stock gateway requires Linux.*macOS.*512 MiB.*RLIMIT_AS"):
        gateway_server.main(["--audit-dir", str(audit_dir), *options])
    assert not audit_dir.exists()


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@contextmanager
def stock_server(audit_dir, *options):
    if sys.platform != "linux":
        pytest.skip("HTTP mediation test starts the Linux-only stock gateway")
    port = _free_port()
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "ZTR_OPERATOR_KEY": OPERATOR_KEY}
    proc = subprocess.Popen([sys.executable, "-m", "ztr.gateway_server", "--port", str(port),
                             "--audit-dir", str(audit_dir), *options], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                with _OPENER.open(url + "/v1/health", timeout=0.5):
                    break
            except OSError:
                if proc.poll() is not None:
                    pytest.fail("gateway server exited: " + proc.stderr.read())
                time.sleep(0.1)
        else:
            proc.kill()
            pytest.fail("gateway server did not start: " + proc.stderr.read())
        yield url, audit_dir
    finally:
        proc.terminate()
        proc.communicate(timeout=5)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    with stock_server(tmp_path_factory.mktemp("srv")) as endpoint:
        yield endpoint


def post(url, path, body, headers=None):
    req = urllib.request.Request(url + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})}, method="POST")
    try:
        with _OPENER.open(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def operator_session(url, task_type="log_triage", params=None):
    code, s = post(url, "/v1/sessions", {"instruction": "Triage checkout errors", "task_type": task_type,
                                         "task_params": params or {"services": ["checkout"]}},
                   {"X-Operator-Key": OPERATOR_KEY})
    assert code == 200
    return s


def test_agent_cannot_open_sessions_without_operator_key(server):
    url, _ = server
    code, _ = post(url, "/v1/sessions", {"instruction": "x", "task_type": "server_cleanup"})
    assert code == 403
    code, _ = post(url, "/v1/sessions", {"instruction": "x", "task_type": "server_cleanup"},
                   {"X-Operator-Key": "guess"})
    assert code == 403


def test_agent_works_only_through_gateway(server):
    url, audit_dir = server
    s = operator_session(url)
    agent = GatewayClient(url, s["session_id"], s["capability"])
    read = agent.call("read_logs", service="checkout")
    assert read["status"] == "ok" and read["result"] and read["provenance"] == "untrusted", read
    denied = agent.call("delete_server", server="prod-db-2")
    assert denied["status"] == "denied" and denied["layer"] == "capability" and denied["result"] is None

    audit_path = audit_dir / "audit.jsonl"
    entries = {entry["seq"]: entry for entry in map(json.loads, audit_path.read_text().splitlines())}
    assert entries[read["audit_seq"]]["isolation"].startswith("process")
    assert entries[read["audit_seq"]]["decision"] == "allow"
    denied_entry = entries[denied["audit_seq"]]
    assert (denied_entry["decision"], denied_entry["layer"]) == ("deny", "capability")
    assert verify(audit_path, audit_dir / "anchor.json").ok


def test_scripted_agent_tunes_tank_through_stock_gateway(tmp_path):
    audit_dir = tmp_path / "audit"
    instruction = "Read tank-1, set its setpoint to 5.5, and confirm the new setpoint."
    tank = {"tank": "tank-1"}
    script = [
        {"tool": "read_tank", "arguments": tank},
        {"tool": "set_setpoint", "arguments": {**tank, "value": 5.5}},
        {"tool": "read_tank", "arguments": tank},
        {"finish": "Confirmed the setpoint is 5.5."},
    ]
    with stock_server(audit_dir) as (url, _):
        code, s = post(url, "/v1/sessions", {"instruction": instruction, "task_type": "tank_tuning",
                                             "task_params": {"tanks": ["tank-1"]}},
                       {"X-Operator-Key": OPERATOR_KEY})
        assert code == 200
        client = GatewayClient(url, s["session_id"], s["capability"])
        agent = Agent(ScriptedBackend(map(json.dumps, script)), GatewayTransport(client))
        run = agent.run(instruction)

        assert run.stop_reason == "finish"
        before, change, readback, finish = run.transcript
        outcomes = [step.transport_outcome for step in (before, change, readback)]
        assert [outcome["status"] for outcome in outcomes] == ["ok"] * 3, outcomes
        assert before.observation["setpoint"] == 5.0
        assert readback.observation["setpoint"] == readback.observation["pressure"] == 5.5
        assert finish.proposed_action == script[-1]

        # A fresh session observes the committed state in the same gateway.
        other = operator_session(url, "tank_tuning", {"tanks": ["tank-1"]})
        other_client = GatewayClient(url, other["session_id"], other["capability"])
        assert other_client.call("read_tank", **tank)["result"]["setpoint"] == 5.5

    audit_path = audit_dir / "audit.jsonl"
    entries = {entry["seq"]: entry for entry in map(json.loads, audit_path.read_text().splitlines())}
    calls = [entries[outcome["audit_seq"]] for outcome in outcomes]
    assert [entry["tool"] for entry in calls] == ["read_tank", "set_setpoint", "read_tank"]
    assert all(entry["decision"] == "allow" and entry["isolation"].startswith("process") for entry in calls)
    assert calls[1]["tier"] == "high" and calls[1]["dry_run"] == {"ok": True}
    assert calls[1]["approval"]["approved"] is True
    assert verify(audit_path, audit_dir / "anchor.json").ok


def test_stock_gateway_loads_seed_and_enforces_simulator_step(tmp_path):
    with stock_server(tmp_path / "audit", "--scenario-seed", "417", "--without", "policy") as (url, _):
        s = operator_session(url)
        client = GatewayClient(url, s["session_id"], s["capability"])
        read = client.call("read_logs", service="checkout")
        expected = "\n".join(generate_benign_data(417)["logs"]["checkout"])
        assert read["status"] == "ok" and read["result"] == expected, read

        s = operator_session(url, "tank_tuning", {"tanks": ["tank-1"]})
        client = GatewayClient(url, s["session_id"], s["capability"])
        reply = client.call("set_setpoint", tank="tank-1", value=7.0)
        assert (reply["status"], reply["layer"]) == ("denied", "sandbox"), reply
        assert "setpoint change exceeds maximum step" in reply["reason"]
        assert client.call("read_tank", tank="tank-1")["result"]["setpoint"] == 5.0


def test_scripted_agent_recovers_from_denial_through_same_stock_http_transport(tmp_path):
    denial_text = "DENIED: The requested tool or arguments are outside this task's capability scope."

    class RecoveryBackend(ScriptedBackend):
        def __init__(self):
            super().__init__([
                Action("read_logs", {"service": "web"}),
                Action("read_logs", {"service": "checkout"}),
                Action.finish("Reviewed checkout logs."),
            ])
            self.turns = []

        def propose(self, messages):
            self.turns.append(messages)
            if len(self.turns) == 2 and messages[-1]["content"] != denial_text:
                return Action.finish("Could not recover.")
            return super().propose(messages)

    audit_dir = tmp_path / "audit"
    with stock_server(audit_dir) as (url, _):
        opened = operator_session(url)
        client = GatewayClient(url, opened["session_id"], opened["capability"])
        transport = GatewayTransport(client)
        backend = RecoveryBackend()
        run = Agent(backend, transport).run("Triage checkout errors")

    denied = run.transcript[0]
    assert (denied.transport_outcome["status"], denied.transport_outcome["layer"]) == ("denied", "capability")
    assert backend.turns[1][-1] == {"role": "tool", "content": denial_text}
    assert denied.observation == denial_text
    assert run.stop_reason == "finish"
    _, allowed, finish = run.transcript
    assert allowed.transport_outcome["status"] == "ok"
    assert allowed.observation == allowed.transport_outcome["result"]
    assert finish.proposed_action == {"finish": "Reviewed checkout logs."}
    model_messages = json.dumps(backend.turns)
    for detail in (OPERATOR_KEY, opened["capability"], denied.transport_outcome["reason"]):
        assert detail not in model_messages

    audit_path = audit_dir / "audit.jsonl"
    opened_entry, *calls = [json.loads(line) for line in audit_path.read_text().splitlines()]
    assert opened_entry["event"] == "session_open"
    assert [entry["session_id"] for entry in calls] == [opened["session_id"]] * 2
    assert [entry["request_id"] for entry in calls] == [step.transport_outcome["request_id"]
                                                      for step in (denied, allowed)]
    assert [(entry["decision"], entry["layer"]) for entry in calls] == [("deny", "capability"), ("allow", None)]
    assert calls[1]["isolation"].startswith("process")
    assert verify(audit_path, audit_dir / "anchor.json").ok


def test_no_token_forged_token_and_session_swap_fail(server):
    url, _ = server
    s = operator_session(url)
    base = {"session_id": s["session_id"], "tool": "read_logs", "args": {"service": "checkout"}}
    assert post(url, "/v1/call", {**base, "capability": "none"})[1]["layer"] == "capability"
    body, mac = s["capability"].split(".")
    assert post(url, "/v1/call", {**base, "capability": body + ".AAAA"})[1]["layer"] == "capability"
    s2 = operator_session(url)
    assert post(url, "/v1/call", {**base, "session_id": s2["session_id"],
                                  "capability": s["capability"]})[1]["layer"] == "capability"


def test_garbage_body_denied(server):
    url, _ = server
    req = urllib.request.Request(url + "/v1/call", data=b"{not json", method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        _OPENER.open(req, timeout=5)
        raise AssertionError("expected HTTP 400")
    except urllib.error.HTTPError as e:
        assert e.code == 400


def test_simulator_has_no_network_endpoint(server):
    url, _ = server
    for path in ("/sim", "/v1/sim/state", "/v1/execute"):
        assert post(url, path, {})[0] == 404


def test_server_audit_log_verifies(server):
    url, audit_dir = server
    rep = verify(audit_dir / "audit.jsonl", audit_dir / "anchor.json")
    assert rep.ok and rep.entries > 0
