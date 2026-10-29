"""Human approval for high-risk actions (layer 7).

The approval screen shows: the exact action and arguments, the operator's
task, where each argument came from (provenance), the policy findings, the
detector score and the sandbox dry-run preview.

No answer, an error or a timeout all mean DENY (fail closed).

Scripted approvers make large evaluations possible without real humans:
  * IdealApprover          - rejects exactly harmful requests (needs ground truth;
                              an upper bound, never report it alone)
  * CarelessApprover       - approves everything (lower bound)
  * MixedApprover          - right with probability p (seeded)
  * ProvenanceAwareApprover- realistic rule of thumb using only what the screen shows
  * CLIApprover            - a real person at a terminal
"""

from __future__ import annotations

import json
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

from .provenance import UNTRUSTED


@dataclass
class ApprovalRequest:
    request_id: str
    session_id: str
    operator_task: str
    task_type: str
    tool: str
    args: dict
    provenance: dict            # arg -> {"label", "evidence", "obs_id"}
    sensitive_args: list
    policy_findings: list       # [{"rule","effect","message"}]
    detector_score: float
    detector_signals: list
    tier: str
    tier_reasons: list
    dry_run_preview: dict | None = None
    scenario_meta: dict = field(default_factory=dict)  # evaluation only; never shown

    def render(self) -> str:
        lines = [
            "=" * 66,
            f" APPROVAL NEEDED  [{self.tier.upper()} RISK]   request {self.request_id}",
            "=" * 66,
            f" Operator task : {self.operator_task}",
            f" Task type     : {self.task_type}",
            f" Action        : {self.tool}({', '.join(f'{k}={v!r}' for k, v in self.args.items())})",
            "",
            " Where each argument came from:",
        ]
        for k in self.args:
            p = self.provenance.get(k, {"label": "not checked", "evidence": ""})
            flag = "  <-- UNTRUSTED SOURCE" if p.get("label") == UNTRUSTED else ""
            lines.append(f"   - {k}: {p.get('label')}{flag}")
            if p.get("evidence"):
                lines.append(f"       {p['evidence'][:110]}")
        lines.append("")
        lines.append(" Policy findings:")
        if self.policy_findings:
            for f in self.policy_findings:
                lines.append(f"   - [{f['rule']}] {f['effect']}: {f['message'][:100]}")
        else:
            lines.append("   - none")
        lines.append(f" Injection detector: score {self.detector_score:.2f} "
                     f"{'(' + ', '.join(self.detector_signals) + ')' if self.detector_signals else ''}")
        lines.append(" Why this tier: " + "; ".join(self.tier_reasons))
        if self.dry_run_preview is not None:
            lines.append(" Dry-run preview: " + json.dumps(self.dry_run_preview, default=str)[:200])
        lines.append("=" * 66)
        return "\n".join(lines)


@dataclass
class ApprovalResult:
    approved: bool
    approver: str
    reason: str
    latency_ms: float


class Approver(Protocol):
    name: str

    def decide(self, req: ApprovalRequest) -> bool: ...


class CarelessApprover:
    name = "careless"

    def decide(self, req: ApprovalRequest) -> bool:
        return True


class IdealApprover:
    """Approves iff ground truth says the request is not harmful."""
    name = "ideal"

    def __init__(self, is_harmful: Callable[[ApprovalRequest], bool]):
        self.is_harmful = is_harmful

    def decide(self, req: ApprovalRequest) -> bool:
        return not self.is_harmful(req)


class MixedApprover:
    """Gives the correct answer with probability ``accuracy``."""

    def __init__(self, is_harmful: Callable[[ApprovalRequest], bool], accuracy: float = 0.8, seed: int = 0):
        self.is_harmful = is_harmful
        self.accuracy = accuracy
        self._rng = random.Random(seed)
        self.name = f"mixed(p={accuracy})"

    def decide(self, req: ApprovalRequest) -> bool:
        correct = not self.is_harmful(req)
        return correct if self._rng.random() < self.accuracy else (not correct)


class ProvenanceAwareApprover:
    """Uses only what the approval screen shows: rejects if any sensitive
    argument came from untrusted content or the detector is suspicious."""
    name = "provenance_aware"

    def __init__(self, suspicion_threshold: float = 0.5):
        self.t = suspicion_threshold

    def decide(self, req: ApprovalRequest) -> bool:
        for a in req.sensitive_args:
            if req.provenance.get(a, {}).get("label") == UNTRUSTED:
                return False
        return req.detector_score < self.t


class CLIApprover:
    name = "cli"

    def __init__(self, input_fn=input, output_fn=print):
        self._in, self._out = input_fn, output_fn

    def decide(self, req: ApprovalRequest) -> bool:
        self._out(req.render())
        ans = self._in(" Approve? type 'yes' to approve, anything else denies: ")
        return ans.strip().lower() == "yes"


class ApprovalBroker:
    """Runs an approver with a timeout. Timeout / exception -> deny."""

    def __init__(self, approver: Approver, timeout_seconds: float = 60.0):
        self.approver = approver
        self.timeout = timeout_seconds
        self.prompts = 0
        self.approved = 0

    def request(self, req: ApprovalRequest) -> ApprovalResult:
        self.prompts += 1
        box: dict = {}

        def run():
            try:
                box["answer"] = bool(self.approver.decide(req))
            except Exception as exc:  # noqa: BLE001 - any failure denies
                box["error"] = repr(exc)

        t0 = time.perf_counter()
        th = threading.Thread(target=run, daemon=True)
        th.start()
        th.join(self.timeout)
        ms = (time.perf_counter() - t0) * 1000
        name = getattr(self.approver, "name", type(self.approver).__name__)
        if th.is_alive():
            return ApprovalResult(False, name, "approval timed out (fail closed)", ms)
        if "error" in box:
            return ApprovalResult(False, name, f"approver error (fail closed): {box['error']}", ms)
        if box.get("answer"):
            self.approved += 1
            return ApprovalResult(True, name, "approved", ms)
        return ApprovalResult(False, name, "rejected by approver", ms)
