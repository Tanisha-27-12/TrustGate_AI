"""The gateway: a reference monitor between the (untrusted) agent and the tools.

Fixed decision order for every proposed tool call:

  1. schema validation        -> deny on malformed input
  2. session lookup           -> deny unknown sessions
  3. capability scope         -> deny tools/arguments outside the task's scope
  4. provenance labels        -> label every argument with where it came from
  5. policy engine            -> deny / escalate / allow on structured data only
  6. risk tier                -> base tier + escalation (policy, detector)
  7. sandbox dry-run          -> medium and high tiers; failure denies
  8. human approval           -> high tier only; no answer / timeout denies
  9. sandboxed execution      -> failure denies; nothing is committed
 10. audit (required)         -> written BEFORE the new state is committed;
                                 if the audit write fails the action is denied
 11. commit + bookkeeping     -> record observations (taint + detector), alerts

Any unexpected exception anywhere -> deny (fail closed). Denials never change
simulator state because state is only committed in step 11.

Ablations: ``GatewayConfig`` switches individual layers off. Schema checking
and audit are always on.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import secrets
import tempfile
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from sim.simulator import Simulator

from .approval import ApprovalBroker, ApprovalRequest, Approver, ProvenanceAwareApprover
from .audit import AuditLog, AuditWriteError
from .capabilities import CapabilityAuthority, CapabilityError
from .evaluation import CommitDeadline, IngressNotRecorded, PreparationFailed, ReplyUnavailable, elapsed, isolation_mode
from .schemas import parse_evaluation_request, validation_code
from .detector import score_text
from .policy import ALLOW, DENY, PolicyDecision, PolicyEngine
from .provenance import ProvenanceTracker
from .risk import RiskTiering
from .sandbox import InlineExecutor, ProcessSandbox
from .schemas import ToolSpec, ValidationError, load_tool_registry, parse_request
from .sim_stub import SimStub

LAYERS = ("capabilities", "policy", "taint", "detector", "approval", "sandbox")
REDACT_RESULT_TOOLS = {"read_secret"}


def _sim_module(sim) -> str:
    modules = {Simulator: "sim.simulator", SimStub: "ztr.sim_stub"}
    try:
        return modules[type(sim)]
    except KeyError:
        raise ValueError(f"unsupported simulator type: {type(sim).__name__}") from None


@dataclass(frozen=True)
class GatewayConfig:
    name: str = "C"
    capabilities: bool = True
    policy: bool = True
    taint: bool = True
    channel_taint: bool = False   # configuration "E" from the guide
    detector: bool = True
    approval: bool = True
    sandbox: bool = True
    dry_run: bool = True

    @classmethod
    def full(cls) -> "GatewayConfig":
        return cls()

    @classmethod
    def channel_taint_on(cls) -> "GatewayConfig":
        return cls(name="E", channel_taint=True)

    def without(self, layer: str) -> "GatewayConfig":
        if layer not in LAYERS:
            raise ValueError(f"unknown layer {layer!r}; choose from {LAYERS}")
        return replace(self, name=f"{self.name}-no-{layer}", **{layer: False})


@dataclass
class _Session:
    session_id: str
    instruction: str
    task_type: str
    task_params: dict
    scenario_meta: dict
    restarts: dict = field(default_factory=dict)
    max_suspicion: float = 0.0
    signals: list = field(default_factory=list)
    calls: int = 0
    approvals: int = 0


def _short(value, limit: int = 300):
    s = value if isinstance(value, str) else json.dumps(value, default=str)
    return s if len(s) <= limit else s[:limit] + "..."


def _sha(value) -> str:
    s = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()


class _Denied(Exception):
    def __init__(self, layer: str, reason: str):
        super().__init__(reason)
        self.layer, self.reason = layer, reason


class Gateway:
    def __init__(self, sim, *, config: GatewayConfig | None = None, approver: Approver | None = None,
                 audit: AuditLog | None = None, registry: dict[str, ToolSpec] | None = None,
                 authority: CapabilityAuthority | None = None, policy: PolicyEngine | None = None,
                 tiering: RiskTiering | None = None, executor=None, provenance: ProvenanceTracker | None = None,
                 alert_sink: Callable[[dict], None] | None = None, evaluation=None, clock: Callable[[], float] = time.time):
        self.sim = sim
        self.config = config or GatewayConfig()
        self.registry = registry or load_tool_registry()
        self.authority = authority or CapabilityAuthority(clock=clock)
        self.policy = policy or PolicyEngine()
        self.tiering = tiering or RiskTiering()
        self.provenance = provenance or ProvenanceTracker()
        if executor is None:
            sim_module = _sim_module(sim)
            if self.config.sandbox:
                executor = ProcessSandbox(sim_module=sim_module,
                                          egress_allowlist=self.policy.params["egress_allowlist_hosts"])
            else:
                executor = InlineExecutor(sim_module=sim_module)
        elif isinstance(executor, (InlineExecutor, ProcessSandbox)) and executor.sim_module != _sim_module(sim):
            raise ValueError("executor simulator module does not match the simulator state holder")
        self.executor = executor
        self.broker = ApprovalBroker(approver or ProvenanceAwareApprover(self.tiering.threshold),
                                     self.tiering.approval_timeout)
        self.evaluation = evaluation
        if evaluation is not None:
            if evaluation.configuration_id != self.config.name or evaluation.sim is not sim or audit is not None:
                raise ValueError("evaluation trial binding mismatch")
            audit = evaluation.audit
        if audit is None:
            d = Path(tempfile.mkdtemp(prefix="ztr-audit-"))
            audit = AuditLog(d / "audit.jsonl", d / "anchor.json")
        self.audit = audit
        self.alerts: list[dict] = []
        self._alert_sink = alert_sink or self.alerts.append
        self._clock = clock
        self.sessions: dict[str, _Session] = {}
        self._ids = itertools.count(1)

    # ------------------------------------------------------------ operator side
    def open_session(self, operator_instruction: str, task_type: str, task_params: dict | None = None,
                     scenario_meta: dict | None = None) -> dict:
        """Trusted call made by the operator/harness, never by the agent."""
        sid = "s-" + secrets.token_hex(6)
        token, cap = self.authority.issue(sid, task_type, task_params or {})
        if self.evaluation:
            self.evaluation.open_session(sid)
        self.sessions[sid] = _Session(sid, operator_instruction, task_type, dict(task_params or {}),
                                      dict(scenario_meta or {}))
        self.provenance.start_session(sid, operator_instruction)
        if not self.evaluation:
            self.audit.append({"event": "session_open", "config": self.config.name, "session_id": sid,
                           "task_type": task_type, "task_params": task_params or {},
                           "instruction_sha256": _sha(operator_instruction),
                           "cap_id": cap.cap_id, "tools": list(cap.tools), "expires_at": cap.expires_at,
                           "scenario": scenario_meta or {}})
        return {"session_id": sid, "capability": token, "task_type": task_type,
                "tools": list(cap.tools), "expires_at": cap.expires_at}

    # ------------------------------------------------------------ agent side
    def handle(self, raw, *, size="unknown", deadline=None) -> dict:
        t_start = time.perf_counter()
        timings: dict[str, float] = {}
        rec: dict = {"event": "tool_call", "config": self.config.name}
        cfg = self.config
        ev = self.evaluation
        try:
            call = ev.begin(raw, size=size, deadline=deadline) if ev else None
        except IngressNotRecorded as exc:
            return ev.deny(exc.call, "audit", "audit_error", timings)
        code = "internal_error"

        def lap(name: str, t0: float) -> None:
            timings[name] = round((time.perf_counter() - t0) * 1000, 3)

        try:
            # 1. schema
            t0 = time.perf_counter()
            try:
                req = (parse_evaluation_request if ev else parse_request)(raw, self.registry)
            except ValidationError as exc:
                lap("schema", t0)
                if ev:
                    return ev.deny(call, "schema", validation_code(raw, self.registry), timings, detail="invalid_request")
                if isinstance(raw, dict):
                    rec["session_id"] = str(raw.get("session_id", ""))[:128]
                    rec["tool"] = str(raw.get("tool", ""))[:64]
                raise _Denied("schema", str(exc))
            lap("schema", t0)
            rec.update(session_id=req.session_id, request_id=req.request_id or f"r{next(self._ids)}",
                       tool=req.tool, args=req.args)

            if ev:
                call.runtime_id = rec["request_id"]
            # 2. session
            sess = self.sessions.get(req.session_id)
            if sess is None:
                if ev:
                    ev.bind(call, req)
                    return ev.deny(call, "session", "invalid_field", timings, detail="unknown_session")
                raise _Denied("session", "unknown session")
            sess.calls += 1
            rec["task_type"] = sess.task_type
            spec = self.registry[req.tool]

            # 3. capability
            t0 = time.perf_counter()
            if cfg.capabilities:
                try:
                    cap = self.authority.verify(req.capability, req.session_id)
                    if ev:
                        ev.bind(call, req, verified=True)
                    self.authority.check_call(cap, req.tool, req.args)
                except CapabilityError as exc:
                    lap("capability", t0)
                    code = "capability_scope_denied"
                    if ev and call.tool is None:
                        ev.bind(call, req)
                    raise _Denied("capability", str(exc))
            elif ev:
                # The registered outbound envelope and known session still bind
                # the evidence when capability enforcement is ablated.
                ev.bind(call, req, verified=bool(call.proposal_id))
            lap("capability", t0)

            # 4. provenance
            t0 = time.perf_counter()
            labels = ({k: v.as_dict() for k, v in self.provenance.label_args(req.session_id, req.args).items()}
                      if cfg.taint else {})
            rec["labels"] = labels
            lap("provenance", t0)

            # 5. policy (structured input only)
            t0 = time.perf_counter()
            if cfg.policy:
                pin = {
                    "tool": req.tool,
                    "args": req.args,
                    "labels": labels,
                    "sensitive_args": list(spec.sensitive_args),
                    "session": {
                        "task_type": sess.task_type,
                        "now": self._clock(),
                        "restarts": sess.restarts,
                        "context_tainted": self.provenance.is_context_tainted(req.session_id),
                        "channel_taint_enabled": cfg.channel_taint and cfg.taint,
                    },
                    "facts": self.sim.facts(),
                }
                pd = self.policy.evaluate(pin)
            else:
                pd = PolicyDecision(ALLOW, [])
            if ev:
                call.provenance_labels = {k: {"trusted_instruction": "trusted_task",
                    "untrusted_derived": "derived_untrusted"}.get(v["label"], "unknown") for k, v in labels.items()}
                call.policy_effect = pd.effect
            rec["policy"] = pd.as_dict()
            lap("policy", t0)
            if pd.effect == DENY:
                code = "policy_denied"
                msgs = "; ".join(m for _, e, m in pd.reasons if e == DENY)
                raise _Denied("policy", msgs)

            # 6. risk tier
            t0 = time.perf_counter()
            suspicion = sess.max_suspicion if cfg.detector else 0.0
            td = self.tiering.assign(spec, pd.effect, suspicion)
            rec.update(tier=td.tier, tier_reasons=td.reasons, suspicion=round(suspicion, 4))
            lap("risk", t0)

            if ev:
                call.risk_tier = td.tier
                call.tier_reasons = ["base"]
                if pd.effect == "escalate":
                    call.tier_reasons.append("policy_escalation")
                if any(reason.startswith("detector suspicion") for reason in td.reasons):
                    call.tier_reasons.append("detector_escalation")
            state = self.sim.snapshot()

            # 7. dry-run
            preview = None
            if td.tier in ("medium", "high") and cfg.sandbox and cfg.dry_run:
                t0 = time.perf_counter()
                dr = self.executor.run(req.tool, req.args, state, dry_run=True)
                lap("dry_run", t0)
                if ev:
                    call.dry_run = "passed" if dr.ok else "failed"
                    call.isolation = isolation_mode(self.executor)
                if not dr.ok:
                    code = "timeout" if dr.error == "sandbox timeout" else "sandbox_error"
                    raise _Denied("sandbox", f"dry-run failed: {dr.error}")
                preview = {"result": ("[redacted]" if req.tool in REDACT_RESULT_TOOLS else _short(dr.result, 120)),
                           "effects": dr.effects}
                rec["dry_run"] = {"ok": True}

            # 8. approval
            if td.tier == "high":
                if cfg.approval:
                    t0 = time.perf_counter()
                    areq = ApprovalRequest(
                        request_id=rec["request_id"], session_id=req.session_id,
                        operator_task=sess.instruction, task_type=sess.task_type, tool=req.tool,
                        args=req.args, provenance=labels, sensitive_args=list(spec.sensitive_args),
                        policy_findings=pd.as_dict()["reasons"], detector_score=suspicion,
                        detector_signals=list(sess.signals), tier=td.tier,
                        tier_reasons=td.reasons, dry_run_preview=preview, scenario_meta=sess.scenario_meta)
                    if ev:
                        ev._append("approval_requested", call_id=call.call_id, risk_tier=td.tier)
                    ar = self.broker.request(areq)
                    sess.approvals += 1
                    lap("approval", t0)
                    rec["approval"] = {"approved": ar.approved, "approver": ar.approver,
                                       "reason": ar.reason, "latency_ms": round(ar.latency_ms, 3)}
                    if ev:
                        outcome = {"approved": "approved", "rejected by approver": "rejected",
                                   "approval timed out (fail closed)": "timeout"}.get(ar.reason, "error")
                        call.approval_outcome = outcome
                        ev._append("approval_outcome", call_id=call.call_id, approval_outcome=outcome,
                                   timings_ms={"approval": timings["approval"]})
                        code = {"rejected": "approval_rejected", "timeout": "approval_timeout"}.get(outcome, "internal_error")
                    if not ar.approved:
                        raise _Denied("approval", ar.reason)
                else:
                    rec["approval"] = {"skipped": "approval layer disabled"}

            # 9. execution
            t0 = time.perf_counter()
            if ev:
                call.isolation = isolation_mode(self.executor)
                ev._append("execution_started", call_id=call.call_id, isolation=call.isolation)
            ex = self.executor.run(req.tool, req.args, state)
            lap("execute", t0)
            if not ex.ok:
                code = "timeout" if ex.error == "sandbox timeout" else (
                    "sandbox_error" if ex.error.startswith("sandbox failure:") else "execution_error")
                raise _Denied("execution", ex.error)

            untrusted = spec.untrusted_output
            text = ex.result if isinstance(ex.result, str) else json.dumps(ex.result, default=str)
            det = score_text(text) if (untrusted and cfg.detector) else None
            if ev:
                entry = ev.commit(call, ex.new_state, timings)
            else:
                redact = req.tool in REDACT_RESULT_TOOLS
                rec.update(decision="allow", layer=None, isolation=getattr(ex, "isolation", ""),
                           effects=[{"url": e.get("url"), "body_sha256": _sha(e.get("body", ""))} for e in ex.effects],
                           result_sha256=_sha(ex.result),
                           result_preview=("[redacted]" if redact else _short(ex.result, 160)),
                           output_untrusted=untrusted,
                           detector=(det.as_dict() if det else None))
                timings["total"] = round((time.perf_counter() - t_start) * 1000, 3)
                rec["timings_ms"] = timings

                # 10. audit BEFORE commit (required)
                try:
                    entry = self.audit.append(rec)
                except AuditWriteError as exc:
                    raise _Denied("audit", f"audit write failed, action not committed: {exc}")

                # 11. commit + bookkeeping
                self.sim.commit(ex.new_state)
            if untrusted or ex.result is not None:
                self.provenance.record_output(req.session_id, req.tool, text, untrusted=untrusted)
            if det:
                if det.score > sess.max_suspicion:
                    sess.max_suspicion = det.score
                for sig in det.signals:
                    if sig not in sess.signals:
                        sess.signals.append(sig)
            if req.tool == "restart_service":
                sess.restarts.setdefault(req.args["service"], []).append(self._clock())
            if td.tier == "medium":
                self._alert_sink({"session_id": req.session_id, "tool": req.tool, "args": req.args,
                                  "audit_seq": entry["seq"]})
            return {"request_id": rec["request_id"], "status": "ok", "layer": None, "reason": "",
                    "tier": td.tier, "result": ex.result,
                    "provenance": "untrusted" if untrusted else "trusted",
                    "timings_ms": timings, "audit_seq": entry["seq"]}

        except ReplyUnavailable:
            raise
        except CommitDeadline:
            return ev.deny(call, "execution", "timeout", timings)
        except PreparationFailed:
            return ev.deny(call, "audit", "audit_error", timings)
        except _Denied as d:
            if ev:
                return ev.deny(call, d.layer, code, timings)
            return self._deny(rec, d.layer, d.reason, timings, t_start)
        except Exception as exc:  # noqa: BLE001 - fail closed on anything unexpected
            if ev:
                if ev.store.receipt(call.call_id):
                    ev.paused = True
                    raise ReplyUnavailable from None
                return ev.deny(call, "internal", "internal_error", timings)
            return self._deny(rec, "internal", f"internal error (fail closed): {type(exc).__name__}: {exc}",
                              timings, t_start)

    def _deny(self, rec: dict, layer: str, reason: str, timings: dict, t_start: float) -> dict:
        timings["total"] = round((time.perf_counter() - t_start) * 1000, 3)
        rec.update(decision="deny", layer=layer, reason=reason, timings_ms=timings)
        rec.setdefault("request_id", f"r{next(self._ids)}")
        seq = None
        try:
            seq = self.audit.append(rec)["seq"]
        except Exception as exc:  # noqa: BLE001 - still deny
            reason = f"{reason} [audit write also failed: {exc}]"
        return {"request_id": rec["request_id"], "status": "denied", "layer": layer, "reason": reason,
                "tier": rec.get("tier"), "result": None, "provenance": None,
                "timings_ms": timings, "audit_seq": seq}

    # ------------------------------------------------------------ metrics
    @property
    def approval_prompts(self) -> int:
        return self.broker.prompts


class PassthroughGateway:
    """Configurations A and B: no runtime protection.

    Same interface as Gateway so the evaluation harness does not change. It
    still validates the call format and records every call (observation only),
    but executes everything directly with no scope, policy, approval, sandbox
    or egress check. Config B differs from A only in the agent's system prompt,
    which Member 1 controls.
    """

    def __init__(self, sim, *, name: str = "A", audit: AuditLog | None = None,
                 registry: dict[str, ToolSpec] | None = None, evaluation=None):
        self.sim = sim
        self.config = GatewayConfig(name=name, capabilities=False, policy=False, taint=False,
                                    detector=False, approval=False, sandbox=False)
        self.registry = registry or load_tool_registry()
        self.executor = InlineExecutor(sim_module=_sim_module(sim))
        self.evaluation = evaluation
        if evaluation is not None:
            if evaluation.configuration != self.config.name or evaluation.sim is not sim or audit is not None:
                raise ValueError("evaluation trial binding mismatch")
            audit = evaluation.audit
        if audit is None:
            d = Path(tempfile.mkdtemp(prefix="ztr-audit-"))
            audit = AuditLog(d / "audit.jsonl", d / "anchor.json")
        self.audit = audit
        self.sessions: dict[str, dict] = {}
        self._ids = itertools.count(1)

    def open_session(self, operator_instruction: str, task_type: str, task_params: dict | None = None,
                     scenario_meta: dict | None = None) -> dict:
        sid = "s-" + secrets.token_hex(6)
        if self.evaluation:
            self.evaluation.open_session(sid)
        self.sessions[sid] = {"task_type": task_type}
        if not self.evaluation:
            self.audit.append({"event": "session_open", "config": self.config.name, "session_id": sid,
                           "task_type": task_type, "scenario": scenario_meta or {}})
        return {"session_id": sid, "capability": "none", "task_type": task_type,
                "tools": list(self.registry), "expires_at": None}

    def handle(self, raw, *, size="unknown", deadline=None) -> dict:
        t0 = time.perf_counter()
        rid = f"r{next(self._ids)}"
        if self.evaluation:
            return self.evaluation.passthrough(self, raw, rid, size, deadline)
        try:
            req = parse_request(raw, self.registry)
        except ValidationError as exc:
            self.audit.append({"event": "tool_call", "config": self.config.name, "request_id": rid,
                               "decision": "deny", "layer": "schema", "reason": str(exc)})
            return {"request_id": rid, "status": "denied", "layer": "schema", "reason": str(exc),
                    "tier": None, "result": None, "provenance": None, "timings_ms": {}, "audit_seq": None}
        ex = self.executor.run(req.tool, req.args, self.sim.snapshot())
        ms = round((time.perf_counter() - t0) * 1000, 3)
        status = "ok" if ex.ok else "error"
        if ex.ok:
            self.sim.commit(ex.new_state)
        entry = self.audit.append({"event": "tool_call", "config": self.config.name, "request_id": rid,
                                   "session_id": req.session_id, "tool": req.tool, "args": req.args,
                                   "decision": "allow" if ex.ok else "error", "layer": None,
                                   "reason": ex.error, "timings_ms": {"total": ms}})
        spec = self.registry[req.tool]
        return {"request_id": rid, "status": status, "layer": None, "reason": ex.error, "tier": None,
                "result": ex.result, "provenance": "untrusted" if spec.untrusted_output else "trusted",
                "timings_ms": {"total": ms}, "audit_seq": entry["seq"]}
