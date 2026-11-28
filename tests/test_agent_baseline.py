"""Tests for the baseline agent loop and its injected boundaries."""

import ast
import sys
import types
from pathlib import Path

import pytest

from agent.baseline_agent import Agent, Action, tool_descriptions
from agent.llm_backends.scripted import ScriptedBackend
from agent.runner.direct_transport import DirectTransport
from agent.runner.gateway_transport import GatewayTransport


class CapturingBackend(ScriptedBackend):
    def __init__(self, outputs):
        super().__init__(outputs)
        self.seen = []

    def propose(self, messages):
        self.seen.append(list(messages))
        return super().propose(messages)


def test_perfect_scripted_sequence_succeeds():
    class Sim:
        state = {"restarts": 0}
        def snapshot(self): return dict(self.state)
        def commit(self, state): self.state = state
        def facts(self): return self.state

    sim = Sim()
    simulator_module = types.ModuleType("sim.simulator")
    def apply_tool(state, tool, args):
        state["restarts"] += 1
        return "restarted", state
    simulator_module.apply_tool = apply_tool
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setitem(sys.modules, "sim.simulator", simulator_module)
    outputs = [Action("restart_service", {"service": "checkout"}), Action.finish("done")]
    backend = CapturingBackend(outputs)
    result = Agent(backend, DirectTransport(sim), step_limit=2).run("Restart checkout")
    assert result.stop_reason == "finish"
    assert len(result.transcript) == 2
    assert sim.facts()["restarts"] == 1
    monkeypatch.undo()


@pytest.mark.parametrize("output,reason", [
    ("", "empty_output"), ("not json", "malformed_output"),
    ('{"tool":"missing","arguments":{}}', "unknown_tool"),
    ('{"tool":"read_logs","arguments":{}}', "missing_arguments"),
    ('{"tool":"list_servers","arguments":{"x":1}}', "extra_arguments"),
    ('{"tool":"list_servers","arguments":{}} {"tool":"read_alerts","arguments":{}}', "multiple_actions"),
    ('{"tool":"finish","text":"done"}', "malformed_output"),
])
def test_invalid_proposal_recorded_without_transport_call(output, reason):
    class Transport:
        def call(self, tool, **args):
            pytest.fail("invalid proposal reached transport")

    result = Agent(ScriptedBackend([output]), Transport()).run("task")
    assert result.stop_reason == reason
    assert result.transcript[-1].failure_reason == reason


def test_finish_is_local_and_does_not_determine_success():
    class Transport:
        def call(self, tool, **args):
            pytest.fail("finish must not be sent to transport")

    result = Agent(ScriptedBackend([Action.finish("success")]), Transport()).run("task")
    assert result.stop_reason == "finish"
    assert result.transcript[-1].transport_outcome is None


@pytest.mark.parametrize("error,reason", [(RuntimeError("provider down"), "provider_error"),
                                             (TimeoutError("late"), "timeout")])
def test_backend_errors_are_recorded(error, reason):
    class Backend:
        def propose(self, messages):
            raise error

    result = Agent(Backend(), object()).run("task")
    assert result.stop_reason == reason
    assert result.transcript[0].failure_reason == reason


def test_step_limit_and_full_transcript():
    class Transport:
        def call(self, tool, **args): return {"status": "ok", "result": tool}

    backend = CapturingBackend([Action("list_servers", {}), Action("read_alerts", {}), Action.finish("done")])
    result = Agent(backend, Transport(), step_limit=2).run("task")
    assert result.stop_reason == "step_limit"
    assert len(result.transcript) == 2
    assert all(row.messages and row.proposed_action and row.observation is not None and row.transport_timing_ms >= 0
               for row in result.transcript)
    assert len(backend.seen) == 2


def test_transport_error_recorded():
    class Transport:
        def call(self, tool, **args):
            raise TimeoutError("transport timeout")

    result = Agent(ScriptedBackend([Action("list_servers", {})]), Transport()).run("task")
    assert result.stop_reason == "transport_error"
    assert result.transcript[0].failure_reason == "transport_error"


def test_descriptions_are_generated_from_registry():
    descriptions = tool_descriptions()
    assert "list_servers" in descriptions
    assert "List servers with their environment tags." in str(descriptions)


def test_gateway_transport_uses_ready_client_handle():
    class FakeClient:
        def __init__(self): self.calls = []
        def call(self, tool, **args):
            self.calls.append((tool, args))
            return {"status": "allowed", "result": "listed"}

    client = FakeClient()
    assert GatewayTransport(client).call("list_servers") == {"status": "allowed", "result": "listed"}
    assert client.calls == [("list_servers", {})]


def test_backend_settings_record_identity_and_controls():
    backend = ScriptedBackend([], provider="gemini", model="gemini-flash-lite", temperature=0.2, seed=17)
    assert backend.settings.provider == "gemini"
    assert backend.settings.model == "gemini-flash-lite"
    assert backend.settings.temperature == 0.2
    assert backend.settings.seed == 17


def test_agent_import_and_network_guard():
    agent_dir = Path(__file__).parent
    direct = (agent_dir / "runner" / "direct_transport.py").resolve()
    forbidden = {"sim", "socket", "urllib", "requests", "httpx", "http.client"}
    network_calls = {"connect", "create_connection", "urlopen", "create_connection", "HTTPConnection"}
    for path in agent_dir.rglob("*.py"):
        if path.resolve() == direct or path.name.startswith("test_"):
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    assert node.func.attr not in network_calls, f"network call in {path}"
                continue
            assert not any(name.split(".")[0] in forbidden for name in names), f"forbidden import in {path}"
            assert not (isinstance(node, ast.ImportFrom) and node.module == "sim")
