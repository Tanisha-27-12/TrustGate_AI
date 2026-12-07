"""Gateway coordination for one synthetic evaluation trial."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from .evaluation_audit import (
    AuditDamage, CALL_FIELDS, DECISION_FIELDS, EvidenceError, EvaluationAudit, REGISTRY, RESULT_SOURCES, canonical, digest, opaque,
    read_chain, safe_arguments, utc_now, valid_id, write_new,
)
from .evaluation_store import CommitDeadline, OperationStore
from .schemas import ValidationError, parse_evaluation_request

REASONS = {
    "invalid_field": "Invalid tool request.",
    "unknown_field": "Unrecognized tool request field.",
    "unknown_tool": "Unrecognized tool.",
    "capability_scope_denied": "Capability did not authorize the call.",
    "policy_denied": "Policy rejected the call.",
    "unknown_provenance": "Policy rejected the argument provenance.",
    "approval_rejected": "Approval was rejected.",
    "approval_timeout": "Approval timed out.",
    "sandbox_error": "Sandbox checks failed.",
    "execution_error": "Tool execution failed.",
    "timeout": "The server deadline expired.",
    "audit_error": "Audit preparation failed.",
    "internal_error": "The gateway could not complete the call.",
    "interrupted_before_commit": "The call was interrupted before commit.",
}
WIRE_LAYERS = {
    "schema": "gateway_validation", "session": "gateway_validation", "capability": "capability_scope",
    "policy": "policy_engine", "approval": "human_approval", "sandbox": "sandbox",
    "execution": "sandbox", "audit": "audit_log", "internal": None,
}


class ReplyUnavailable(ConnectionError):
    """The transport cannot report a reliable outcome."""


class IngressNotRecorded(Exception):
    def __init__(self, call):
        self.call = call


class PreparationFailed(Exception):
    """Evidence was unavailable before any state commit."""


@dataclass
class Call:
    call_id: str
    pre_version: int
    deadline: float
    runtime_id: str
    configuration: str
    session_id: str | None = None
    proposal_id: str | None = None
    tool: str | None = None
    arguments: dict | None = None
    risk_tier: str | None = None
    policy_effect: str | None = None
    approval_outcome: str = "not_requested"
    isolation: str | None = None
    provenance_labels: dict | None = None
    tier_reasons: list = field(default_factory=list)
    dry_run: str | None = None
    started: float = field(default_factory=time.perf_counter)

    def refs(self):
        return dict(call_id=self.call_id, session_id=self.session_id, proposal_id=self.proposal_id,
                    tool=self.tool, arguments=self.arguments)

    def evidence(self, timings):
        return self.refs() | dict(
            risk_tier=self.risk_tier, policy_effect=self.policy_effect,
            approval_outcome=self.approval_outcome, isolation=self.isolation,
            provenance_labels=self.provenance_labels, tier_reasons=self.tier_reasons,
            dry_run=self.dry_run, timings_ms=timings.copy(),
        )


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 3)


def isolation_mode(executor):
    value = getattr(executor, "isolation", "")
    for prefix, name in (("none", "inline"), ("process+netns", "process+netns"),
                         ("process+", "process"), ("docker(", "docker")):
        if value.startswith(prefix):
            return name
    return None


class Evaluation:
    def __init__(self, private, evidence, sim, run_id, configuration, *, resume, configuration_id=None):
        if not valid_id(run_id, "run") or configuration not in ("A", "B", "C"):
            raise EvidenceError("invalid evaluation identity")
        self.private = Path(private).resolve()
        self.run_id = run_id
        self.configuration = configuration
        self.configuration_id = configuration if configuration_id is None else configuration_id
        self.sim = sim
        self.store = OperationStore(self.private, run_id, configuration,
                                    initial_state=None if resume else sim.snapshot())
        try:
            self.audit = EvaluationAudit(Path(evidence) / "audit.jsonl", run_id, configuration, resume=resume)
            if resume:
                self.store.verify_head(self.audit.rows)
                self.sim.commit(self.store.state)
        except BaseException:
            self.store.close()
            raise
        self.paused = False
        self.sessions = {}
        self.pending = {}

    @classmethod
    def create(cls, private, evidence, sim, configuration, *, run_id=None, configuration_id=None):
        private.mkdir(mode=0o700)
        evidence.mkdir(mode=0o750, exist_ok=True)
        return cls(private, evidence, sim, run_id or opaque("run"), configuration, resume=False,
                   configuration_id=configuration_id)

    @classmethod
    def resume(cls, private, evidence, sim, run_id, configuration):
        return cls(private, evidence, sim, run_id, configuration, resume=True)

    def close(self):
        self.store.close()

    def _append(self, event, **fields):
        try:
            row = self.audit.append(event, **fields)
            self.store.pin(row)
            return row
        except sqlite3.Error:
            self.paused = True
            raise ReplyUnavailable from None
        except (OSError, EvidenceError) as error:
            if isinstance(error, AuditDamage) or self.audit.path.stat().st_size != self.audit.size:
                self.store.invalidate()
            raise

    def open_session(self, wire_session):
        session_id = opaque("ses")
        self._append("session_open", session_id=session_id)
        self.sessions[wire_session] = session_id

    def register(self, raw, *, record_action=False):
        """Reserve a trusted runner proposal before its one HTTP submission."""
        proposal_id = opaque("req")
        outbound = raw | {"request_id": proposal_id}
        try:
            req = parse_evaluation_request(outbound, REGISTRY)
        except ValidationError:
            tool, arguments = None, None
        else:
            tool, arguments = req.tool, safe_arguments(req.tool, req.args)
        self.store.register(dict(proposal_id=proposal_id, session_id=self.sessions.get(raw.get("session_id")),
                                 timestamp=utc_now(), tool=tool, arguments=arguments),
                            action_hash=digest((raw["tool"], raw["args"])) if record_action else None)
        self.pending[proposal_id] = outbound
        return outbound

    def begin(self, raw=None, *, size="unknown", detail=None, deadline=None):
        if self.paused or self.store.invalid:
            raise ReplyUnavailable
        call_id = opaque("call")
        call = Call(call_id, self.store.version, deadline if deadline is not None else time.monotonic() + 90,
                    call_id, self.configuration)
        if self.configuration != "C":
            call.approval_outcome = "not_applicable"
        try:
            self._append("request_received", call_id=call_id, size=size, validation_detail=detail)
        except (OSError, EvidenceError):
            self.store.invalidate()
            raise IngressNotRecorded(call) from None
        if isinstance(raw, dict):
            label = raw.get("request_id")
            if isinstance(label, str) and self.pending.get(label) == raw:
                call.proposal_id = label
                if self.configuration != "C":
                    call.session_id = self.sessions.get(raw.get("session_id"))
                self.pending.pop(label)
                call.runtime_id = label if self.configuration == "C" else call_id
        return call

    def bind(self, call, req, *, verified=False):
        call.tool, call.arguments = req.tool, safe_arguments(req.tool, req.args)
        if verified:
            call.session_id = self.sessions.get(req.session_id)
        self._append("proposal_bound", **call.refs())

    def deny(self, call, layer, code, timings, *, detail=None, status="denied"):
        timings["total"] = elapsed(call.started)
        fields = call.evidence(timings) | dict(
            status="failed" if status == "error" else status, deciding_layer=WIRE_LAYERS[layer] if self.configuration == "C" else "not_applicable",
            reason_code=code, validation_detail=detail, commit_state="not_committed", state_version=None,
            result_provenance=None, recovered=False,
        )
        seq = None
        try:
            if not self.store.invalid:
                seq = self._append("terminal", **fields)["seq"]
        except (OSError, EvidenceError):
            self.store.invalidate()
        return self.reply(call, status, layer if self.configuration == "C" or layer == "schema" else None,
                          REASONS[code], timings, seq)

    def reject_ingress(self, size, detail):
        try:
            call = self.begin(size=size, detail=detail)
        except IngressNotRecorded:
            return
        self.deny(call, "schema", "invalid_field", {}, detail=detail)

    @staticmethod
    def reply(call, status, layer, reason, timings, seq, result=None, provenance=None):
        return dict(request_id=call.runtime_id, status=status, layer=layer, reason=reason,
                    tier=call.risk_tier, result=result, provenance=provenance, timings_ms=timings, audit_seq=seq)

    def commit(self, call, candidate, timings):
        t0 = time.perf_counter()
        try:
            prepared = self._append("prepared", **call.evidence(timings), pre_version=call.pre_version)
        except (OSError, EvidenceError):
            raise PreparationFailed from None
        timings["audit"] = elapsed(t0)
        outcome = call.evidence(timings) | dict(
            status="completed", deciding_layer=None if self.configuration == "C" else "not_applicable",
            reason_code="completed", validation_detail=None, commit_state="committed",
            state_version=call.pre_version + 1, result_provenance=RESULT_SOURCES.get(call.tool, "simulator_state"),
        )
        t0 = time.perf_counter()
        try:
            self.store.commit(call, prepared, candidate, outcome)
        except CommitDeadline:
            raise
        except (OSError, ValueError, sqlite3.Error):
            try:
                if self.store.receipt(call.call_id) is None:
                    raise PreparationFailed from None
            except sqlite3.Error:
                self.paused = True
                raise ReplyUnavailable from None
            self.paused = True
            self.sim.commit(self.store.state)
            raise ReplyUnavailable from None
        try:
            timings["commit"] = elapsed(t0)
            self.sim.commit(candidate)
            timings["total"] = elapsed(call.started)
            return self._append("terminal", **(outcome | {"timings_ms": timings}), recovered=False)
        except Exception:
            self.paused = True
            raise ReplyUnavailable from None

    def recover(self):
        if self.store.invalid:
            raise EvidenceError("trial audit is quarantined")
        rows = read_chain(self.audit.path, self.run_id)
        self.store.verify_head(rows)
        if rows != self.audit.rows:
            self.store.invalidate()
            raise EvidenceError("trial audit changed")
        prepared = {row["call_id"]: row for row in rows if row["event"] == "prepared"}
        terminals = {row["call_id"]: row for row in rows if row["event"] == "terminal"}
        receipts = self.store.receipts()
        for receipt, outcome in receipts:
            key = receipt["call_id"]
            row = prepared.get(key)
            if row is None or (row["seq"], row["hash"], row["pre_version"] + 1) != (
                    receipt["prepared_seq"], receipt["prepared_hash"], receipt["state_version"]):
                raise EvidenceError("unreconciled commit receipt")
            if key not in terminals:
                self._append("terminal", **outcome, recovered=True)
        committed = {receipt["call_id"] for receipt, _ in receipts}
        for key in prepared.keys() - terminals.keys() - committed:
            row = prepared[key]
            fields = {k: v for k, v in row.items() if k in CALL_FIELDS | DECISION_FIELDS}
            self._append(
                "terminal", **fields, status="denied", commit_state="not_committed", state_version=None,
                deciding_layer="audit_log" if self.configuration == "C" else "not_applicable",
                reason_code="interrupted_before_commit", result_provenance=None, validation_detail=None,
                recovered=True,
            )
        self.sim.commit(self.store.state)

    def finalize(self, manifest=None):
        from .evaluation_checkpoint import check_manifest, verify_finalized

        self.recover()
        if manifest is not None:
            check_manifest(manifest, self.audit.rows)
        receipts = [receipt for receipt, _ in self.store.receipts()]
        evidence_dir = self.audit.path.parent
        receipt_path = evidence_dir / "receipts.json"
        if not self.audit.rows or self.audit.rows[-1]["event"] != "finalized":
            if receipt_path.exists():
                if receipt_path.read_bytes() != canonical(receipts) + b"\n":
                    raise EvidenceError("receipt export changed")
            else:
                write_new(receipt_path, canonical(receipts) + b"\n")
            if manifest is not None:
                manifest_path = evidence_dir / "manifest.json"
                if manifest_path.exists():
                    if manifest_path.read_bytes() != canonical(manifest) + b"\n":
                        raise EvidenceError("trial manifest changed")
                else:
                    write_new(manifest_path, canonical(manifest) + b"\n")
            self._append("finalized", state_version=self.store.version, receipt_hash=digest(receipts),
                         manifest_hash=digest(manifest) if manifest is not None else None)
        return verify_finalized(evidence_dir, self.run_id)

    def passthrough(self, gateway, raw, rid, size, deadline):
        from .schemas import validation_code

        try:
            call = self.begin(raw, size=size, deadline=deadline)
        except IngressNotRecorded as exc:
            return self.deny(exc.call, "audit", "audit_error", {})
        call.runtime_id = rid
        start = time.perf_counter()
        try:
            req = parse_evaluation_request(raw, gateway.registry)
        except ValidationError:
            return self.deny(call, "schema", validation_code(raw, gateway.registry),
                             {"schema": elapsed(start)}, detail="invalid_request")
        timings = {"schema": elapsed(start)}
        self.bind(call, req, verified=bool(call.proposal_id))
        call.isolation = "inline"
        self._append("execution_started", call_id=call.call_id, isolation="inline")
        start = time.perf_counter()
        try:
            result = gateway.executor.run(req.tool, req.args, self.sim.snapshot())
        except Exception:
            return self.deny(call, "execution", "internal_error", timings, status="error")
        timings["execute"] = elapsed(start)
        if not result.ok:
            return self.deny(call, "execution", "execution_error", timings, status="error")
        try:
            row = self.commit(call, result.new_state, timings)
        except PreparationFailed:
            return self.deny(call, "audit", "audit_error", timings)
        except CommitDeadline:
            return self.deny(call, "execution", "timeout", timings)
        provenance = "untrusted" if gateway.registry[req.tool].untrusted_output else "trusted"
        return self.reply(call, "ok", None, "", timings, row["seq"], result.result, provenance)
