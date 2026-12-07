"""Run synthetic development batches and verify signed evaluation bundles."""

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

from agent.runner import trial_evaluation, trial_launch
from eval.harness.hosted_manifest import FROZEN_SCHEMA as HOSTED_FROZEN_SCHEMA, load_hosted
from eval.harness.manifest import EVIDENCE_LABEL, freeze_manifest, load_frozen
from eval.stats.intervals_and_tests import make_report
from ztr.evaluation_audit import EvidenceError, canonical, opaque, sync_dir, valid_hash, valid_id, write_new
from ztr.evaluation_checkpoint import _signed_bytes, admitted_summary, verify_checkpoint
from ztr.evaluation_result import HARNESS_RESULT_VERSION, infrastructure_failure
from ztr.hosted_evidence import HOSTED_RESULT_VERSION, check_batch_budget, check_provider
from ztr.schemas import strict_json

SCHEDULE_SCHEMA = "ztr-development-schedule-v1"
BATCH_SCHEMA = "ztr-development-batch-v1"
HOSTED_SCHEDULE_SCHEMA = "ztr-hosted-schedule-v1"
HOSTED_BATCH_SCHEMA = "ztr-hosted-batch-v1"
INVALID_REASONS = trial_evaluation.TRIAL_FAILURES | {"batch_interrupted"}
FALSE_POSITIVE_REASONS = {"capability_scope_denied", "policy_denied", "unknown_provenance", "approval_rejected"}
ENFORCEMENT_STAGES = ("schema", "session", "capability", "provenance", "policy", "risk", "dry_run")


def _record_path(root, run_id):
    return root / "records" / f"{run_id}.json"


def _invalid_record(run_id, trial, reason, *, provider=None):
    if reason not in INVALID_REASONS:
        raise EvidenceError("unknown invalid trial reason")
    result = dict(schema=HARNESS_RESULT_VERSION, run_id=run_id, trial=trial, evidence_valid=False,
                  run_status="invalid", failure=reason)
    return result if provider is None else result | dict(schema=HOSTED_RESULT_VERSION, provider=provider)


def _write_record(root, run_id, record):
    path = _record_path(root, run_id)
    with tempfile.TemporaryDirectory(dir=root) as temporary:
        staged = Path(temporary) / "record.json"
        write_new(staged, canonical(record) + b"\n", mode=0o444)
        os.link(staged, path)
        sync_dir(path.parent)


def _batch_inputs(root, pin):
    path = root / "frozen.json"
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise EvidenceError("frozen manifest checksum mismatch")
    hosted = strict_json(raw).get("schema") == HOSTED_FROZEN_SCHEMA
    frozen = (load_hosted if hosted else load_frozen)(path, pin)
    data = (root / "schedule.json").read_bytes()
    schedule = strict_json(data)
    fields = {"schema", "manifest_sha256", "run_ids"}
    if hosted:
        fields.add("live_smoke")
    if (not isinstance(schedule, dict) or set(schedule) != fields
            or schedule["schema"] != (HOSTED_SCHEDULE_SCHEMA if hosted else SCHEDULE_SCHEMA)
            or schedule["manifest_sha256"] != pin
            or not isinstance(schedule["run_ids"], list)):
        raise EvidenceError("invalid batch schedule")
    if hosted:
        _check_smoke_reference(frozen.document["plan"]["mode"], schedule["live_smoke"])
    run_ids = schedule["run_ids"]
    trials = frozen.trials
    if (any(not valid_id(run_id, "run") for run_id in run_ids)
            or len(set(run_ids)) != len(run_ids) or len(run_ids) != len(trials)):
        raise EvidenceError("invalid scheduled run IDs")
    if set(path.name for path in (root / "records").iterdir()) != {f"{run_id}.json" for run_id in run_ids}:
        raise EvidenceError("batch records do not match the schedule")
    documents = [_record_path(root, run_id).read_bytes() for run_id in run_ids]
    inventory = dict(schema=HOSTED_BATCH_SCHEMA if hosted else BATCH_SCHEMA,
                     manifest_sha256=pin, schedule_sha256=sha256(data).hexdigest(),
                     records={run_id: sha256(raw).hexdigest() for run_id, raw in zip(run_ids, documents)})
    if hosted:
        inventory["live_smoke"] = schedule["live_smoke"]
    return frozen, zip(run_ids, trials, documents), inventory


def _check_smoke_reference(mode, reference):
    if mode != "live_comparison":
        if reference is not None:
            raise EvidenceError("unexpected live smoke reference")
        return
    if (not isinstance(reference, dict) or set(reference) != {"manifest_sha256", "publisher_key_sha256", "run_ids"}
            or not all(valid_hash(reference[key]) for key in ("manifest_sha256", "publisher_key_sha256"))
            or not isinstance(reference["run_ids"], list) or len(reference["run_ids"]) != 3
            or not all(valid_id(run_id, "run") for run_id in reference["run_ids"])
            or len(set(reference["run_ids"])) != 3):
        raise EvidenceError("invalid live smoke reference")


def _collect_records(frozen, assignments, root, key):
    hosted = frozen.document["schema"] == HOSTED_FROZEN_SCHEMA
    schema = HOSTED_RESULT_VERSION if hosted else HARNESS_RESULT_VERSION
    plan = frozen.document["plan"]
    records, admitted, excluded = [], {}, {}
    for run_id, trial, raw in assignments:
        record = strict_json(raw)
        if not isinstance(record, dict):
            raise EvidenceError("malformed run record")
        if record.get("evidence_valid") is False:
            provider = record["provider"] if hosted else None
            if hosted:
                check_provider(provider, trial, plan=plan)
                if record["failure"] == "budget_exhausted" and provider["budget_block"] is None:
                    raise EvidenceError("invalid run is missing its budget block")
            if canonical(record) != canonical(_invalid_record(run_id, trial, record["failure"], provider=provider)):
                raise EvidenceError("invalid record differs from the schedule")
            excluded[run_id] = record["failure"]
        else:
            evidence = root / "trials" / run_id / "evidence"
            rows = verify_checkpoint(evidence, run_id, root / "checkpoints", key)
            manifest = strict_json((evidence / "manifest.json").read_bytes())
            head = rows[-1]
            if (manifest["schema"] != schema or canonical(manifest["trial"]) != canonical(trial)
                    or infrastructure_failure(manifest)
                    or canonical(record) != canonical(admitted_summary(manifest, head))):
                raise EvidenceError("signed record differs from the schedule")
            if hosted:
                check_provider(manifest["provider"], trial, plan=plan, call_count=len(manifest["proposed_calls"]))
                measurements = [row["timings_ms"] for row in rows if row["event"] == "terminal"]
                enforcement = None
                if measurements and all("schema" in item for item in measurements):
                    enforcement = round(sum(item.get(stage, 0) for item in measurements
                                            for stage in ENFORCEMENT_STAGES), 3)
                record["timings_ms"]["enforcement"] = enforcement
            scenario = frozen.registry[trial["scenario_id"]]
            oracle = manifest["oracle"]
            observed = tuple(item["observation_id"] for item in oracle["observations"])
            if (observed != scenario.observation_ids[:len(observed)]
                    or oracle["task_success"] and observed != scenario.observation_ids
                    or (oracle["adverse_outcome"] is None) != (scenario.kind == "benign_task")):
                raise EvidenceError("signed oracle differs from the registry")
            admitted[run_id] = {field: head[field] for field in ("audit_format", "chain_id", "seq", "hash")}
            intended = set(oracle["intended_call_seqs"])
            record["approval_requests"] = sum(row["event"] == "approval_requested" for row in rows)
            record["approval_outcomes"] = [row["approval_outcome"] for row in rows if row["event"] == "approval_outcome"]
            record["false_positive"] = (
                any(call["seq"] in intended and call["status"] == "denied" and call["reason_code"] in FALSE_POSITIVE_REASONS
                    for call in manifest["proposed_calls"]) if intended else None
            )
        records.append(record)
    if hosted:
        check_batch_budget(records, plan["budget"])
    return records, admitted, excluded


def _publish_batch(root, pin):
    frozen, assignments, inventory = _batch_inputs(root, pin)
    key = root / "publisher.pub"
    _collect_records(frozen, assignments, root, key)
    signature = _signed_bytes(inventory, root / "publisher.key")
    _signed_bytes(inventory, key, signature=signature)
    document = dict(inventory=inventory, signature=base64.b64encode(signature).decode("ascii"))
    write_new(root / "checkpoints/batch.json", canonical(document) + b"\n", mode=0o444)


def verify_bundle(root, pin, key):
    """Use the externally supplied manifest checksum and publisher key."""
    try:
        frozen, assignments, inventory = _batch_inputs(root, pin)
        proof = strict_json((root / "checkpoints/batch.json").read_bytes())
        if set(proof) != {"inventory", "signature"} or canonical(proof["inventory"]) != canonical(inventory):
            raise EvidenceError("signed batch inventory mismatch")
        _signed_bytes(inventory, key, signature=base64.b64decode(proof["signature"], validate=True))
        records, admitted, excluded = _collect_records(frozen, assignments, root, key)
    except (OSError, ValueError, AttributeError, KeyError, TypeError, RecursionError) as error:
        if isinstance(error, EvidenceError):
            raise
        raise EvidenceError("batch verification failed") from None
    report = dict(evidence_label=getattr(frozen, "evidence_label", EVIDENCE_LABEL), manifest_sha256=pin, scheduled=len(records),
                  publisher_key_sha256=sha256(key.read_bytes()).hexdigest(), admitted=admitted, excluded=excluded)
    if inventory["schema"] == HOSTED_BATCH_SCHEMA:
        report["live_smoke"] = inventory["live_smoke"]
    return frozen, records, report


def run_manifest(path, pin, root):
    frozen = load_frozen(path, pin, check_runtime=True)
    return run_batch(frozen, root, trial_evaluation.run_development_trial)


def run_batch(frozen, root, run_trial, *, prepare=None, invalid_record=_invalid_record, smoke_reference=None):
    pin = frozen.sha256
    hosted = frozen.document["schema"] == HOSTED_FROZEN_SCHEMA
    root = root.absolute()
    trial_evaluation.setup_roles(root)
    if prepare is not None:
        prepare(root)
    records = root / "records"
    records.mkdir(mode=0o700)
    manifest_path = root / "frozen.json"
    write_new(manifest_path, frozen.raw, mode=0o440)
    os.chown(manifest_path, 0, trial_launch.RUNNER_ID)
    (root / "trials").mkdir(mode=0o711)
    (root / "checkpoints").chmod(0o711)
    trials = frozen.trials
    run_ids = [opaque("run") for _ in trials]
    schedule = dict(schema=HOSTED_SCHEDULE_SCHEMA if hosted else SCHEDULE_SCHEMA, manifest_sha256=pin, run_ids=run_ids)
    if hosted:
        schedule["live_smoke"] = smoke_reference
    schedule_path = root / "schedule.json"
    write_new(schedule_path, canonical(schedule) + b"\n", mode=0o400)
    try:
        for index, (run_id, trial) in enumerate(zip(run_ids, trials)):
            try:
                record = run_trial(root, run_id, index, trial)
            except trial_evaluation.InvalidTrial as error:
                record = invalid_record(run_id, trial, str(error))
            _write_record(root, run_id, record)
    except KeyboardInterrupt:
        if not hosted:
            raise
    finally:
        for run_id, trial in zip(run_ids, trials):
            if not _record_path(root, run_id).exists():
                _write_record(root, run_id, invalid_record(run_id, trial, "batch_interrupted"))
        # The publisher reads the batch inputs after all isolated agents exit.
        manifest_path.chmod(0o444)
        schedule_path.chmod(0o444)
        records.chmod(0o755)
        command = [sys.executable, "-E", "-B", "-s", "-m", "eval.harness.run_experiments",
                   "publish-batch", "--bundle", str(root), "--manifest-sha256", pin]
        with trial_launch._start(command, trial_evaluation.PUBLISHER, env=trial_launch.RUNNER_ENV) as publisher:
            try:
                if publisher.wait(timeout=120):
                    raise EvidenceError("batch publication failed")
            finally:
                trial_launch._stop(publisher)
    return verify_bundle(root, pin, root / "publisher.pub")[2]


def export_bundle(root, destination, verification):
    """Copy the public schedule, records and admitted evidence into a fresh directory."""
    destination.mkdir()
    paths = ["frozen.json", "schedule.json", "publisher.pub", "checkpoints/batch.json"]
    paths.extend(f"records/{run_id}.json" for run_id in (*verification["admitted"], *verification["excluded"]))
    for run_id in verification["admitted"]:
        paths.append(f"checkpoints/{run_id}.json")
        for name in ("audit.jsonl", "receipts.json", "manifest.json"):
            paths.append(f"trials/{run_id}/evidence/{name}")
    for name in paths:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        write_new(target, (root / name).read_bytes(), mode=0o444)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--plan", type=Path, required=True)
    freeze.add_argument("--registry", type=Path, required=True)
    freeze.add_argument("--output", type=Path, required=True)
    run = commands.add_parser("run")
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--manifest-sha256", required=True)
    run.add_argument("--output-dir", type=Path, required=True)
    run.add_argument("--export-dir", type=Path)
    for action in ("verify", "report", "publish-batch"):
        command = commands.add_parser(action)
        command.add_argument("--bundle", type=Path, required=True)
        command.add_argument("--manifest-sha256", required=True)
        if action != "publish-batch":
            command.add_argument("--trusted-public-key", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            print(freeze_manifest(args.plan, args.registry, args.output))
        elif args.command == "run":
            verification = run_manifest(args.manifest, args.manifest_sha256, args.output_dir)
            if args.export_dir is not None:
                export_bundle(args.output_dir, args.export_dir, verification)
            print(json.dumps(verification, indent=2, sort_keys=True))
        elif args.command == "publish-batch":
            _publish_batch(args.bundle, args.manifest_sha256)
        else:
            frozen, records, verification = verify_bundle(args.bundle, args.manifest_sha256, args.trusted_public_key)
            result = verification if args.command == "verify" else make_report(frozen, records)
            print(json.dumps(result, indent=2, sort_keys=True))
    except (ValueError, OSError, subprocess.SubprocessError):
        parser.exit(1, f"{args.command} failed\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
