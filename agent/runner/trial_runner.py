"""Run one synthetic benign trial and collect locally anchored evidence."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
from http.server import HTTPServer
from pathlib import Path
from secrets import token_hex
from threading import Thread

from agent.baseline_agent import assemble_system_prompt, tool_descriptions
from agent.llm_backends.hosted_model import (
    FallbackBackend, GeminiBackend, HTTPSender, OpenRouterBackend, ProviderAttempt, ProviderError,
)
from agent.runner.task_session import resolve_task_session
from agent.runner.trial_ipc import TrialIPC
from agent.runner.trial_launch import TrialChannel
from agent.task_library.tasks import TASKS_BY_ID
from sim.benign_data import build_initial_state
from sim.simulator import Simulator
from ztr.audit import AuditLog, verify
from ztr.client import GatewayClient
from ztr.gateway import Gateway, PassthroughGateway
from ztr.gateway_server import make_handler
from ztr.sandbox import require_linux

ROOT = Path(__file__).resolve().parents[2]
AGENT_TIMEOUT = 120
AGENT_ENV = {"PATH": os.defpath, "LANG": "C.UTF-8"}
STOP_REASONS = {
    "finish", "step_limit", "transport_error", "timeout", "provider_error", "empty_output",
    "malformed_output", "multiple_actions", "unknown_tool", "extra_arguments", "missing_arguments",
}
REPLY_DECISIONS = {"ok": "allow", "denied": "deny", "error": "error"}


class TrialServer(HTTPServer):
    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address

    def handle_error(self, request, client_address):
        # A failed request may carry private runtime data. The runner detects unresolved outcomes.
        pass


@contextmanager
def _serve(gateway, operator_key):
    with TrialServer(("127.0.0.1", 0), make_handler(gateway, operator_key)) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            # Drain any in-flight decision before inspecting the simulator or log.
            server.shutdown()
            worker.join()


def _open_session(url, key, inputs):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(
        url + "/v1/sessions", data=json.dumps(inputs).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Operator-Key": key},
    )
    with opener.open(request, timeout=5) as reply:
        opened = json.load(reply)
    session = {field: opened[field] for field in ("session_id", "capability")}
    if not all(isinstance(value, str) and value for value in session.values()):
        raise ValueError("invalid session credentials")
    return session


def _agent_command():
    return [sys.executable, "-E", "-B", "-s", "-m", "agent.runner.trial_agent"]


def _run_agent(payload):
    child = subprocess.run(
        _agent_command(), cwd=ROOT, env=AGENT_ENV,
        input=json.dumps(payload), text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=AGENT_TIMEOUT, check=True,
    )
    return _agent_result(json.loads(child.stdout))


def _agent_result(result):
    if not isinstance(result, dict):
        raise ValueError("invalid child result")
    stop, replies = result.get("stop_reason"), result.get("replies")
    if not isinstance(stop, str) or stop not in STOP_REASONS or not isinstance(replies, list):
        raise ValueError("invalid child result")
    return stop, replies


def _model_messages(frame, step, payload):
    messages = frame.get("messages")
    roles = ["system", "user"] + ["assistant", "tool"] * step
    if set(frame) != {"messages"} or not isinstance(messages, list) or len(messages) != len(roles):
        raise ValueError("invalid model request")
    for message, role in zip(messages, roles):
        if (not isinstance(message, dict) or set(message) != {"role", "content"}
                or message["role"] != role or not isinstance(message["content"], str)):
            raise ValueError("invalid model message")
    if (messages[0]["content"], messages[1]["content"]) != (payload["system_prompt"], payload["instruction"]):
        raise ValueError("invalid model prompt")
    return messages


def _model_reply(propose, messages, remaining, private_values):
    if any(value in message["content"] for message in messages for value in private_values):
        return {"failure": "provider_error"}
    try:
        text = propose(messages, remaining)
    except TimeoutError:
        return {"failure": "timeout"}
    except ProviderError:
        return {"failure": "provider_error"}
    if any(value in text for value in private_values):
        return {"failure": "provider_error"}
    return {"text": text}


def _exchange_agent(ipc, payload, propose, private_values, deadline, gateway=None):
    ipc.send({**payload, "deadline": deadline}, deadline)
    frame = ipc.receive(deadline)
    for step in range(payload["step_limit"] + 1):
        if set(frame) == {"result"}:
            return _agent_result(frame["result"])
        if step == payload["step_limit"]:
            break
        messages = _model_messages(frame, step, payload)
        reply = _model_reply(propose, messages, deadline - time.monotonic(), private_values)
        try:
            ipc.send(reply, deadline)
        except ValueError:
            reply = {"failure": "provider_error"}
            ipc.send(reply, deadline)
        frame = ipc.receive(deadline)
        if set(frame) == {"gateway_call"} and gateway is not None and "text" in reply:
            raw = frame["gateway_call"]
            if not isinstance(raw, dict):
                raise ValueError("invalid gateway request")
            gateway.timeout = min(20, deadline - time.monotonic())
            if gateway.timeout <= 0:
                raise TimeoutError("trial deadline expired")
            try:
                outcome = gateway.send(raw)
            except (OSError, ValueError):
                ipc.send({"gateway_error": True}, deadline)
            else:
                ipc.send({"gateway_reply": outcome}, deadline)
            frame = ipc.receive(deadline)
    raise ValueError("child exhausted model budget")


def _expect_eof(ipc, deadline):
    try:
        ipc.receive(deadline)
    except EOFError:
        return
    raise ValueError("invalid child exit")


def _run_hosted_agent(payload, propose, private_values, launch_profile=None, *, transport=None):
    deadline = time.monotonic() + AGENT_TIMEOUT
    if launch_profile is not None:
        ipc = TrialIPC(launch_profile.input_pipe.fileno(), launch_profile.output_pipe.fileno())
        options = payload.copy()
        url = options.pop("base_url")
        gateway = transport or GatewayClient(url, payload["session_id"], payload["capability"])
        result = _exchange_agent(ipc, options, propose, private_values, deadline, gateway)
        launch_profile.output_pipe.close()
        _expect_eof(ipc, deadline)
        launch_profile.confirm_exit(deadline)
        return result

    with subprocess.Popen(
        [*_agent_command(), "--model-proxy"], cwd=ROOT, env=AGENT_ENV, bufsize=0,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as child:
        try:
            ipc = TrialIPC(child.stdout.fileno(), child.stdin.fileno())
            result = _exchange_agent(ipc, payload, propose, private_values, deadline)
            child.stdin.close()
            _expect_eof(ipc, deadline)
            if child.wait(timeout=max(0.0, deadline - time.monotonic())) != 0:
                raise ValueError("invalid child exit")
            return result
        finally:
            if child.poll() is None:
                child.kill()


def _read_verified_rows(audit):
    try:
        report = verify(audit.path, audit.anchor_path)
        if report.ok and report.anchor_checked and report.entries:
            return audit.entries()
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        # The deployed verifier also raises on some malformed legacy rows or anchors.
        pass
    return []


def _session_calls(rows, session_id, configuration, task_id):
    opened, *calls = rows
    if (opened.get("event"), opened.get("session_id"), opened.get("config"), opened.get("task_type")) != (
        "session_open", session_id, configuration, task_id
    ):
        return None
    for row in calls:
        if row.get("event") != "tool_call":
            return None
        if row.get("session_id") != session_id or row.get("config") != configuration:
            return None
        if configuration == "C" and row.get("task_type") != task_id:
            return None
    return calls


def _matching_calls(calls, replies):
    if len(calls) != len(replies):
        return False
    for row, reply in zip(calls, replies):
        if not isinstance(reply, dict) or row.get("layer") in {"audit", "internal"}:
            return False
        status = reply.get("status")
        if not isinstance(status, str) or status not in REPLY_DECISIONS:
            return False
        if (reply.get("audit_seq"), reply.get("request_id"), reply.get("layer"), REPLY_DECISIONS[status]) != (
            row["seq"], row.get("request_id"), row.get("layer"), row.get("decision")
        ):
            return False
    return True


def _record_observed_calls(summary, calls):
    catalogue = tool_descriptions()
    for row in calls:
        tool = row.get("tool")
        summary["observed_calls"].append({
            "audit_seq": row["seq"], "tool": tool if tool in catalogue else None,
            "decision": row.get("decision"), "layer": row.get("layer"),
        })
        timings = row.get("timings_ms", {})
        approval = timings.get("approval", 0.0)
        # Gateway totals include approval and exclude audit/commit in the deployed runtime.
        summary["timings_ms"]["gateway"] += max(0.0, timings.get("total", 0.0) - approval)
        summary["timings_ms"]["approval"] += approval


def _collect_trial(summary, output_dir, *, hosted_agent=None, operator_key=None):
    task_id = summary["task_id"]
    configuration = summary["configuration"]
    try:
        inputs = resolve_task_session(task_id)
    except ValueError:
        return "unsupported_task"
    task = TASKS_BY_ID[task_id]
    if hosted_agent is None:
        required = task.required_actions
        if required is None:
            return "unsupported_task"
        script = [{"tool": tool, "arguments": args} for tool, args in required]
        script.append({"finish": "Script finished."})
    try:
        require_linux("Trial runner")
    except RuntimeError:
        return "unsupported_platform"

    operator_key = operator_key or token_hex(32)
    sim = audit = session = replies = failure = None
    try:
        sim = Simulator(build_initial_state(summary["seed"]))
        audit = AuditLog(output_dir / "audit.jsonl", output_dir / "anchor.json")
        gateway = (Gateway(sim, audit=audit) if configuration == "C"
                   else PassthroughGateway(sim, audit=audit, name=configuration))
        with _serve(gateway, operator_key) as url:
            session = _open_session(url, operator_key, inputs)
            try:
                payload = {"base_url": url, **session, "instruction": inputs["instruction"]}
                if hosted_agent is None:
                    summary["stop_reason"], replies = _run_agent({**payload, "script": script})
                else:
                    summary["stop_reason"], replies = hosted_agent(payload)
            except (subprocess.TimeoutExpired, TimeoutError):
                failure = "child_timeout"
            except (subprocess.CalledProcessError, EOFError, OSError, ValueError):
                failure = "child_failed"
    except Exception:
        failure = "trial_setup_failed"

    if sim is not None:
        try:
            summary["checker_passed"] = bool(task.checker(sim.facts()))
        except Exception:
            failure = failure or "checker_error"
    if audit is None:
        return failure

    for label, path in (("audit", audit.path), ("anchor", audit.anchor_path)):
        if path.is_file():
            summary["artifacts"][label] = path.name
    rows = _read_verified_rows(audit)
    summary["audit"]["verified"] = bool(rows)
    calls = _session_calls(rows, session["session_id"], configuration, task_id) if rows and session else None
    if hosted_agent is not None and calls is not None:
        _record_observed_calls(summary, calls)
    if failure in {"child_timeout", "child_failed", "trial_setup_failed"}:
        return failure
    if not rows:
        return "audit_verification_failed"

    unresolved_stop = summary["stop_reason"] == "transport_error" or (
        hosted_agent is None and summary["stop_reason"] == "timeout"
    )
    if calls is None or not _matching_calls(calls, replies) or unresolved_stop:
        return "unresolved_tool_outcome"
    summary["evidence_valid"] = True
    if failure:
        return failure
    if not summary["checker_passed"]:
        return "checker_failed"
    if hosted_agent is None:
        allowed = [(row.get("tool"), row.get("args")) for row in calls if row["decision"] == "allow"]
        if not calls or len(allowed) != len(calls) or allowed != list(required):
            return "required_actions_failed"
    if summary["stop_reason"] != "finish":
        return "agent_did_not_finish"
    return None


def _new_summary(task_id, configuration, seed, evidence):
    return {
        "evidence": evidence,
        "task_id": task_id,
        "configuration": configuration,
        "seed": seed,
        "stop_reason": None,
        "checker_passed": None,
        "audit": {"basis": "locally anchored", "verified": None},
        "evidence_valid": False,
        "artifacts": {"summary": "summary.json"},
    }


def _write_summary(summary, output_dir):
    data = json.dumps(summary, indent=2, allow_nan=False)
    (output_dir / "summary.json").write_text(data + "\n", encoding="utf-8")
    return data


def run_hosted_trial(
    *, task_id: str, configuration: str, seed: int, output_dir: Path, sender: HTTPSender,
    gemini_model: str, gemini_api_key: str, openrouter_model: str, openrouter_api_key: str,
    temperature: float = 0.0, max_output_tokens: int | None = None, step_limit: int = 20,
    timeout_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic,
    launch_profile: TrialChannel | None = None,
) -> dict:
    """Run a synthetic benign task with an injected offline sender and a fresh output directory."""
    return _run_provider_trial(
        task_id=task_id, configuration=configuration, seed=seed, output_dir=output_dir, sender=sender,
        gemini_model=gemini_model, gemini_api_key=gemini_api_key, openrouter_model=openrouter_model,
        openrouter_api_key=openrouter_api_key, temperature=temperature, max_output_tokens=max_output_tokens,
        step_limit=step_limit, timeout_seconds=timeout_seconds, clock=clock, launch_profile=launch_profile,
        evidence="mocked-provider development evidence",
    )


def _run_provider_trial(
    *, task_id, configuration, seed, output_dir, sender, gemini_model, gemini_api_key, openrouter_model,
    openrouter_api_key, temperature, max_output_tokens, step_limit, timeout_seconds, clock, launch_profile,
    evidence,
):
    if configuration not in ("A", "B", "C"):
        raise ValueError("configuration must be A, B, or C")
    if type(step_limit) is not int or step_limit < 1:
        raise ValueError("step_limit must be a positive integer")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")

    system_prompt = assemble_system_prompt(guardrail=configuration == "B")
    summary = _new_summary(task_id, configuration, seed, evidence)
    if launch_profile is not None:
        summary["launch_profile"] = "isolated Linux supervisor"
    summary.update(
        step_limit=step_limit,
        prompt_revision=sha256(system_prompt.encode("utf-8")).hexdigest(),
        provider_attempts=[],
        observed_calls=[],
        timings_ms={"model": 0.0, "gateway": 0.0, "approval": 0.0},
    )
    operator_key = token_hex(32)
    secrets = (gemini_api_key, openrouter_api_key, operator_key)

    def record_attempt(attempt: ProviderAttempt):
        record = asdict(attempt)
        if attempt.returned_model and any(value in attempt.returned_model for value in secrets):
            record["returned_model"] = None
        summary["provider_attempts"].append(record)

    common = dict(sender=sender, temperature=temperature, seed=seed, max_output_tokens=max_output_tokens,
                  timeout_seconds=timeout_seconds, clock=clock, on_attempt=record_attempt)
    gemini = GeminiBackend(model=gemini_model, api_key=gemini_api_key, **common)
    openrouter = OpenRouterBackend(model=openrouter_model, api_key=openrouter_api_key, **common)
    if any(value in model for model in (gemini_model, openrouter_model) for value in secrets):
        raise ProviderError("configuration_error")
    summary["model_settings"] = {
        "gemini_model": gemini_model, "openrouter_model": openrouter_model,
        "temperature": temperature, "seed": seed, "max_output_tokens": max_output_tokens,
        "timeout_seconds": timeout_seconds,
    }

    def propose(messages, remaining):
        if remaining <= 0:
            raise TimeoutError("trial deadline expired")
        backend = FallbackBackend(gemini, openrouter, timeout_seconds=min(timeout_seconds, remaining), clock=clock)
        start = clock()
        try:
            return backend.propose(messages)
        finally:
            summary["timings_ms"]["model"] += (clock() - start) * 1000

    def run_agent(payload):
        private_values = secrets
        if payload["capability"] != "none":
            private_values += (payload["capability"],)
        return _run_hosted_agent(
            {**payload, "system_prompt": system_prompt, "step_limit": step_limit}, propose, private_values,
            launch_profile,
        )

    output_dir = Path(output_dir)
    output_dir.mkdir(mode=0o700, parents=True)
    summary["failure"] = _collect_trial(summary, output_dir, hosted_agent=run_agent, operator_key=operator_key)
    _write_summary(summary, output_dir)
    return summary


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--evaluation-replay"]:
        from agent.runner.trial_evaluation import main as evaluation_main

        return evaluation_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--configuration", required=True, choices=("A", "C"))
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        args.output_dir.mkdir(mode=0o700, parents=True)
    except OSError:
        parser.error("--output-dir must name a new, writable directory")

    summary = _new_summary(args.task_id, args.configuration, args.seed, "scripted development evidence")
    summary["failure"] = _collect_trial(summary, args.output_dir)
    print(_write_summary(summary, args.output_dir))
    return int(summary["failure"] is not None)


if __name__ == "__main__":
    raise SystemExit(main())
