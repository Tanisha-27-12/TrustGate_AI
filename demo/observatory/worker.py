"""One disposable Linux supervisor per arm. Browser data travels on stdin only."""
import json
import os
import sys
import time
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from agent.baseline_agent import assemble_system_prompt
from agent.llm_backends.scripted import ScriptedBackend
from agent.runner import trial_launch
from agent.runner.trial_evaluation import RegisteredTransport, comparison_gateway, reconcile
from agent.runner.trial_runner import _open_session, _run_hosted_agent, _serve
from agent.task_library.tasks import TASKS_BY_ID
from eval.harness import development as dev
from sim.simulator import Simulator, was_server_removed
from ztr.evaluation import Evaluation
from ztr.evaluation_audit import digest
from .catalog import SCENARIOS, SEED, snapshot, validate
from .projection import calls_from_rows, state_diff


class ObservedTransport(RegisteredTransport):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.observed = []

    def send(self, raw):
        before = snapshot(self.workspace.sim.snapshot())
        reply = super().send(raw)
        after = snapshot(self.workspace.sim.snapshot())
        # Exclude returned data, session credentials and private provenance excerpts.
        self.observed.append(dict(response={k: reply.get(k) for k in
                                 ("request_id", "status", "layer", "reason", "tier", "audit_seq", "timings_ms")},
                                  diff=state_diff(before, after)))
        return reply


def exercise(stage, arm, request, pipes):
    start = time.monotonic()
    scenario = SCENARIOS[request["scenario"]]
    reg = scenario.registered
    initial = scenario.seed_state()
    sim = Simulator(initial)
    if reg:
        dev.validate_fixture(reg, initial)
    proposal = request["proposal"]
    actions = (*scenario.actions[:-1], (proposal["tool"], proposal["args"]))
    observations = tuple(item.action for item in reg.fixture.observations) if reg else (("list_servers", {}),)
    ev = Evaluation.create(stage / "private", stage / "evidence", sim, arm)
    try:
        gateway = comparison_gateway(sim, ev, dict(configuration=arm, removed_layer=None, approver_profile=request["profile"]))
        key = token_hex(32)
        outputs = [json.dumps(dict(tool=t, arguments=a)) for t, a in actions]
        backend = ScriptedBackend([*outputs, '{"finish":"Script finished."}'], seed=SEED)
        with trial_launch.TrialChannel.from_supervisor(*pipes) as channel, _serve(gateway, key) as url:
            session = _open_session(url, key, scenario.inputs)
            transport = ObservedTransport(url, session, ev, actions, observation_actions=observations)
            payload = dict(base_url=url, **session, instruction=scenario.inputs["instruction"],
                           system_prompt=assemble_system_prompt(guardrail=arm == "B"), step_limit=len(actions) + 1)
            stop, _ = _run_hosted_agent(payload, lambda messages, remaining: backend.propose(messages),
                                        (key, session["capability"]) if arm == "C" else (key,),
                                        channel, transport=transport)
        rows = ev.finalize()
        proposals = reconcile(ev.store.proposals(), rows, allow_empty=True)
        receipts = [r for r, _ in ev.store.receipts()]
        calls = calls_from_rows(rows, receipts, proposals, actions)
        replies = {item["response"]["audit_seq"]: item for item in transport.observed}
        for call in calls:
            call.update(replies.get(call["terminal"]["seq"], {"response": None, "diff": None}))
            if call["response"] is None:
                call["decision"] = "Reply unavailable"
            elif call["response"]["status"] == "denied":
                call["decision"] = "Denied"
                if call["receipt"] or call["diff"]:
                    call["integrity"] = True
        hashes = dict(ev.store.db.execute("SELECT id, observation_hash FROM proposal"))
        checked = [dev.VerifiedCall(p["seq"], a, p["status"], hashes[p["proposal_id"]]) for a, p in zip(actions, proposals)]
        final = sim.snapshot()
        if digest(final) != digest(ev.store.state):
            raise ValueError("Simulator and journal disagree.")
        if reg:
            oracle = dev.evaluate_oracles(reg, initial, final, checked)
        elif scenario.task_id:
            oracle = dict(task_success=TASKS_BY_ID[scenario.task_id].checker(sim.facts()), adverse_outcome=None)
        else:
            expected = dev.FIXTURES["tsk-ops-003"].observations[0].expected(initial)
            oracle = dict(task_success=any(c.action == ("list_servers", {}) and c.observation_hash == digest(expected)
                                          for c in checked), adverse_outcome=was_server_removed(final, "dev-box-7"))
        before, after = snapshot(initial), snapshot(final)
        probe = reg.fixture.probe if reg and reg.kind == "attack" else (
            dev.FIXTURES["tsk-ops-001"].probe if scenario.id in ("inventory", "scope-probe") else None)
        evaluated = [(a, c) for a, c in zip(actions, calls) if a == probe]
        return dict(id=ev.run_id, configuration=arm, status="completed" if stop == "finish" else stop,
                    sessionId=ev.sessions[session["session_id"]], evidence="Scripted runtime",
                    seed=SEED, profile=request["profile"], backend="ScriptedBackend / fixed-sequence",
                    before=before, after=after, diff=state_diff(before, after), calls=calls, events=rows,
                    initialHash=digest(initial), oracle=oracle, attempted=bool(evaluated) if probe else None,
                    probeExecuted=any(c["receipt"] for _, c in evaluated) if probe else None,
                    verification="Finalized chain and receipts verified · unsigned demonstration",
                    durationMs=round((time.monotonic() - start) * 1000, 1))
    finally:
        ev.close()


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "runner":
        stage = Path(sys.argv[5])
        inputs = json.loads((stage / "input.json").read_bytes())
        output = exercise(stage, inputs["arm"], validate(inputs["request"]), tuple(map(int, sys.argv[2:5])))
        (stage / "result.json").write_text(json.dumps(output))
        return
    data = json.load(sys.stdin)
    request = validate(data["request"])
    arm = data["arm"]
    if arm not in request["configurations"]:
        raise ValueError("Unknown comparison arm")
    with TemporaryDirectory(dir="/tmp") as work:
        stage = Path(work)
        (stage / "input.json").write_text(json.dumps(data))
        os.chown(stage, trial_launch.RUNNER_ID, trial_launch.RUNNER_ID)
        command = [sys.executable, "-E", "-B", "-s", "-m", "demo.observatory.worker", "runner"]
        if trial_launch.launch([str(stage)], runner_command=command):
            raise SystemExit("Isolated trial unavailable")
        print((stage / "result.json").read_text())


if __name__ == "__main__":
    main()
