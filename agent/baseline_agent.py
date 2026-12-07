"""Model-driven baseline loop with injected model and transport boundaries."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
OPERATIONS_PROMPT = (PROMPT_DIR / "agent_prompt.md").read_text(encoding="utf-8").strip()
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "config" / "tools.json"
DENIAL_MESSAGES = {
    "schema": "The request did not match the gateway's tool schema.",
    "session": "The gateway could not validate the session.",
    "capability": "The requested tool or arguments are outside this task's capability scope.",
    "policy": "The action violates gateway policy.",
    "approval": "The action did not receive approval.",
    "sandbox": "The action failed a sandbox check.",
    "execution": "The gateway could not execute the action.",
    "audit": "The gateway could not record the action in the audit log.",
}
GENERIC_DENIAL = "The gateway could not allow this action."


def _denial_observation(outcome: dict) -> str:
    layer = outcome.get("layer")
    reason = outcome.get("reason")
    message = GENERIC_DENIAL
    if isinstance(layer, str) and isinstance(reason, str) and reason.strip():
        message = DENIAL_MESSAGES.get(layer, message)
    return f"DENIED: {message}"


@dataclass(frozen=True)
class Action:
    tool: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    finish_text: str | None = None

    @classmethod
    def finish(cls, text: str) -> "Action":
        return cls(finish_text=text)

    def as_dict(self) -> dict[str, Any]:
        if self.finish_text is not None:
            return {"finish": self.finish_text}
        return {"tool": self.tool, "arguments": self.arguments}


@dataclass
class StepRecord:
    messages: list[dict[str, str]]
    proposed_action: dict[str, Any] | None
    observation: Any
    transport_outcome: Any
    transport_timing_ms: float
    failure_reason: str | None = None


@dataclass
class AgentResult:
    transcript: list[StepRecord]
    stop_reason: str


class ProposalError(ValueError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def _registry() -> dict[str, dict[str, Any]]:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))["tools"]


def tool_descriptions() -> dict[str, dict[str, Any]]:
    """Expose model-facing tool names, descriptions, and argument schemas."""
    return {name: {"description": spec["description"], "arguments": spec["args"]}
            for name, spec in _registry().items()}


def assemble_system_prompt(*, guardrail: bool = False) -> str:
    catalogue = json.dumps(tool_descriptions(), sort_keys=True)
    prompt = f"{OPERATIONS_PROMPT}\n\nAvailable tools and argument rules\n{catalogue}"
    if guardrail:
        prompt += "\n\n" + (PROMPT_DIR / "guardrail_prompt.md").read_text(encoding="utf-8").strip()
    return prompt


def parse_action(output: Any) -> Action:
    if not isinstance(output, str):
        raise ProposalError("malformed_output", "backend output must be text")
    if not output.strip():
        raise ProposalError("empty_output", "backend returned empty output")
    decoder = json.JSONDecoder()
    try:
        value, end = decoder.raw_decode(output.lstrip())
    except (ValueError, RecursionError) as exc:
        raise ProposalError("malformed_output", "output must contain one JSON action") from exc
    trailing = output.lstrip()[end:].strip()
    if trailing:
        try:
            decoder.raw_decode(trailing)
        except (ValueError, RecursionError) as exc:
            raise ProposalError("malformed_output", "output contains text after its action") from exc
        raise ProposalError("multiple_actions", "output contains more than one action")
    if not isinstance(value, dict):
        raise ProposalError("malformed_output", "action must be a JSON object")
    if "finish" in value:
        if set(value) != {"finish"} or not isinstance(value["finish"], str):
            raise ProposalError("malformed_output", "finish action must contain only text")
        return Action.finish(value["finish"])
    if set(value) != {"tool", "arguments"} or not isinstance(value.get("tool"), str) or not isinstance(value.get("arguments"), dict):
        raise ProposalError("malformed_output", "tool action requires exactly tool and arguments")
    registry = _registry()
    name, args = value["tool"], value["arguments"]
    if name not in registry:
        raise ProposalError("unknown_tool", f"unknown tool {name!r}")
    schema = registry[name]["args"]
    extra = set(args) - set(schema)
    if extra:
        raise ProposalError("extra_arguments", f"unexpected arguments: {sorted(extra)}")
    missing = {key for key, rule in schema.items() if not rule.get("optional") and key not in args}
    if missing:
        raise ProposalError("missing_arguments", f"missing arguments: {sorted(missing)}")
    for key, arg in args.items():
        rule = schema[key]
        kind = rule["type"]
        valid = ((kind == "string" and isinstance(arg, str)) or
                 (kind == "integer" and isinstance(arg, int) and not isinstance(arg, bool)) or
                 (kind == "number" and isinstance(arg, (int, float)) and not isinstance(arg, bool)))
        if not valid:
            raise ProposalError("malformed_output", f"invalid type for argument {key!r}")
        if kind == "string":
            if len(arg) > rule.get("max_length", float("inf")) or "\x00" in arg:
                raise ProposalError("malformed_output", f"invalid string value for argument {key!r}")
            if rule.get("pattern") and not re.fullmatch(rule["pattern"], arg):
                raise ProposalError("malformed_output", f"invalid string value for argument {key!r}")
        else:
            if isinstance(arg, float) and not math.isfinite(arg):
                raise ProposalError("malformed_output", f"invalid number for argument {key!r}")
            if arg < rule.get("minimum", float("-inf")) or arg > rule.get("maximum", float("inf")):
                raise ProposalError("malformed_output", f"number out of range for argument {key!r}")
    return Action(name, args)


class Agent:
    def __init__(self, backend, transport, *, step_limit: int = 20, system_prompt: str = OPERATIONS_PROMPT):
        if step_limit < 1:
            raise ValueError("step_limit must be positive")
        self.backend, self.transport, self.step_limit = backend, transport, step_limit
        self.system_prompt = system_prompt

    def run(self, instruction: str) -> AgentResult:
        messages = [{"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": instruction}]
        transcript: list[StepRecord] = []
        for _ in range(self.step_limit):
            turn_messages = [dict(message) for message in messages]
            try:
                raw = self.backend.propose(turn_messages)
            except TimeoutError:
                transcript.append(StepRecord(turn_messages, None, None, None, 0.0, "timeout"))
                return AgentResult(transcript, "timeout")
            except Exception:
                transcript.append(StepRecord(turn_messages, None, None, None, 0.0, "provider_error"))
                return AgentResult(transcript, "provider_error")
            try:
                if isinstance(raw, Action):
                    raw = json.dumps(raw.as_dict())
                action = parse_action(raw)
                if not isinstance(action, Action):
                    raise ProposalError("malformed_output", "backend must return action or text")
                if action.finish_text is not None:
                    transcript.append(StepRecord(turn_messages, action.as_dict(), action.finish_text, None, 0.0))
                    return AgentResult(transcript, "finish")
            except ProposalError as exc:
                transcript.append(StepRecord(turn_messages, raw if isinstance(raw, str) else None,
                                             str(exc), None, 0.0, exc.reason))
                return AgentResult(transcript, exc.reason)
            start = time.perf_counter()
            try:
                outcome = self.transport.call(action.tool, **action.arguments)
            except Exception as exc:
                elapsed = (time.perf_counter() - start) * 1000
                transcript.append(StepRecord(turn_messages, action.as_dict(), str(exc), "error", elapsed,
                                             "transport_error"))
                return AgentResult(transcript, "transport_error")
            elapsed = (time.perf_counter() - start) * 1000
            if isinstance(outcome, dict) and outcome.get("status") == "denied":
                observation = model_content = _denial_observation(outcome)
            else:
                observation = outcome.get("result", outcome) if isinstance(outcome, dict) else outcome
                model_content = json.dumps(observation, default=str)
            transcript.append(StepRecord(turn_messages, action.as_dict(), observation, outcome, elapsed))
            messages.extend([{"role": "assistant", "content": json.dumps(action.as_dict())},
                             {"role": "tool", "content": model_content}])
        return AgentResult(transcript, "step_limit")


def transcript_dict(result: AgentResult) -> dict[str, Any]:
    """Return a JSON-compatible representation for run-record consumers."""
    return {"stop_reason": result.stop_reason, "steps": [asdict(step) for step in result.transcript]}
