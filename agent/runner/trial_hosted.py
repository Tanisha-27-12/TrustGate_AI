"""Hosted proposals through the isolated runner and signed evaluation audit."""

import os
from pathlib import Path
import stat
import sys
import time

from agent.baseline_agent import ProposalError, parse_action
from agent.llm_backends.hosted_model import (
    GEMINI_URL, OPENROUTER_URL, FallbackBackend, GeminiBackend, OpenRouterBackend, ProviderError,
)
from agent.runner import provider_https, trial_evaluation, trial_launch, trial_live
from agent.runner.task_session import resolve_task_session
from agent.runner.trial_budget import ProviderLedger
from eval.harness.development import VerifiedCall, evaluate_oracles
from eval.harness.hosted_manifest import load_hosted
from sim.simulator import Simulator
from ztr.evaluation import Evaluation
from ztr.evaluation_audit import EvidenceError, canonical, digest, safe_arguments, valid_hash
from ztr.evaluation_checkpoint import admitted_summary
from ztr.evaluation_result import timing_totals
from ztr.hosted_evidence import HOSTED_RESULT_VERSION


def budget_ledger(root):
    return ProviderLedger(root / "private" / "provider.sqlite3")


def _credential_directory(path):
    directory = trial_live._private_directory(path)
    if not os.statvfs(directory).f_flag & os.ST_RDONLY:
        raise EvidenceError("credential mount must be read-only")
    return directory


def _check_credentials(path):
    trial_launch._verify_identity("self", trial_launch.RUNNER_ID)
    trial_launch._readonly_source()
    directory = _credential_directory(path)
    for name in ("gemini", "openrouter"):
        info = (directory / name).lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != trial_launch.RUNNER_ID
                or info.st_mode & 0o077 or not 0 < info.st_size <= trial_live.MAX_KEY_BYTES + 1):
            raise EvidenceError("invalid private credential file")


def _frozen_trial(root, pin, index):
    manifest = root / "frozen.json"
    public = load_hosted(manifest, pin)
    owner_pin = public.document["approval_sha256"]
    frozen = load_hosted(manifest, pin, private_inputs=root / "private-inputs.json",
                         image_id=public.document["plan"]["runtime"]["image_id"],
                         approval=root / "owner-approval.json" if owner_pin else None, approval_sha256=owner_pin)
    trials = frozen.trials
    if not 0 <= int(index) < len(trials):
        raise EvidenceError("invalid hosted trial index")
    return frozen, trials[int(index)]


def journal_oracle(db, frozen, trial, proposals, final_state):
    """Evaluate the reviewed effects and observations using the actual proposal digests."""
    initial = frozen.fresh_state(trial)
    if db.execute("SELECT initial_hash FROM trial").fetchall() != [(digest(initial),)]:
        raise EvidenceError("closed hosted journal initial state mismatch")
    checks = db.execute("SELECT id, action_hash, observation_hash FROM proposal ORDER BY rowid").fetchall()
    if len(checks) != len(proposals):
        raise EvidenceError("closed hosted journal proposal count mismatch")
    scenario = frozen.registry[trial["scenario_id"]]
    reads = [item.action for item in scenario.fixture.observations]
    intended = {digest(action): action for action in (*reads, scenario.fixture.mutation)}
    calls = []
    for proposal, (proposal_id, action_hash, observation) in zip(proposals, checks):
        action = intended.get(action_hash)
        if (proposal_id != proposal["proposal_id"] or not valid_hash(action_hash)
                or (action is not None and (proposal["tool"], proposal["arguments"]) != (action[0], safe_arguments(*action)))
                or (observation is not None and (not valid_hash(observation) or action not in reads
                                                or proposal["status"] != "completed" or proposal["transport"] != "received"))):
            raise EvidenceError("closed hosted journal proposal mismatch")
        calls.append(VerifiedCall(proposal["seq"], action, proposal["status"], observation))
    return evaluate_oracles(scenario, initial, final_state, calls)


class HostedProposals:
    def __init__(self, ledger, run_id, plan, trial, keys, sender):
        self.ledger, self.run_id, self.plan = ledger, run_id, plan
        self.seed, self.sender = trial["seed"], sender
        self.settings = plan["provider"]
        self.turn = 0
        self.actions = []
        self.reserved_provider = None
        self.budget_blocked = False
        common = dict(sender=self.send, temperature=self.settings["temperature"], seed=self.seed,
                      max_output_tokens=self.settings["max_output_tokens"],
                      timeout_seconds=self.settings["turn_timeout_seconds"], on_attempt=self.record)
        models = self.settings["models"]
        if any(key in model for key in keys.values() for model in models.values()):
            raise ProviderError("configuration_error")
        self.gemini = GeminiBackend(model=models["gemini"], api_key=keys["gemini"], **common)
        self.openrouter = OpenRouterBackend(model=models["openrouter"], api_key=keys["openrouter"], **common)

    def send(self, method, url, *, headers, json_body, deadline):
        provider = {GEMINI_URL: "gemini", OPENROUTER_URL: "openrouter"}[url]
        size = len(provider_https._request_bytes(json_body))
        if not self.ledger.reserve(self.run_id, self.plan, provider, size, self.turn, self.seed):
            self.budget_blocked = True
            raise ProviderError("budget_exhausted")
        self.reserved_provider = provider
        return self.sender(method, url, headers=headers, json_body=json_body, deadline=deadline)

    def record(self, attempt):
        # The adapter captures sender exceptions. A blocked send consumed no request.
        if self.budget_blocked:
            raise ProviderError("budget_exhausted")
        if attempt.provider != self.reserved_provider:
            raise EvidenceError("provider attempt has no durable reservation")
        self.ledger.complete(self.run_id, self.turn, attempt)
        self.reserved_provider = None

    def propose(self, messages, remaining):
        self.turn += 1
        seconds = min(remaining, self.settings["turn_timeout_seconds"])
        if seconds <= 0:
            raise TimeoutError("hosted trial deadline")
        if self.settings["fallback"] == "eligible":
            backend = FallbackBackend(self.gemini, self.openrouter, timeout_seconds=seconds)
            text = backend.propose(messages)
        else:
            text = self.gemini._attempt(messages, time.monotonic() + seconds, time.monotonic)
        try:
            proposal = parse_action(text)
        except ProposalError:
            return text
        if proposal.tool is not None:
            # RegisteredTransport consumes these in order and checks the agent's actual request.
            self.actions.append((proposal.tool, proposal.arguments))
        return text


def worker(args, *, mock_sender=None, mock_keys=None):
    pipes = tuple(map(int, args[:3]))
    stage, run_id, root, pin, index, credentials = args[3:]
    stage, root = Path(stage), Path(root)
    with trial_launch.TrialChannel.from_supervisor(*pipes) as channel:
        frozen, trial = _frozen_trial(root, pin, index)
        plan = frozen.document["plan"]
        if plan["mode"] == "mocked":
            if mock_sender is None or mock_keys is None or credentials:
                raise EvidenceError("mocked acceptance requires an offline sender")
            sender, keys = mock_sender(trial), mock_keys
        else:
            if mock_sender is not None or mock_keys is not None or not credentials:
                raise EvidenceError("live acceptance requires private credential injection")
            directory = _credential_directory(Path(credentials))
            keys = {provider: trial_live._read_key(directory, provider) for provider in plan["provider"]["models"]}
            sender = provider_https.send_https
        config, task_id = trial["configuration"], trial["task_id"]
        sim = Simulator(frozen.fresh_state(trial))
        prompt = frozen.prompt(trial)
        fixture = frozen.registry[trial["scenario_id"]].fixture
        ledger = budget_ledger(root)
        proposer = HostedProposals(ledger, run_id, plan, trial, keys, sender)
        workspace = Evaluation.create(stage / "private", stage / "intake", sim, config, run_id=run_id,
                                      configuration_id=trial["configuration_id"])
        try:
            gateway = trial_evaluation.comparison_gateway(sim, workspace, trial)
            session, stop, calls = trial_evaluation.run_signed_agent(
                workspace, gateway, channel, resolve_task_session(task_id), prompt, plan["provider"]["step_limit"],
                proposer.propose, proposer.actions, observation_actions=tuple(item.action for item in fixture.observations),
                private=tuple(keys.values()), allow_empty=True,
            )
            provider = ledger.projection(run_id, calls=len(calls))
            if provider["budget_block"] is not None:
                raise trial_evaluation.InvalidTrial("budget_exhausted")
            provider_ms = round(sum(attempt["elapsed_ms"] for attempt in provider["attempts"]), 3)
            oracle = journal_oracle(workspace.store.db, frozen, trial, calls, workspace.store.state)
            workspace.finalize(dict(schema=HOSTED_RESULT_VERSION, run_id=run_id, configuration=config, task_id=task_id,
                                    session_id=session, stop_reason=stop, proposed_calls=calls, trial=trial, oracle=oracle,
                                    provider=provider, timings_ms=timing_totals(workspace.audit.rows, provider_ms)))
        finally:
            workspace.close()


def _command(mode):
    return [sys.executable, "-E", "-B", "-s", "-m", "agent.runner.trial_hosted", mode]


def _worker_command():
    return _command("worker")


def run_hosted_trial(root, run_id, index, trial, credentials):
    directory = root / "trials" / run_id
    try:
        directory.mkdir(parents=True)
    except OSError:
        raise trial_evaluation.InvalidTrial("isolated_trial_failed") from None
    reference = [str(root), trial["manifest_sha256"], str(index)]
    manifest, head = trial_evaluation._publish_trial(
        root, directory, run_id, "worker", [*reference, str(credentials) if credentials else ""], "journal", reference,
        worker_command=_worker_command(), journal_command=_command("journal"),
    )
    if manifest["schema"] != HOSTED_RESULT_VERSION or canonical(manifest["trial"]) != canonical(trial):
        raise trial_evaluation.InvalidTrial("trial_identity_mismatch")
    return admitted_summary(manifest, head)


def main(argv):
    try:
        if argv[0] == "worker":
            worker(argv[1:])
        elif argv[0] == "check-credentials":
            _check_credentials(Path(argv[1]))
        elif argv[0] == "journal":
            db, evidence, run_id, root, pin, index = argv[1:]
            root = Path(root)
            frozen, trial = _frozen_trial(root, pin, index)
            trial_evaluation.verify_closed_journal(Path(db), Path(evidence), run_id, trial["configuration"],
                trial["task_id"], frozen=frozen, trial=trial, ledger=budget_ledger(root))
        else:
            raise EvidenceError("invalid hosted trial operation")
    except Exception:
        print("hosted_trial_failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
