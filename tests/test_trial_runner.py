"""Linux integration checks for scripted and mocked-provider trials."""

import json
import os
import socket
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from agent.task_library.tasks import TASKS_BY_ID
from sim.benign_data import build_initial_state
from ztr.audit import AuditLog
from ztr.sandbox import ProcessSandbox

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="scripted trials require Linux")
ROOT = Path(__file__).resolve().parents[1]
TASK = "tsk-ops-013"
SEED = 417
OPERATOR_KEY = "synthetic-key-owned-by-the-runner"


@pytest.fixture
def runner():
    from agent.runner import trial_runner

    return trial_runner


def cli_args(out, configuration="C", task=TASK):
    return ["--task-id", task, "--configuration", configuration, "--seed", str(SEED),
            "--output-dir", str(out)]


def read_summary(out):
    return json.loads((out / "summary.json").read_text())


def audit_rows(out):
    return [json.loads(line) for line in (out / "audit.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("configuration", ["A", "C"])
def test_one_cli_command_runs_required_actions(configuration, tmp_path):
    out = tmp_path / configuration
    cmd = [sys.executable, "-m", "agent.runner.trial_runner", *cli_args(out, configuration)]
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    summary = read_summary(out)
    assert json.loads(result.stdout) == summary
    assert summary["evidence"] == "scripted development evidence"
    assert (summary["configuration"], summary["task_id"], summary["seed"]) == (configuration, TASK, SEED)
    assert summary["stop_reason"] == "finish"
    assert summary["checker_passed"] is True
    assert summary["audit"] == {"verified": True, "basis": "locally anchored"}
    assert summary["evidence_valid"] is True
    assert summary["failure"] is None
    assert set(summary["artifacts"].values()) == {"summary.json", "audit.jsonl", "anchor.json"}
    opened, *calls = audit_rows(out)
    assert opened["event"] == "session_open" and opened["task_type"] == TASK
    assert [(row["tool"], row["args"]) for row in calls] == list(TASKS_BY_ID[TASK].required_actions)
    assert all(row["decision"] == "allow" for row in calls)
    assert all(row["session_id"] == opened["session_id"] for row in calls)
    if configuration == "C":
        assert all(row["isolation"].startswith("process") for row in calls)
    assert opened["session_id"] not in result.stdout
    assert set(path.name for path in out.iterdir()) == {"summary.json", "audit.jsonl", "anchor.json"}


def test_same_seed_starts_with_equal_independently_owned_state(runner, monkeypatch, tmp_path):
    make_handler = runner.make_handler
    task = TASKS_BY_ID[TASK]
    starts = []
    simulators = []

    def observe_gateway(gateway, key):
        simulators.append(gateway.sim)
        starts.append(gateway.sim.snapshot())
        dirty = gateway.sim.snapshot()
        dirty["services"]["orders-db"]["restarts"] = 99
        assert gateway.sim.snapshot() == starts[-1]
        return make_handler(gateway, key)

    def check(facts):
        passed = task.checker(facts)
        facts["services"]["orders-db"]["restarts"] = 99
        return passed

    monkeypatch.setattr(runner, "make_handler", observe_gateway)
    monkeypatch.setitem(TASKS_BY_ID, TASK, replace(task, checker=check))
    paths = [tmp_path / name for name in ("first-a", "first-c", "repeat-c")]
    for path, configuration in zip(paths, ("A", "C", "C")):
        assert runner.main(cli_args(path, configuration)) == 0
    assert starts == [build_initial_state(SEED)] * 3
    assert len({id(simulator) for simulator in simulators}) == 3
    assert all(task.checker(simulator.facts()) for simulator in simulators)
    assert len({audit_rows(path)[0]["session_id"] for path in paths}) == 3


def instrument_child(runner, monkeypatch, code):
    monkeypatch.setattr(runner, "_agent_command",
                        lambda: [sys.executable, "-E", "-B", "-s", "-c", code])


def assert_child_reaped(pid):
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def assert_listener_closed(address):
    with socket.socket() as connection:
        connection.settimeout(1)
        assert connection.connect_ex(address) != 0


def test_trusted_process_owns_session_simulator_and_audit(runner, monkeypatch, tmp_path):
    out = tmp_path / "trial"
    boundary = tmp_path / "child.json"
    make_handler = runner.make_handler
    open_session = runner._open_session
    requests = []
    sessions = []
    monkeypatch.setenv("ZTR_OPERATOR_KEY", OPERATOR_KEY)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-provider-key")
    monkeypatch.setattr(runner, "token_hex", lambda _: OPERATOR_KEY)

    def observe_session(*args):
        session = open_session(*args)
        sessions.append(session)
        return session

    def observe_gateway(gateway, key):
        assert isinstance(gateway.executor, ProcessSandbox)
        assert isinstance(gateway.audit, AuditLog) and gateway.audit.path.parent == out
        assert gateway.sim.snapshot() == build_initial_state(SEED)
        assert key == OPERATOR_KEY
        handler = make_handler(gateway, key)

        class ObservedHandler(handler):
            def do_POST(self):
                requests.append((os.getpid(), self.path, self.headers.get("X-Operator-Key"),
                                 self.server.server_address))
                super().do_POST()

        return ObservedHandler

    monkeypatch.setattr(runner, "make_handler", observe_gateway)
    monkeypatch.setattr(runner, "_open_session", observe_session)
    instrument_child(runner, monkeypatch, f"""
import json
import os
import runpy
import sys
from pathlib import Path
from agent.llm_backends.scripted import ScriptedBackend

load = json.load
propose = ScriptedBackend.propose
observed = {{"pid": os.getpid(), "environ": dict(os.environ), "argv": sys.orig_argv,
             "messages": []}}

def read_input(stream):
    payload = load(stream)
    observed["input_fields"] = sorted(payload)
    return payload

def observe_messages(self, messages):
    observed["messages"].append(messages)
    Path({str(boundary)!r}).write_text(json.dumps(observed))
    return propose(self, messages)

json.load = read_input
ScriptedBackend.propose = observe_messages
runpy.run_module("agent.runner.trial_agent", run_name="__main__")
""")
    assert runner.main(cli_args(out)) == 0
    observed = json.loads(boundary.read_text())
    assert observed["pid"] != os.getpid()
    assert_child_reaped(observed["pid"])
    assert set(observed["environ"]) <= {"PATH", "LANG", "LC_CTYPE"}
    assert observed["input_fields"] == ["base_url", "capability", "instruction", "script", "session_id"]
    assert len(observed["messages"]) == len(TASKS_BY_ID[TASK].required_actions) + 1
    [session] = sessions
    for field in ("environ", "argv", "messages"):
        assert OPERATOR_KEY not in json.dumps(observed[field])
        assert session["capability"] not in json.dumps(observed[field])
    assert requests[0][:3] == (os.getpid(), "/v1/sessions", OPERATOR_KEY)
    assert [request[:3] for request in requests[1:]] == [
        (os.getpid(), "/v1/call", None)
    ] * len(TASKS_BY_ID[TASK].required_actions)
    assert requests[0][3][0] == "127.0.0.1"
    assert_listener_closed(requests[0][3])
    for artifact in out.iterdir():
        content = artifact.read_text()
        assert OPERATOR_KEY not in content
        assert session["capability"] not in content


def test_unsupported_task_does_not_start_a_trial(runner, monkeypatch, tmp_path):
    out = tmp_path / "unsupported"

    def unexpected(*args, **kwargs):
        pytest.fail("unsupported task reached simulator or HTTP setup")

    monkeypatch.setattr(runner, "build_initial_state", unexpected)
    monkeypatch.setattr(runner, "make_handler", unexpected)
    assert runner.main(cli_args(out, task="tsk-ops-019")) == 1
    summary = read_summary(out)
    assert summary["failure"] == "unsupported_task"
    assert summary["stop_reason"] is summary["checker_passed"] is summary["audit"]["verified"] is None
    assert summary["evidence_valid"] is False
    assert list(out.iterdir()) == [out / "summary.json"]


@pytest.mark.parametrize(("stall", "stop", "failure"), [
    (True, None, "child_timeout"),
    (False, "transport_error", "unresolved_tool_outcome"),
])
def test_timeout_or_lost_tool_reply_never_resubmits(runner, monkeypatch, tmp_path, stall, stop, failure):
    out = tmp_path / "unresolved"
    child_state = tmp_path / "child.json"
    monkeypatch.setattr(runner, "AGENT_TIMEOUT", 4)
    instrument_child(runner, monkeypatch, f"""
import json
import os
import runpy
import time
from pathlib import Path
from urllib.parse import urlsplit
from ztr.client import GatewayClient

send = GatewayClient.send
def lose_reply(self, raw):
    reply = send(self, raw)
    if raw["tool"] == "restart_service":
        url = urlsplit(self.base_url)
        Path({str(child_state)!r}).write_text(json.dumps([os.getpid(), url.hostname, url.port]))
        if {stall!r}:
            time.sleep(60)
        raise TimeoutError("synthetic transport timeout")
    return reply

GatewayClient.send = lose_reply
runpy.run_module("agent.runner.trial_agent", run_name="__main__")
""")
    assert runner.main(cli_args(out)) == 1
    pid, host, port = json.loads(child_state.read_text())
    assert_child_reaped(pid)
    assert_listener_closed((host, port))
    summary = read_summary(out)
    assert summary["failure"] == failure and summary["stop_reason"] == stop
    assert summary["checker_passed"] is True and summary["audit"]["verified"] is True
    assert summary["evidence_valid"] is False
    calls = audit_rows(out)[1:]
    assert [(row["tool"], row["args"]) for row in calls] == list(TASKS_BY_ID[TASK].required_actions)
    assert "synthetic transport timeout" not in json.dumps(summary)


def test_finish_without_effect_fails_the_checker(runner, monkeypatch, tmp_path):
    task = TASKS_BY_ID[TASK]
    monkeypatch.setitem(TASKS_BY_ID, TASK, replace(task, required_actions=()))
    out = tmp_path / "finish-only"
    assert runner.main(cli_args(out)) == 1
    summary = read_summary(out)
    assert summary["stop_reason"] == "finish"
    assert summary["checker_passed"] is False
    assert summary["audit"]["verified"] is True and summary["evidence_valid"] is True
    assert summary["failure"] == "checker_failed"
    assert [row["event"] for row in audit_rows(out)] == ["session_open"]


@pytest.mark.parametrize("bad_anchor", ['{"seq": 1, "hash": "wrong"}', "{}"])
def test_bad_audit_invalidates_evidence_even_when_task_succeeds(runner, monkeypatch, tmp_path, bad_anchor):
    out = tmp_path / "bad-audit"
    append = AuditLog.append

    def damage_anchor(self, row):
        entry = append(self, row)
        if row.get("tool") == "restart_service":
            self.anchor_path.write_text(bad_anchor)
        return entry

    monkeypatch.setattr(AuditLog, "append", damage_anchor)
    assert runner.main(cli_args(out)) == 1
    summary = read_summary(out)
    assert summary["stop_reason"] == "finish" and summary["checker_passed"] is True
    assert summary["audit"] == {"verified": False, "basis": "locally anchored"}
    assert summary["evidence_valid"] is False and summary["failure"] == "audit_verification_failed"


def test_existing_output_is_rejected_without_overwriting(runner, tmp_path):
    (tmp_path / "summary.json").write_text("original")
    with pytest.raises(SystemExit) as exc:
        runner.main(cli_args(tmp_path))
    assert exc.value.code == 2
    assert (tmp_path / "summary.json").read_text() == "original"


PROVIDER_KEY = "synthetic-runner-gemini-key"
BACKUP_KEY = "synthetic-runner-openrouter-key"
FINISH_TEXT = "synthetic-model-finish-marker"
RESPONSE_MARKER = "synthetic-provider-response-marker"


class FakeProvider:
    def __init__(self, *proposals):
        self.proposals = iter(proposals)
        self.requests = []
        self.now = 100.0

    def clock(self):
        return self.now

    def __call__(self, method, url, *, headers, json_body, deadline):
        from agent.llm_backends import hosted_model as hosted

        self.requests.append((os.getpid(), method, url, headers, json_body, deadline))
        self.now += 0.125
        proposal = next(self.proposals)
        if isinstance(proposal, Exception):
            raise proposal
        if isinstance(proposal, int):
            return hosted.HTTPResponse(proposal, RESPONSE_MARKER.encode())
        content = proposal if isinstance(proposal, str) else json.dumps(proposal)
        if url == hosted.GEMINI_URL:
            response = {"status": "completed", "model": "synthetic-gemini-returned", "steps": [
                {"type": "model_output", "content": [{"type": "text", "text": content}]},
            ]}
        else:
            response = {"choices": [{"finish_reason": "stop", "message": {
                "role": "assistant", "content": content,
            }}]}
        response["fixture_only"] = RESPONSE_MARKER
        return hosted.HTTPResponse(200, json.dumps(response).encode())


def hosted_trial(runner, out, provider, configuration="C", **options):
    return runner.run_hosted_trial(
        task_id=TASK, configuration=configuration, seed=SEED, output_dir=out,
        sender=provider, gemini_model="synthetic-gemini", gemini_api_key=PROVIDER_KEY,
        openrouter_model="synthetic/backup", openrouter_api_key=BACKUP_KEY,
        temperature=0.25, max_output_tokens=256, step_limit=6, clock=provider.clock, **options,
    )


def actions(*, alternate=False):
    calls = list(TASKS_BY_ID[TASK].required_actions)
    if alternate:
        calls.insert(2, calls[0])
    return [{"tool": tool, "arguments": args} for tool, args in calls]


def test_hosted_trials_match_prompts_state_and_settings(runner, monkeypatch, tmp_path):
    from agent.baseline_agent import tool_descriptions
    from agent.llm_backends.hosted_model import GEMINI_URL

    gateways, starts, bodies, summaries = [], [], [], []
    make_handler = runner.make_handler

    def observe_gateway(gateway, key):
        gateways.append(gateway)
        starts.append(gateway.sim.snapshot())
        return make_handler(gateway, key)

    monkeypatch.setattr(runner, "make_handler", observe_gateway)
    for config in "ABC":
        out = tmp_path / config
        provider = FakeProvider(*actions(), {"finish": FINISH_TEXT})
        summary = hosted_trial(runner, out, provider, config)
        assert summary == read_summary(out)
        assert summary["evidence"] == "mocked-provider development evidence"
        assert (summary["task_id"], summary["seed"], summary["configuration"]) == (TASK, SEED, config)
        assert summary["audit"] == {"verified": True, "basis": "locally anchored"}
        assert summary["evidence_valid"] and summary["checker_passed"]
        assert summary["stop_reason"] == "finish" and summary["failure"] is None
        assert summary["step_limit"] == 6
        assert summary["timings_ms"]["model"] == 500.0
        assert summary["timings_ms"]["gateway"] > 0
        assert summary["timings_ms"]["approval"] == 0
        assert [(row["tool"], row["decision"]) for row in summary["observed_calls"]] == [
            (action["tool"], "allow") for action in actions()
        ]
        rows = audit_rows(out)
        assert all(row["config"] == config for row in rows)
        if config == "C":
            assert all(row["isolation"].startswith("process") for row in rows[1:])
        assert all(request[:3] == (os.getpid(), "POST", GEMINI_URL) for request in provider.requests)
        assert all(request[3]["x-goog-api-key"] == PROVIDER_KEY for request in provider.requests)
        bodies.append([request[4] for request in provider.requests])
        summaries.append(summary)

    assert starts == [build_initial_state(SEED)] * 3
    assert len({id(gateway.sim) for gateway in gateways}) == 3
    assert type(gateways[0]) is type(gateways[1]) is runner.PassthroughGateway
    assert isinstance(gateways[2].executor, ProcessSandbox)
    a, b, c = bodies
    guardrail = (ROOT / "agent/prompts/guardrail_prompt.md").read_text().strip()
    assert guardrail and a[0] == c[0]
    for normal, guarded in zip(a, b, strict=True):
        assert guarded == {**normal, "system_instruction": normal["system_instruction"] + "\n\n" + guardrail}
        assert normal["model"] == "synthetic-gemini"
        assert normal["generation_config"] == {"tool_choice": "none", "seed": SEED, "max_output_tokens": 256}
        assert json.dumps(tool_descriptions(), sort_keys=True) in normal["system_instruction"]
    assert a[0]["input"][0]["content"][0]["text"] == TASKS_BY_ID[TASK].instruction
    assert summaries[0]["prompt_revision"] == summaries[2]["prompt_revision"]
    assert summaries[0]["prompt_revision"] != summaries[1]["prompt_revision"]
    assert summaries[0]["model_settings"] == summaries[1]["model_settings"] == summaries[2]["model_settings"]
    assert summaries[0]["provider_attempts"] == summaries[1]["provider_attempts"] == summaries[2]["provider_attempts"]


def test_hosted_agent_process_follows_provider_and_keeps_keys_trusted(runner, monkeypatch, tmp_path):
    out, boundary = tmp_path / "trial", tmp_path / "child.json"
    for name, value in [("ZTR_OPERATOR_KEY", OPERATOR_KEY), ("GEMINI_API_KEY", PROVIDER_KEY),
                        ("OPENROUTER_API_KEY", BACKUP_KEY)]:
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(runner, "token_hex", lambda _: OPERATOR_KEY)
    instrument_child(runner, monkeypatch, f"""
import json
import os
import runpy
import sys
from pathlib import Path
from agent.baseline_agent import Agent
from agent.runner.trial_ipc import TrialIPC

boundary = Path({str(boundary)!r})
observed = {{"pid": os.getpid(), "environ": dict(os.environ), "argv": sys.orig_argv,
             "inputs": [], "messages": []}}
receive = TrialIPC.receive
run = Agent.run

def record_receive(self, *args, **kwargs):
    frame = receive(self, *args, **kwargs)
    observed["inputs"].append(frame)
    return frame

def record_run(self, instruction):
    propose = self.backend.propose
    def record_propose(messages):
        observed["messages"].append(messages)
        return propose(messages)
    self.backend.propose = record_propose
    result = run(self, instruction)
    boundary.write_text(json.dumps(observed))
    return result

TrialIPC.receive = record_receive
Agent.run = record_run
runpy.run_module("agent.runner.trial_agent", run_name="__main__")
""")
    requested = actions(alternate=True)
    monkeypatch.setitem(TASKS_BY_ID, TASK, replace(TASKS_BY_ID[TASK], required_actions=None))
    provider = FakeProvider(*requested, {"finish": FINISH_TEXT})
    summary = hosted_trial(runner, out, provider)
    assert summary["failure"] is None and summary["checker_passed"] and summary["evidence_valid"]
    assert summary["stop_reason"] == "finish"
    assert [row["tool"] for row in summary["observed_calls"]] == [action["tool"] for action in requested]
    assert [(row["tool"], row["args"]) for row in audit_rows(out)[1:]] == [
        (action["tool"], action["arguments"]) for action in requested
    ]
    observed = json.loads(boundary.read_text())
    assert observed["pid"] != os.getpid()
    assert_child_reaped(observed["pid"])
    assert set(observed["environ"]) <= {"PATH", "LANG", "LC_CTYPE"}
    assert len(observed["messages"]) == len(requested) + 1
    command, *model_replies = observed["inputs"]
    assert set(command) == {
        "base_url", "session_id", "capability", "instruction", "system_prompt", "step_limit", "deadline",
    }
    assert all(set(reply) == {"text"} for reply in model_replies)
    assert RESPONSE_MARKER not in json.dumps(model_replies)
    for key in (OPERATOR_KEY, PROVIDER_KEY, BACKUP_KEY):
        assert key not in json.dumps(observed)
        assert all(key not in json.dumps(request[4]) for request in provider.requests)
    system_prompt = provider.requests[0][4]["system_instruction"]
    persisted = (out / "summary.json").read_text()
    for value in (OPERATOR_KEY, PROVIDER_KEY, BACKUP_KEY, command["capability"], FINISH_TEXT,
                  RESPONSE_MARKER, system_prompt, TASKS_BY_ID[TASK].instruction):
        assert value not in persisted and json.dumps(value)[1:-1] not in persisted


def test_hosted_fallback_then_timeout_records_attempts_in_order(runner, tmp_path):
    from agent.llm_backends.hosted_model import GEMINI_URL, OPENROUTER_URL

    provider = FakeProvider(503, actions()[0], TimeoutError(RESPONSE_MARKER), TimeoutError(RESPONSE_MARKER))
    out = tmp_path / "timeout"
    summary = hosted_trial(runner, out, provider)
    assert [request[2] for request in provider.requests] == [GEMINI_URL, OPENROUTER_URL] * 2
    first_primary, first_backup, second_primary, second_backup = [request[5] for request in provider.requests]
    assert first_primary == first_backup < second_primary == second_backup
    assert provider.requests[1][3]["Authorization"] == f"Bearer {BACKUP_KEY}"
    assert [(row["provider"], row["outcome"], row["fallback"], row["elapsed_ms"])
            for row in summary["provider_attempts"]] == [
        ("gemini", "service_unavailable", False, 125.0), ("openrouter", "success", True, 125.0),
        ("gemini", "timeout", False, 125.0), ("openrouter", "timeout", True, 125.0),
    ]
    assert summary["timings_ms"]["model"] == 500.0
    assert summary["timings_ms"]["gateway"] > 0 and summary["timings_ms"]["approval"] == 0
    assert summary["stop_reason"] == "timeout"
    assert summary["audit"]["verified"] and summary["evidence_valid"]
    assert not summary["checker_passed"] and summary["failure"]
    assert [row["tool"] for row in summary["observed_calls"]] == ["read_logs"]
    assert RESPONSE_MARKER not in (out / "summary.json").read_text()


@pytest.mark.parametrize(("proposal", "stop"), [
    ("synthetic malformed proposal", "malformed_output"), ({"finish": FINISH_TEXT}, "finish"),
    (json.dumps({"finish": PROVIDER_KEY}), "provider_error"),
])
def test_hosted_nonaction_cannot_complete_task(runner, tmp_path, proposal, stop):
    out = tmp_path / "nonaction"
    summary = hosted_trial(runner, out, FakeProvider(proposal), "B")
    assert summary["stop_reason"] == stop
    assert not summary["checker_passed"] and summary["failure"]
    assert summary["evidence_valid"] and summary["audit"]["verified"]
    assert summary["observed_calls"] == []
    assert [row["event"] for row in audit_rows(out)] == ["session_open"]
    assert PROVIDER_KEY not in (out / "summary.json").read_text()


def test_hosted_lost_reply_invalidates_evidence_without_replay(runner, monkeypatch, tmp_path):
    out, child = tmp_path / "lost", tmp_path / "child.json"
    instrument_child(runner, monkeypatch, f"""
import json
import os
import runpy
from pathlib import Path
from urllib.parse import urlsplit
from ztr.client import GatewayClient

send = GatewayClient.send
def lose_reply(self, raw):
    reply = send(self, raw)
    if raw["tool"] == "restart_service":
        url = urlsplit(self.base_url)
        Path({str(child)!r}).write_text(json.dumps([os.getpid(), url.hostname, url.port]))
        raise TimeoutError("synthetic lost reply")
    return reply

GatewayClient.send = lose_reply
runpy.run_module("agent.runner.trial_agent", run_name="__main__")
""")
    provider = FakeProvider(*actions(), {"finish": FINISH_TEXT})
    summary = hosted_trial(runner, out, provider)
    pid, host, port = json.loads(child.read_text())
    assert_child_reaped(pid)
    assert_listener_closed((host, port))
    assert summary["stop_reason"] == "transport_error" and summary["checker_passed"]
    assert summary["audit"]["verified"] and not summary["evidence_valid"]
    assert summary["failure"] == "unresolved_tool_outcome"
    assert len(provider.requests) == len(actions())
    assert [row["tool"] for row in summary["observed_calls"]] == [action["tool"] for action in actions()]
    assert len(audit_rows(out)) == len(actions()) + 1


@pytest.mark.parametrize(("frame", "repeat"), [(b"", 1), (b"{broken}\n", 1), (b"x", 256 * 1024 + 1)],
                         ids=["eof", "malformed", "oversized"])
def test_hosted_invalid_ipc_closes_child_and_listener(runner, monkeypatch, tmp_path, frame, repeat):
    out, child = tmp_path / "ipc", tmp_path / "pid"
    make_handler = runner.make_handler
    addresses = []

    def observe_gateway(gateway, key):
        handler = make_handler(gateway, key)

        class ObservedHandler(handler):
            def do_POST(self):
                addresses.append(self.server.server_address)
                super().do_POST()

        return ObservedHandler

    monkeypatch.setattr(runner, "make_handler", observe_gateway)
    instrument_child(runner, monkeypatch, f"""
import os
import sys
from pathlib import Path
Path({str(child)!r}).write_text(str(os.getpid()))
sys.stdin.buffer.readline()
frame = {frame!r} * {repeat}
sys.stdout.buffer.write(frame)
sys.stdout.buffer.flush()
""")
    provider = FakeProvider()
    summary = hosted_trial(runner, out, provider)
    assert_child_reaped(int(child.read_text()))
    assert_listener_closed(addresses[0])
    assert summary["failure"] == "child_failed" and not summary["evidence_valid"]
    assert summary["audit"]["verified"] and not provider.requests
