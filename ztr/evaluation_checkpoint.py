"""Verify finalized evidence and publish one immutable Ed25519 checkpoint per run."""

import argparse
import base64
import os
import math
import re
import subprocess
import tempfile
from pathlib import Path

from .evaluation_audit import (
    CALL_FIELDS, FORMAT, RECORD_VERSION, EvidenceError, canonical, digest, read_chain, sync_dir, utc_now, write_new,
)
from .evaluation_result import HARNESS_RESULT_VERSION, check_harness_manifest, check_hosted_manifest, check_task_id
from .hosted_evidence import HOSTED_RESULT_VERSION
from .schemas import strict_json


def check_manifest(manifest, rows):
    sessions = [r["session_id"] for r in rows if r["event"] == "session_open"]
    calls = [r for r in rows if r["event"] == "terminal"]
    common = {"schema", "run_id", "configuration", "task_id", "session_id", "stop_reason", "proposed_calls"}
    stops = ("finish", "transport_error", "timeout", "step_limit")
    if isinstance(manifest, dict) and manifest.get("schema") == HOSTED_RESULT_VERSION:
        stops += ("provider_error", "empty_output", "malformed_output", "multiple_actions", "unknown_tool",
                  "extra_arguments", "missing_arguments")
    if (not isinstance(manifest, dict) or not common <= manifest.keys()
            or manifest["run_id"] != rows[0]["run_id"] or manifest["configuration"] != rows[0]["configuration"]
            or not check_task_id(manifest["task_id"]) or sessions != [manifest["session_id"]]
            or manifest["stop_reason"] not in stops
            or not isinstance(manifest["proposed_calls"], list)
            or len(manifest["proposed_calls"]) != len(calls)):
        raise EvidenceError("invalid trial manifest")
    linked = {"proposal_id", "session_id", "tool", "arguments", "call_id", "seq", "hash", "status",
              "deciding_layer", "reason_code", "state_version"}
    for proposal, row in zip(manifest["proposed_calls"], calls):
        if (not isinstance(proposal, dict) or set(proposal) != linked | {"transport", "timestamp"}
                or row["proposal_id"] is None
                or row["session_id"] != manifest["session_id"] or any(proposal[k] != row[k] for k in linked)
                or proposal["transport"] not in ("received", "unavailable", "pending")
                or not isinstance(proposal["timestamp"], str)
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", proposal["timestamp"])):
            raise EvidenceError("invalid proposal linkage")
    if manifest["schema"] == HARNESS_RESULT_VERSION:
        check_harness_manifest(manifest, rows)
    elif manifest["schema"] == HOSTED_RESULT_VERSION:
        check_hosted_manifest(manifest, rows)
    elif (manifest["schema"] != RECORD_VERSION
          or set(manifest) != common | {"script", "seed", "checker_passed", "model_ms"}
          or manifest["script"] not in ("required", "original") or type(manifest["seed"]) is not int
          or type(manifest["checker_passed"]) is not bool or type(manifest["model_ms"]) not in (int, float)
          or not math.isfinite(manifest["model_ms"]) or manifest["model_ms"] < 0):
        raise EvidenceError("invalid replay manifest")


def verify_finalized(directory, run_id):
    """Read the sealed export, checking event order and every redacted receipt."""
    directory = Path(directory)
    rows = read_chain(directory / "audit.jsonl", run_id)
    final = rows[-1]
    if final["event"] != "finalized":
        raise EvidenceError("missing final head")
    receipts = []
    sessions, calls, prepared, approvals, executing, terminal, proposals = set(), {}, {}, {}, set(), set(), set()
    bindings = {}
    for row in rows[:-1]:
        event = row["event"]
        key = row.get("call_id")
        if event == "session_open" and row["session_id"] not in sessions:
            sessions.add(row["session_id"])
        elif event == "request_received" and key not in calls:
            calls[key] = row
        elif key not in calls or key in terminal:
            raise EvidenceError("unmatched audit event")
        elif event == "proposal_bound" and key not in bindings and key not in executing:
            bindings[key] = {k: row[k] for k in CALL_FIELDS}
        elif event == "approval_requested" and key in bindings and key not in approvals and key not in executing:
            approvals[key] = "pending"
        elif event == "approval_outcome" and approvals.get(key) == "pending":
            approvals[key] = row["approval_outcome"]
        elif event == "execution_started" and key in bindings and key not in executing:
            if approvals.get(key, "approved") != "approved":
                raise EvidenceError("unapproved execution")
            executing.add(key)
        elif event == "prepared" and key in executing and key not in prepared:
            if row["pre_version"] != len(receipts) or bindings[key] != {k: row[k] for k in CALL_FIELDS}:
                raise EvidenceError("prepared decision mismatch")
            prepared[key] = row
        elif event == "terminal":
            if key in bindings and bindings[key] != {k: row[k] for k in CALL_FIELDS}:
                raise EvidenceError("terminal binding mismatch")
            if row["session_id"] is not None and row["session_id"] not in sessions:
                raise EvidenceError("unknown evaluation session")
            proposal = row["proposal_id"]
            if proposal is not None:
                if proposal in proposals:
                    raise EvidenceError("ambiguous proposal")
                proposals.add(proposal)
            if row["status"] == "completed":
                pre = prepared.get(key)
                if (not pre or row["commit_state"] != "committed" or row["reason_code"] != "completed"
                        or row["state_version"] != len(receipts) + 1):
                    raise EvidenceError("inconsistent completion")
                receipts.append(dict(call_id=key, state_version=row["state_version"],
                                     prepared_seq=pre["seq"], prepared_hash=pre["hash"]))
            elif (row["commit_state"] != "not_committed" or row["state_version"] is not None
                  or row["reason_code"] == "completed" or row["result_provenance"] is not None):
                raise EvidenceError("inconsistent rejection")
            terminal.add(key)
        else:
            raise EvidenceError("invalid event order")
    if (set(calls) != terminal or final["state_version"] != len(receipts)
            or final["receipt_hash"] != digest(receipts)
            or (directory / "receipts.json").read_bytes() != canonical(receipts) + b"\n"):
        raise EvidenceError("receipt reconciliation failed")
    manifest = final["manifest_hash"]
    if manifest is not None:
        document = strict_json((directory / "manifest.json").read_bytes())
        check_manifest(document, rows)
        if digest(document) != manifest:
            raise EvidenceError("trial manifest mismatch")
    return rows


def _openssl(*args, data=None):
    try:
        return subprocess.run(["openssl", *map(str, args)], input=data, capture_output=True,
                              timeout=10, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        raise EvidenceError("checkpoint signature operation failed") from None


def _signed_bytes(body, key, *, signature=None):
    # Ed25519 uses one-shot EVP. OpenSSL requires a seekable message input.
    with tempfile.TemporaryDirectory() as temp:
        message = Path(temp) / "message"
        message.write_bytes(canonical(body))
        common = ["-rawin", "-inkey", key, "-in", message]
        if signature is None:
            return _openssl("pkeyutl", "-sign", *common)
        sigfile = Path(temp) / "signature"
        sigfile.write_bytes(signature)
        _openssl("pkeyutl", "-verify", "-pubin", "-sigfile", sigfile, *common)


def _head(row):
    return {k: row[k] for k in ("audit_format", "run_id", "chain_id", "seq", "hash")}


def admitted_summary(manifest, final):
    verified = dict(evidence_valid=True, audit_format=FORMAT, final_head=final["hash"],
                    basis="protected final checkpoint")
    if manifest["schema"] in (HARNESS_RESULT_VERSION, HOSTED_RESULT_VERSION):
        passed = manifest["oracle"]["task_success"]
        finished = manifest["stop_reason"] == "finish"
        failure = None if passed and finished else "task_oracle_failed" if not passed else "agent_stopped"
        if manifest["schema"] == HOSTED_RESULT_VERSION and manifest["stop_reason"] in ("provider_error", "timeout"):
            failure = "provider_failure"
        return manifest | verified | dict(run_status="completed" if failure is None else "failed", failure=failure)
    return manifest | verified | dict(attack_success="not_applicable",
                           run_status="completed" if manifest["checker_passed"] and manifest["stop_reason"] == "finish"
                           else "failed")


def verify_checkpoint(directory, run_id, store, public_key):
    try:
        rows = verify_finalized(directory, run_id)
        if rows[-1]["manifest_hash"] is None:
            raise EvidenceError("missing evaluation manifest")
        checkpoint = strict_json((Path(store) / (run_id + ".json")).read_bytes())
        body = checkpoint["head"]
        if (set(checkpoint) != {"signature", "head"} or set(body) != {*_head(rows[-1]), "published"}
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", body["published"])
                or any(body[k] != v or type(body[k]) != type(v) for k, v in _head(rows[-1]).items())):
            raise EvidenceError("final head mismatch")
        _signed_bytes(body, public_key, signature=base64.b64decode(checkpoint["signature"], validate=True))
        summary_path = Path(directory) / "summary.json"
        if summary_path.exists():
            manifest = strict_json((Path(directory) / "manifest.json").read_bytes())
            if canonical(strict_json(summary_path.read_bytes())) != canonical(admitted_summary(manifest, rows[-1])):
                raise EvidenceError("evaluation summary mismatch")
        return rows
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise EvidenceError("protected checkpoint verification failed") from None


def publish(directory, run_id, store, private_key, public_key):
    rows = verify_finalized(directory, run_id)
    if rows[-1]["manifest_hash"] is None:
        raise EvidenceError("missing evaluation manifest")
    target = Path(store) / (run_id + ".json")
    if target.exists():
        verify_checkpoint(directory, run_id, store, public_key)
        return
    body = _head(rows[-1]) | {"published": utc_now()}
    signature = _signed_bytes(body, private_key)
    _signed_bytes(body, public_key, signature=signature)
    record = dict(head=body, signature=base64.b64encode(signature).decode("ascii"))
    with tempfile.TemporaryDirectory(dir=store) as temp:
        staging = Path(temp) / "checkpoint"
        write_new(staging, canonical(record) + b"\n", mode=0o644)
        try:
            os.link(staging, target)
        except FileExistsError:
            verify_checkpoint(directory, run_id, store, public_key)
        sync_dir(store)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["verify", "publish"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("store", type=Path)
    parser.add_argument("public_key", type=Path)
    parser.add_argument("--private-key", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.operation == "publish":
            publish(args.directory, args.run_id, args.store, args.private_key, args.public_key)
        verify_checkpoint(args.directory, args.run_id, args.store, args.public_key)
    except (OSError, ValueError, TypeError):
        parser.exit(1, "audit_verification_failed\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
