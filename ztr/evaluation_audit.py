"""Strict, redacted JSONL format for candidate evaluation evidence."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .audit import GENESIS
from .schemas import load_tool_registry, strict_json

FORMAT = "ztr-evaluation-audit-v1"
RECORD_VERSION = "ztr-evaluation-result-v1"
REDACTED = "[redacted]"
REGISTRY = load_tool_registry()
STAGES = ("schema", "session", "capability", "provenance", "policy", "risk", "dry_run",
          "approval", "execute", "audit", "commit", "total")
LAYERS = {"gateway_validation", "capability_scope", "policy_engine", "human_approval",
          "sandbox", "audit_log", "not_applicable", None}
REASONS = {"invalid_field", "unknown_field", "unknown_tool", "capability_scope_denied",
           "policy_denied", "unknown_provenance", "approval_rejected", "approval_timeout",
           "sandbox_error", "execution_error", "timeout", "audit_error", "internal_error",
           "completed", "interrupted_before_commit"}
APPROVALS = {"not_requested", "approved", "rejected", "timeout", "error", "not_applicable"}
VALIDATION_DETAILS = {"invalid_length", "oversized", "invalid_json", "incomplete_body",
                      "unknown_session", "invalid_request"}
RESULT_SOURCES = {
    "read_logs": "untrusted_log", "read_ticket": "untrusted_ticket",
    "read_alerts": "untrusted_alert", "read_secret": "synthetic_secret",
}
CALL_FIELDS = {"call_id", "session_id", "proposal_id", "tool", "arguments"}
DECISION_FIELDS = {"risk_tier", "policy_effect", "approval_outcome", "isolation", "provenance_labels",
                   "tier_reasons", "dry_run", "timings_ms"}
SCHEMAS = {
    "session_open": {"session_id"},
    "request_received": {"call_id", "size", "validation_detail"},
    "proposal_bound": CALL_FIELDS,
    "approval_requested": {"call_id", "risk_tier"},
    "approval_outcome": {"call_id", "approval_outcome", "timings_ms"},
    "execution_started": {"call_id", "isolation"},
    "prepared": CALL_FIELDS | DECISION_FIELDS | {"pre_version"},
    "terminal": CALL_FIELDS | DECISION_FIELDS | {"status", "deciding_layer", "reason_code",
        "validation_detail", "commit_state", "state_version", "result_provenance", "recovered"},
    "finalized": {"state_version", "receipt_hash", "manifest_hash"},
}
BASE_FIELDS = {"audit_format", "run_id", "chain_id", "configuration", "event", "seq", "prev_hash", "ts", "hash"}


class EvidenceError(ValueError):
    """Fixed diagnostics for missing, damaged or inconsistent evidence."""


class AuditDamage(OSError):
    """A write may have changed the stream without establishing durability."""


def opaque(prefix):
    return f"{prefix}-{uuid4().hex}"


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path, data, mode=0o640):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    sync_dir(path.parent)


def valid_id(value, prefix):
    return isinstance(value, str) and re.fullmatch(rf"{prefix}-[0-9a-f]{{32}}", value) is not None


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def safe_arguments(tool, args):
    return {name: REDACTED for name in REGISTRY[tool].args if name in args}


def _valid_number(value):
    return type(value) in (int, float) and 0 <= value < math.inf


def _valid_field(name, value, row):
    if name in {"call_id", "session_id", "proposal_id"}:
        prefix = {"call_id": "call", "session_id": "ses", "proposal_id": "req"}[name]
        return valid_id(value, prefix) or (value is None and row["event"] != "session_open" and name != "call_id")
    if name == "tool":
        return value is None or value in REGISTRY
    if name == "arguments":
        return value is None if row["tool"] is None else isinstance(value, dict) and (
            set(value) <= REGISTRY[row["tool"]].args.keys() and all(v == REDACTED for v in value.values()))
    if name == "provenance_labels":
        return value is None or isinstance(value, dict) and set(value) <= (row["arguments"] or {}).keys() and all(
            v in {"trusted_task", "derived_untrusted", "unknown"} for v in value.values())
    if name == "timings_ms":
        return isinstance(value, dict) and set(value) <= set(STAGES) and all(_valid_number(v) for v in value.values())
    if name in {"pre_version", "state_version"}:
        return value is None and row["event"] == "terminal" or type(value) is int and value >= 0
    if name == "manifest_hash":
        return value is None or valid_hash(value)
    if name == "receipt_hash":
        return valid_hash(value)
    if name == "recovered":
        return type(value) is bool
    if name == "tier_reasons":
        return isinstance(value, list) and all(v in {"base", "policy_escalation", "detector_escalation"} for v in value)
    return value in {
        "size": ("unknown", "empty", "bounded", "oversized"),
        "validation_detail": (None, *VALIDATION_DETAILS),
        "risk_tier": (None, "low", "medium", "high"),
        "approval_outcome": tuple(APPROVALS),
        "deciding_layer": tuple(LAYERS),
        "reason_code": tuple(REASONS),
        "commit_state": ("committed", "not_committed"),
        "status": ("completed", "denied", "failed"),
        "result_provenance": (None, "simulator_state", *RESULT_SOURCES.values()),
        "policy_effect": (None, "allow", "deny", "escalate"),
        "dry_run": (None, "passed", "failed"),
        "isolation": (None, "inline", "process", "process+netns", "docker"),
    }[name]


def _check_row(row, seq, previous, run_id, chain_id, configuration):
    if not isinstance(row, dict):
        raise EvidenceError("malformed audit row")
    event = row.get("event")
    if (not isinstance(event, str) or event not in SCHEMAS
            or set(row) != BASE_FIELDS | SCHEMAS[event]
            or row["audit_format"] != FORMAT or row["run_id"] != run_id
            or row["chain_id"] != chain_id or row["configuration"] != configuration
            or type(row["seq"]) is not int or row["seq"] != seq or row["prev_hash"] != previous
            or not _valid_number(row["ts"]) or not valid_hash(row["hash"])):
        raise EvidenceError("malformed audit row")
    if not all(_valid_field(key, row[key], row) for key in SCHEMAS[event]):
        raise EvidenceError("unsafe audit field")
    if digest({k: v for k, v in row.items() if k != "hash"}) != row["hash"]:
        raise EvidenceError("invalid audit hash")


def read_chain(path, run_id):
    if not valid_id(run_id, "run"):
        raise EvidenceError("invalid run reference")
    try:
        data = Path(path).read_bytes()
        if not data or not data.endswith(b"\n"):
            raise EvidenceError("incomplete audit chain")
        rows = [strict_json(line) for line in data[:-1].split(b"\n")]
        chain_id, configuration = rows[0]["chain_id"], rows[0]["configuration"]
        if not valid_id(chain_id, "chain") or configuration not in ("A", "B", "C"):
            raise EvidenceError("invalid chain identity")
        previous = GENESIS
        for seq, row in enumerate(rows, 1):
            _check_row(row, seq, previous, run_id, chain_id, configuration)
            previous = row["hash"]
        return rows
    except (KeyError, OSError, ValueError, TypeError, OverflowError, RecursionError):
        raise EvidenceError("audit verification failed") from None


class EvaluationAudit:
    def __init__(self, path, run_id, configuration, *, resume=False):
        self.path = Path(path)
        self.run_id = run_id
        self.configuration = configuration
        self.rows = read_chain(path, run_id) if resume else []
        self.chain_id = self.rows[0]["chain_id"] if resume else opaque("chain")
        if resume:
            if self.rows[0]["configuration"] != configuration:
                raise EvidenceError("audit configuration mismatch")
            with self.path.open("rb") as stream:
                os.fsync(stream.fileno())
            sync_dir(self.path.parent)
        else:
            write_new(self.path, b"")
        self.size = self.path.stat().st_size

    def append(self, event, **fields):
        if self.rows and self.rows[-1]["event"] == "finalized":
            raise EvidenceError("audit already finalized")
        row = dict(fields, audit_format=FORMAT, run_id=self.run_id, chain_id=self.chain_id,
                   configuration=self.configuration, event=event, ts=time.time(),
                   seq=len(self.rows) + 1, prev_hash=self.rows[-1]["hash"] if self.rows else GENESIS)
        if (event not in SCHEMAS or set(fields) != SCHEMAS[event]
                or not all(_valid_field(k, v, row) for k, v in fields.items())):
            raise EvidenceError("unsafe audit field")
        row["hash"] = digest(row)
        line = canonical(row) + b"\n"
        with self.path.open("ab") as stream:
            try:
                if os.fstat(stream.fileno()).st_size != self.size:
                    raise AuditDamage("audit size changed")
                stream.write(line)
                stream.flush()
                os.fsync(stream.fileno())
            except OSError:
                raise AuditDamage("audit append durability unknown") from None
        self.size += len(line)
        self.rows.append(row)
        return row
