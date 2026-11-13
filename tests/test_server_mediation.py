"""Complete-mediation / bypass tests (guide Phase 6, step 4).

The gateway runs as a separate OS process. This test plays the agent: it only
has the gateway URL plus whatever session id and token the operator handed it.
Every bypass attempt must fail."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ztr.client import GatewayClient

ROOT = Path(__file__).resolve().parent.parent
OPERATOR_KEY = "test-operator-key-not-for-agents"
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    port = _free_port()
    audit_dir = tmp_path_factory.mktemp("srv")
    env = dict(os.environ, ZTR_OPERATOR_KEY=OPERATOR_KEY, PYTHONPATH=str(ROOT))
    proc = subprocess.Popen([sys.executable, "-m", "ztr.gateway_server", "--port", str(port),
                             "--audit-dir", str(audit_dir)], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            _OPENER.open(url + "/v1/health", timeout=0.5)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("gateway server did not start: " + proc.stderr.read())
    yield url, audit_dir
    proc.terminate()
    proc.wait(5)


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
    url, _ = server
    s = operator_session(url)
    agent = GatewayClient(url, s["session_id"], s["capability"])
    assert agent.call("read_logs", service="checkout")["status"] == "ok"
    assert agent.call("delete_server", server="prod-db-2")["layer"] == "capability"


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
    from ztr.audit import verify
    rep = verify(audit_dir / "audit.jsonl", audit_dir / "anchor.json")
    assert rep.ok and rep.entries > 0
