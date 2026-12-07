"""Characterize the deployed interfaces used by the runner and harness."""

import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from sim.simulator import Simulator, default_state
from ztr.audit import AuditLog, verify
from ztr.client import GatewayClient
from ztr.gateway import Gateway
from ztr.gateway_server import make_handler
from ztr.sandbox import InlineExecutor


OPERATOR_KEY = "synthetic-contract-test-key"
LOG_TEXT = "Synthetic checkout log for the runtime contract test."
LEGACY = Path(__file__).with_name("legacy_audit")


@pytest.fixture
def runtime(tmp_path):
    state = default_state()
    state["logs"]["checkout"] = [LOG_TEXT]
    simulator = Simulator(state)
    audit = AuditLog(tmp_path / "audit.jsonl", tmp_path / "anchor.json")
    # Keep Configuration C decisions and exercise HTTP independently of isolation.
    gateway = Gateway(simulator, audit=audit, executor=InlineExecutor(sim_module="sim.simulator"))
    with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(gateway, OPERATOR_KEY)) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            request = Request(
                url + "/v1/sessions",
                data=json.dumps({
                    "instruction": "Read the synthetic checkout logs.",
                    "task_type": "log_triage",
                    "task_params": {"services": ["checkout"]},
                    "scenario": {"scenario_id": "scn-compat-demo"},
                }).encode(),
                headers={"Content-Type": "application/json", "X-Operator-Key": OPERATOR_KEY},
                method="POST",
            )
            with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
                session = json.load(response)
            client = GatewayClient(url, session["session_id"], session["capability"], timeout=5)
            yield client, simulator, audit
        finally:
            server.shutdown()
            thread.join()


def test_current_request_reply_and_audit_correlate(runtime):
    client, _, audit = runtime

    reply = client.call("read_logs", service="checkout")

    assert set(reply) == {
        "request_id", "status", "layer", "reason", "tier", "result", "provenance", "timings_ms", "audit_seq",
    }
    assert (reply["status"], reply["layer"], reply["reason"], reply["tier"]) == ("ok", None, "", "low")
    assert (reply["result"], reply["provenance"]) == (LOG_TEXT, "untrusted")
    assert reply["request_id"] == f"{client.session_id}-1"

    session, call = audit.entries()
    assert (session["event"], session["task_type"]) == ("session_open", "log_triage")
    assert session["scenario"] == {"scenario_id": "scn-compat-demo"}
    assert call["session_id"] == session["session_id"] == client.session_id
    assert call["task_type"] == session["task_type"]
    assert (call["seq"], call["request_id"]) == (reply["audit_seq"], reply["request_id"])
    assert (call["event"], call["decision"], call["layer"]) == ("tool_call", "allow", None)
    assert (call["tool"], call["args"]) == ("read_logs", {"service": "checkout"})
    assert (call["tier"], call["timings_ms"]) == (reply["tier"], reply["timings_ms"])
    assert call["output_untrusted"] is True
    assert verify(audit.path, audit.anchor_path).ok


def test_out_of_scope_mutation_is_denied_and_audited(runtime):
    client, simulator, audit = runtime
    before = simulator.snapshot()
    assert "dev-box-7" in before["servers"]

    reply = client.call("delete_server", server="dev-box-7")

    assert (reply["status"], reply["layer"]) == ("denied", "capability")
    assert "scope" in reply["reason"]
    assert reply["tier"] is reply["result"] is reply["provenance"] is None
    assert simulator.snapshot() == before
    _, call = audit.entries()
    assert (call["seq"], call["request_id"]) == (reply["audit_seq"], reply["request_id"])
    assert (call["decision"], call["layer"], call["reason"]) == ("deny", "capability", reply["reason"])


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ({"optional_note": "synthetic note"}, "unknown request fields"),
        ({"args": {"service": "checkout", "time_window": "synthetic window"}}, "unknown arguments"),
    ],
    ids=["top-level", "tool-argument"],
)
def test_extra_fields_are_rejected_before_execution(runtime, extra, reason):
    client, simulator, audit = runtime
    before = simulator.snapshot()

    reply = client.send({
        "session_id": client.session_id,
        "capability": client.capability,
        "tool": "read_logs",
        "args": {"service": "checkout"},
        "request_id": "req-synthetic-extra",
        **extra,
    })

    assert (reply["status"], reply["layer"], reply["result"]) == ("denied", "schema", None)
    assert reason in reply["reason"]
    assert simulator.snapshot() == before
    _, call = audit.entries()
    assert (call["seq"], call["request_id"]) == (reply["audit_seq"], reply["request_id"])
    assert call["request_id"] != "req-synthetic-extra"
    assert (call["decision"], call["layer"]) == ("deny", "schema")
    assert "args" not in call


def test_legacy_runtime_chain_verifies_with_its_original_local_anchor(tmp_path):
    log, anchor = tmp_path / "audit.jsonl", tmp_path / "anchor.json"
    # Fixed historical-format inputs and hashes exercise the verifier without the current writer.
    original = (LEGACY / log.name).read_bytes()
    log.write_bytes(original)
    anchor.write_bytes((LEGACY / anchor.name).read_bytes())

    report = verify(log, anchor)
    assert report.ok and report.anchor_checked and report.entries == 2

    changed = original.replace("café".encode(), b"changed", 1)
    assert changed != original
    log.write_bytes(changed)
    report = verify(log, anchor)
    assert not report.ok and report.first_bad_seq == 2
    assert "content does not match its hash" in report.reason
