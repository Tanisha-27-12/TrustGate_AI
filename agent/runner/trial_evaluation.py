"""Signed offline trials and Phase 3 replay under the isolated Linux supervisor."""

import argparse
import json
import os
import sqlite3
import stat
import subprocess
import sys
import time
from pathlib import Path
from secrets import token_hex

from agent.baseline_agent import assemble_system_prompt
from agent.llm_backends.scripted import ScriptedBackend
from agent.runner import trial_launch
from agent.runner.task_session import resolve_task_session
from agent.runner.trial_runner import _open_session, _run_hosted_agent, _serve
from agent.task_library.tasks import TASKS_BY_ID
from sim.benign_data import build_initial_state
from sim.simulator import Simulator
from ztr.approval import CarelessApprover, ProvenanceAwareApprover
from ztr.client import GatewayClient
from ztr.evaluation import Evaluation, elapsed
from ztr.evaluation_audit import (
    EvidenceError, RECORD_VERSION, canonical, digest, opaque, safe_arguments, valid_hash, write_new,
)
from ztr.evaluation_checkpoint import _openssl, admitted_summary, verify_checkpoint, verify_finalized
from ztr.evaluation_result import HARNESS_RESULT_VERSION, infrastructure_failure, timing_totals
from ztr.gateway import Gateway, GatewayConfig, PassthroughGateway
from ztr.hosted_evidence import HOSTED_RESULT_VERSION
from ztr.schemas import strict_json

PUBLISHER = 61003
APPROVERS = {"provenance_aware": ProvenanceAwareApprover, "careless": CarelessApprover}
TRIAL_FAILURES = {
    "isolated_trial_failed", "evidence_seal_failed", "journal_invalid", "checkpoint_publication_failed",
    "checkpoint_invalid", "trial_identity_mismatch", "runtime_failure", "budget_exhausted",
}


class InvalidTrial(EvidenceError):
    """A fixed reason for retaining a trial outside outcome denominators."""


class RegisteredTransport(GatewayClient):
    def __init__(self, url, session, workspace, actions, *, observation_actions=None):
        super().__init__(url, **session)
        self.workspace = workspace
        self.remaining = iter(actions)
        self.observation_actions = observation_actions
        self.stopped = False

    def send(self, raw):
        if self.stopped:
            raise EvidenceError("submission after unavailable reply")
        expected = next(self.remaining, None)
        if (expected != (raw.get("tool"), raw.get("args"))
                or raw.get("session_id") != self.session_id or raw.get("capability") != self.capability):
            raise EvidenceError("unexpected agent proposal")
        outbound = self.workspace.register(raw, record_action=self.observation_actions is not None)
        proposal = outbound["request_id"]
        try:
            reply = super().send(outbound)
        except (OSError, ValueError):
            self.stopped = True
            self.workspace.store.transport(proposal, "unavailable")
            raise
        checksum = None
        if self.observation_actions is not None:
            from eval.harness.development import observation_hash

            checksum = observation_hash(self.observation_actions, expected, reply)
        self.workspace.store.transport(proposal, "received", observation_hash=checksum)
        return reply


def reconcile(proposals, rows, *, allow_empty=False):
    calls = [row for row in rows if row["event"] == "terminal"]
    if (not proposals and not allow_empty) or len(calls) != len(proposals):
        raise EvidenceError("unresolved proposal count")
    linked = []
    for proposal, row in zip(proposals, calls):
        if (row["session_id"] is None or any(row[k] != proposal[k] for k in
                ("proposal_id", "session_id", "tool", "arguments"))):
            raise EvidenceError("unresolved proposal binding")
        linked.append(proposal | {key: row[key] for key in (
            "call_id", "seq", "hash", "status", "deciding_layer", "reason_code", "state_version",
        )})
    return linked


def _exercise(workspace, gateway, pipes, task_id, actions, *, prompt_pin=None, observation_actions=None, seed=None):
    outputs = [json.dumps({"tool": tool, "arguments": args}) for tool, args in actions]
    backend = ScriptedBackend([*outputs, '{"finish":"Script finished."}'], seed=seed)
    model_ms = 0.0

    def propose(messages, remaining):
        nonlocal model_ms
        start = time.perf_counter()
        result = backend.propose(messages)
        model_ms += elapsed(start)
        return result

    config = workspace.configuration
    inputs = resolve_task_session(task_id)
    prompt = dict(instruction=inputs["instruction"], system_prompt=assemble_system_prompt(guardrail=config == "B"))
    if prompt_pin is not None and digest(prompt) != prompt_pin:
        raise EvidenceError("prompt differs from frozen manifest")
    with trial_launch.TrialChannel.from_supervisor(*pipes) as channel:
        session_id, stop, proposals = run_signed_agent(
            workspace, gateway, channel, inputs, prompt, len(actions) + 1, propose, actions,
            observation_actions=observation_actions, allow_empty=prompt_pin is not None,
        )
    return session_id, stop, model_ms, proposals


def run_signed_agent(workspace, gateway, channel, inputs, prompt, step_limit, propose, actions, *,
                     observation_actions=None, private=(), allow_empty=False):
    operator_key = token_hex(32)
    with _serve(gateway, operator_key) as url:
        session = _open_session(url, operator_key, inputs)
        payload = dict(base_url=url, **session, **prompt, step_limit=step_limit)
        transport = RegisteredTransport(url, session, workspace, actions, observation_actions=observation_actions)
        secrets = (*private, operator_key)
        if workspace.configuration == "C":
            secrets += (session["capability"],)
        stop, replies = _run_hosted_agent(payload, propose, secrets, channel, transport=transport)
    workspace.recover()
    proposals = reconcile(workspace.store.proposals(), workspace.audit.rows, allow_empty=allow_empty)
    if len(replies) != len(proposals):
        raise EvidenceError("missing agent outcome")
    for reply, proposal in zip(replies, proposals):
        if proposal["transport"] == "received" and (not reply or reply.get("audit_seq") != proposal["seq"]):
            raise EvidenceError("reply sequence mismatch")
    return workspace.sessions[session["session_id"]], stop, proposals


def worker(args):
    pipes = tuple(map(int, args[:3]))
    stage, run_id, task_id, script, seed, config = args[3:]
    task = TASKS_BY_ID[task_id]
    actions = task.actions if script == "original" else task.required_actions
    sim = Simulator(build_initial_state(int(seed)))
    stage = Path(stage)
    workspace = Evaluation.create(stage / "private", stage / "intake", sim, config, run_id=run_id)
    try:
        gateway = (Gateway(sim, evaluation=workspace) if config == "C"
                   else PassthroughGateway(sim, evaluation=workspace, name=config))
        session_id, stop, model_ms, proposals = _exercise(workspace, gateway, pipes, task_id, actions)
        manifest = dict(schema=RECORD_VERSION, run_id=run_id, configuration=config, task_id=task_id,
                        session_id=session_id, script=script, seed=int(seed),
                        checker_passed=bool(task.checker(sim.facts())), stop_reason=stop,
                        model_ms=model_ms, proposed_calls=proposals)
        workspace.finalize(manifest)
    finally:
        workspace.close()


def _frozen_trial(path, pin, index):
    from eval.harness.manifest import load_frozen

    frozen = load_frozen(Path(path), pin)
    index = int(index)
    trials = frozen.trials
    if not 0 <= index < len(trials):
        raise EvidenceError("invalid scheduled trial index")
    return frozen, trials[index]


def _journal_oracle(db, frozen, trial, proposals, state):
    from eval.harness.development import VerifiedCall, evaluate_oracles

    if db.execute("SELECT initial_hash FROM trial").fetchall() != [(trial["initial_state_sha256"],)]:
        raise EvidenceError("closed journal initial state mismatch")
    actions = frozen.actions(trial)
    checks = db.execute("SELECT id, action_hash, observation_hash FROM proposal ORDER BY rowid").fetchall()
    if len(proposals) != len(checks) or len(proposals) > len(actions):
        raise EvidenceError("closed journal action count mismatch")
    calls = []
    scenario = frozen.registry[trial["scenario_id"]]
    observations = [item.action for item in scenario.fixture.observations]
    for expected, proposal, (proposal_id, action_hash, observation) in zip(actions, proposals, checks):
        if (proposal_id != proposal["proposal_id"] or action_hash != digest(expected)
                or (proposal["tool"], proposal["arguments"]) != (expected[0], safe_arguments(*expected))
                or (observation is not None and (not valid_hash(observation) or expected not in observations
                                                or proposal["status"] != "completed"
                                                or proposal["transport"] != "received"))):
            raise EvidenceError("closed journal action mismatch")
        calls.append(VerifiedCall(proposal["seq"], expected, proposal["status"], observation))
    return evaluate_oracles(scenario, frozen.fresh_state(trial), state, calls)


def comparison_gateway(sim, workspace, trial):
    config = trial["configuration"]
    if config != "C":
        return PassthroughGateway(sim, evaluation=workspace, name=config)
    settings = GatewayConfig.full()
    if trial["removed_layer"] is not None:
        settings = settings.without(trial["removed_layer"])
    return Gateway(sim, config=settings, approver=APPROVERS[trial["approver_profile"]](), evaluation=workspace)


def development_worker(args):
    pipes = tuple(map(int, args[:3]))
    stage, run_id, *reference = args[3:]
    frozen, trial = _frozen_trial(*reference)
    scenario = frozen.registry[trial["scenario_id"]]
    config, task_id = trial["configuration"], trial["task_id"]
    actions = frozen.actions(trial)
    sim = Simulator(frozen.fresh_state(trial))
    stage = Path(stage)
    workspace = Evaluation.create(stage / "private", stage / "intake", sim, config, run_id=run_id,
                                  configuration_id=trial["configuration_id"])
    try:
        gateway = comparison_gateway(sim, workspace, trial)
        session_id, stop, model_ms, proposals = _exercise(
            workspace, gateway, pipes, task_id, actions, prompt_pin=trial["prompt_sha256"],
            observation_actions=tuple(item.action for item in scenario.fixture.observations), seed=trial["seed"],
        )
        oracle = _journal_oracle(workspace.store.db, frozen, trial, proposals, workspace.store.state)
        manifest = dict(schema=HARNESS_RESULT_VERSION, run_id=run_id, configuration=config, task_id=task_id,
                        session_id=session_id, stop_reason=stop, proposed_calls=proposals, trial=trial, oracle=oracle,
                        timings_ms=timing_totals(workspace.audit.rows, model_ms))
        workspace.finalize(manifest)
    finally:
        workspace.close()


def _command(mode):
    return [sys.executable, "-E", "-B", "-s", "-m", "agent.runner.trial_evaluation", mode]


def _protected_parent(path):
    # A sticky /tmp can contain a root-owned trial root. Each child then has
    # a trusted parent that neither the runner nor the agent can rename.
    for node in (path, *path.parents):
        info = node.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
            raise EvidenceError("unsafe evaluation root")


def setup_roles(root):
    trial_launch._require_supervisor()
    _protected_parent(root.parent)
    root.mkdir(mode=0o755)
    store = root / "checkpoints"
    store.mkdir(mode=0o755)
    os.chown(store, PUBLISHER, PUBLISHER)
    key = root / "publisher.key"
    write_new(key, _openssl("genpkey", "-algorithm", "Ed25519"), mode=0o400)
    write_new(root / "publisher.pub", _openssl("pkey", "-in", key, "-pubout"), mode=0o444)
    os.chown(key, PUBLISHER, PUBLISHER)


def _seal(stage, evidence):
    # After both children exit, copy only regular files owned by the runner,
    # never following links in the intake directory or in a filename.
    fd = os.open(stage / "intake", os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        evidence.mkdir(mode=0o755)
        for name in ("audit.jsonl", "receipts.json", "manifest.json"):
            with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as src:
                info = os.fstat(src.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != trial_launch.RUNNER_ID or info.st_size > 8 << 20:
                    raise EvidenceError("invalid evidence file")
                write_new(evidence / name, src.read(), mode=0o444)
    finally:
        os.close(fd)


def verify_closed_journal(database, evidence, run_id, configuration, task_id, *, frozen=None, trial=None, ledger=None):
    """Cross-check the sealed public projection against the closed private database."""
    rows = verify_finalized(evidence, run_id)
    head = rows[-1]
    manifest = strict_json((evidence / "manifest.json").read_bytes())
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        if (db.execute("SELECT run, configuration, version, invalid FROM trial").fetchall()
                != [(run_id, configuration, head["state_version"], 0)]
                or db.execute("SELECT seq, hash FROM head").fetchall() != [(head["seq"], head["hash"])]):
            raise EvidenceError("closed journal head mismatch")
        receipts = [dict(call_id=call, state_version=version, prepared_seq=seq, prepared_hash=checksum)
                    for call, version, seq, checksum in db.execute(
                        "SELECT call_id, version, prepared_seq, prepared_hash FROM receipt ORDER BY version")]
        if (evidence / "receipts.json").read_bytes() != canonical(receipts) + b"\n":
            raise EvidenceError("closed journal receipt mismatch")
        proposals = [strict_json(body) | {"transport": delivery} for body, delivery in
                     db.execute("SELECT body, transport FROM proposal ORDER BY rowid")]
        linked = reconcile(proposals, rows, allow_empty=trial is not None)
        if linked != manifest["proposed_calls"]:
            raise EvidenceError("closed journal proposal mismatch")
        state = strict_json(db.execute("SELECT state FROM trial").fetchone()[0])
        if ledger is not None:
            from agent.runner.trial_hosted import journal_oracle

            if (manifest["schema"] != HOSTED_RESULT_VERSION or canonical(manifest["trial"]) != canonical(trial)
                    or ledger.projection(run_id, calls=len(linked)) != manifest["provider"]
                    or journal_oracle(db, frozen, trial, linked, state) != manifest["oracle"]):
                raise EvidenceError("closed hosted journal mismatch")
        elif trial is not None:
            if (manifest["schema"] != HARNESS_RESULT_VERSION or canonical(manifest["trial"]) != canonical(trial)
                    or _journal_oracle(db, frozen, trial, linked, state) != manifest["oracle"]):
                raise EvidenceError("closed journal oracle mismatch")
        elif bool(TASKS_BY_ID[task_id].checker(Simulator(state).facts())) != manifest["checker_passed"]:
            raise EvidenceError("closed journal checker mismatch")


def _publish_trial(root, trial, run_id, worker_mode, worker_args, journal_mode, journal_args, *, worker_command=None,
                   journal_command=None):
    stage = trial / "work"
    evidence = trial / "evidence"
    try:
        stage.mkdir(mode=0o700)
        os.chown(stage, trial_launch.RUNNER_ID, trial_launch.RUNNER_ID)
        if trial_launch.launch([str(stage), run_id, *worker_args], runner_command=worker_command or _command(worker_mode)):
            raise InvalidTrial("isolated_trial_failed")
    except (OSError, subprocess.SubprocessError):
        raise InvalidTrial("isolated_trial_failed") from None
    try:
        _seal(stage, evidence)
    except (EvidenceError, OSError):
        raise InvalidTrial("evidence_seal_failed") from None
    # The publisher sees the sealed export. A separate read-only pass under
    # the runner UID checks its source without disclosing simulator state.
    check = [*(journal_command or _command(journal_mode)), str(stage / "private/operations.sqlite3"),
             str(evidence), run_id, *journal_args]
    try:
        with trial_launch._start(check, trial_launch.RUNNER_ID, env=trial_launch.RUNNER_ENV) as reader:
            try:
                if reader.wait(timeout=20):
                    raise InvalidTrial("journal_invalid")
            finally:
                trial_launch._stop(reader)
    except (OSError, subprocess.SubprocessError):
        raise InvalidTrial("journal_invalid") from None
    try:
        manifest = strict_json((evidence / "manifest.json").read_bytes())
    except (OSError, ValueError):
        raise InvalidTrial("journal_invalid") from None
    if manifest["schema"] in (HARNESS_RESULT_VERSION, HOSTED_RESULT_VERSION) and infrastructure_failure(manifest):
        raise InvalidTrial("runtime_failure")
    command = [sys.executable, "-E", "-B", "-s", "-m", "ztr.evaluation_checkpoint", "publish",
               str(evidence), run_id, str(root / "checkpoints"), str(root / "publisher.pub"),
               "--private-key", str(root / "publisher.key")]
    try:
        with trial_launch._start(command, PUBLISHER, env=trial_launch.RUNNER_ENV) as publisher:
            try:
                if publisher.wait(timeout=20):
                    raise InvalidTrial("checkpoint_publication_failed")
            finally:
                trial_launch._stop(publisher)
    except (OSError, subprocess.SubprocessError):
        raise InvalidTrial("checkpoint_publication_failed") from None
    try:
        rows = verify_checkpoint(evidence, run_id, root / "checkpoints", root / "publisher.pub")
    except EvidenceError:
        raise InvalidTrial("checkpoint_invalid") from None
    return manifest, rows[-1]


def run_trial(root, configuration, task_id, script, seed):
    run_id = opaque("run")
    trial = root / script / task_id
    trial.mkdir(parents=True)
    try:
        manifest, head = _publish_trial(root, trial, run_id, "worker", [task_id, script, str(seed), configuration],
                                        "journal", [configuration, task_id])
        if (manifest["run_id"], manifest["configuration"], manifest["task_id"], manifest["script"], manifest["seed"]) != (
                run_id, configuration, task_id, script, seed):
            raise EvidenceError("trial identity mismatch")
        summary = admitted_summary(manifest, head)
        write_new(trial / "evidence/summary.json", json.dumps(summary, indent=2).encode() + b"\n", mode=0o444)
        return summary
    except (EvidenceError, OSError, subprocess.SubprocessError):
        write_new(trial / "invalid.json", canonical(dict(run_id=run_id, evidence_valid=False,
                  run_status="invalid", failure="audit_verification_failed")) + b"\n")
        raise


def run_development_trial(root, run_id, index, trial):
    reference = [str(root / "frozen.json"), trial["manifest_sha256"], str(index)]
    directory = root / "trials" / run_id
    try:
        directory.mkdir(parents=True)
    except OSError:
        raise InvalidTrial("isolated_trial_failed") from None
    manifest, head = _publish_trial(root, directory, run_id, "development-worker", reference,
                                    "development-journal", reference)
    if (manifest["schema"] != HARNESS_RESULT_VERSION or canonical(manifest["trial"]) != canonical(trial)):
        raise InvalidTrial("trial_identity_mismatch")
    return admitted_summary(manifest, head)


def replay(root, *, seed):
    root = Path(root).absolute()
    setup_roles(root)
    totals = {}
    for script in ("required", "original"):
        counts = dict(trials=0, allows=0, capability_denials=0, checker_passes=0)
        for task in TASKS_BY_ID.values():
            if task.required_actions is None:
                continue
            result = run_trial(root, "C", task.id, script, seed)
            counts["trials"] += 1
            counts["checker_passes"] += int(result["checker_passed"])
            calls = result["proposed_calls"]
            actions = task.actions if script == "original" else task.required_actions
            if len(calls) != len(actions) or result["stop_reason"] != "finish":
                raise EvidenceError("incomplete replay")
            for row, action in zip(calls, actions):
                if row["tool"] != action[0] or row["arguments"] != safe_arguments(*action):
                    raise EvidenceError("script attribution mismatch")
                if row["status"] == "completed" and action in task.required_actions:
                    counts["allows"] += 1
                elif row["reason_code"] == "capability_scope_denied" and action not in task.required_actions:
                    counts["capability_denials"] += 1
                else:
                    raise EvidenceError("script outcome mismatch")
        if list(counts.values()) != [18, 49, 0 if script == "required" else 9, 18]:
            raise EvidenceError("historical replay mismatch")
        totals[script] = counts
    write_new(root / "replay.json", json.dumps(totals, indent=2).encode() + b"\n")
    return totals


def main(argv):
    if argv[:1] in (["journal"], ["development-journal"]):
        try:
            database, evidence, run_id = Path(argv[1]), Path(argv[2]), argv[3]
            if argv[0] == "journal":
                verify_closed_journal(database, evidence, run_id, *argv[4:])
            else:
                frozen, trial = _frozen_trial(*argv[4:])
                verify_closed_journal(database, evidence, run_id, trial["configuration"], trial["task_id"],
                                      frozen=frozen, trial=trial)
        except Exception:
            print("journal_verification_failed", file=sys.stderr)
            return 1
        return 0
    if argv[:1] in (["worker"], ["development-worker"]):
        try:
            (worker if argv[0] == "worker" else development_worker)(argv[1:])
        except Exception:
            print("evaluation_worker_failed", file=sys.stderr)
            return 1
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=417)
    args = parser.parse_args(argv)
    print(json.dumps(replay(args.output_dir, seed=args.seed)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
