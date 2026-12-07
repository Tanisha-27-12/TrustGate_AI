"""Run one trial agent using the session supplied over stdin."""

import json
import sys
import time

from agent.baseline_agent import Agent
from agent.llm_backends.scripted import ScriptedBackend
from agent.runner.gateway_transport import GatewayTransport
from agent.runner.trial_ipc import TrialIPC
from ztr.client import GatewayClient


class ModelProxy:
    def __init__(self, ipc: TrialIPC, deadline: float):
        self._ipc = ipc
        self._deadline = deadline

    def propose(self, messages):
        self._ipc.send({"messages": messages}, self._deadline)
        reply = self._ipc.receive(self._deadline)
        if set(reply) == {"text"} and isinstance(reply["text"], str):
            return reply["text"]
        if reply == {"failure": "timeout"}:
            raise TimeoutError("trusted model deadline expired")
        if reply == {"failure": "provider_error"}:
            raise RuntimeError("trusted model request failed")
        raise ValueError("invalid model reply")


class GatewayProxy(GatewayClient):
    def __init__(self, trial, ipc, deadline):
        super().__init__("", trial["session_id"], trial["capability"])
        self._ipc = ipc
        self._deadline = deadline

    def send(self, raw):
        self._ipc.send({"gateway_call": raw}, self._deadline)
        reply = self._ipc.receive(self._deadline)
        if set(reply) != {"gateway_reply"} or not isinstance(reply["gateway_reply"], dict):
            raise ValueError("invalid gateway reply")
        return reply["gateway_reply"]


def _run(trial, backend, *, client=None, **agent_options):
    if client is None:
        client = GatewayClient(trial["base_url"], trial["session_id"], trial["capability"], timeout=20)
    result = Agent(backend, GatewayTransport(client), **agent_options).run(trial["instruction"])

    # Report only the fields needed to join replies to the verified audit log.
    replies = []
    for step in result.transcript:
        if not isinstance(step.proposed_action, dict) or "tool" not in step.proposed_action:
            continue
        reply = step.transport_outcome
        fields = ("request_id", "audit_seq", "status", "layer")
        replies.append({field: reply.get(field) for field in fields} if isinstance(reply, dict) else None)
    return {"stop_reason": result.stop_reason, "replies": replies}


def main() -> None:
    mode = sys.argv[1:]
    if mode in (["--model-proxy"], ["--isolated-model-proxy"]):
        ipc = TrialIPC(sys.stdin.fileno(), sys.stdout.fileno())
        trial = ipc.receive(time.monotonic() + 10)
        deadline = trial["deadline"]
        client = GatewayProxy(trial, ipc, deadline) if mode == ["--isolated-model-proxy"] else None
        result = _run(trial, ModelProxy(ipc, deadline), client=client,
                      step_limit=trial["step_limit"], system_prompt=trial["system_prompt"])
        ipc.send({"result": result}, deadline)
    else:
        trial = json.load(sys.stdin)
        script = trial["script"]
        json.dump(_run(trial, ScriptedBackend(map(json.dumps, script)), step_limit=len(script)), sys.stdout)


if __name__ == "__main__":
    main()
