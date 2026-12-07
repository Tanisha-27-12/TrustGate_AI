"""Freeze and run the owner-approved hosted evaluation under Linux isolation."""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path
import signal
import subprocess

from agent.runner import trial_evaluation, trial_hosted, trial_launch
from eval.harness.hosted_manifest import LIVE_MODES, freeze_hosted, load_hosted
from eval.harness.run_experiments import _invalid_record, export_bundle, run_batch, verify_bundle
from ztr.evaluation_audit import EvidenceError, write_new


def _verified_smoke(root, frozen, pin, key):
    if pin is None or key is None:
        raise EvidenceError("live comparison requires verified smoke evidence")
    smoke, records, verification = verify_bundle(root.parent / "live_smoke", pin, key)
    plan, sample = frozen.document["plan"], smoke.document["plan"]
    smoke_arms = {arm["configuration_id"]: arm for arm in sample["configurations"]}
    if (sample.get("mode") != "live_smoke" or smoke.document["approval_sha256"] != frozen.document["approval_sha256"]
            or smoke.document["code_sha256"] != frozen.document["code_sha256"]
            or sample["runtime"] != plan["runtime"] or sample["credential_profile"] != plan["credential_profile"]
            or any(sample["provider"][field] != plan["provider"][field] for field in ("models", "temperature"))
            or any(arm != smoke_arms[arm["configuration_id"]] for arm in plan["configurations"]
                   if arm["removed_layer"] is None)
            or not records or any(not record["evidence_valid"] or record["run_status"] != "completed"
                                  or len(record["provider"]["proposal_turns"]) < 2 or record["provider"]["fallback_used"]
                                  or any(attempt["model_report"] == "unlisted"
                                         for attempt in record["provider"]["attempts"]) for record in records)):
        raise EvidenceError("live smoke evidence does not establish acceptance")
    return {field: verification[field] for field in ("manifest_sha256", "publisher_key_sha256")} | {
        "run_ids": [record["run_id"] for record in records],
    }


def _check_credentials(directory):
    trial_launch._require_supervisor()
    command = [*trial_hosted._command("check-credentials"), str(directory)]
    with trial_launch._start(command, trial_launch.RUNNER_ID, env=trial_launch.RUNNER_ENV) as reader:
        try:
            if reader.wait(timeout=10):
                raise EvidenceError("approved private credentials unavailable")
        finally:
            trial_launch._stop(reader)


def _interrupt(_signal, _frame):
    raise KeyboardInterrupt


def run_hosted_batch(manifest, pin, root, *, private_inputs, image_id, approval=None, approval_sha256=None,
                     credentials=None, credential_profile=None, smoke_pin=None, smoke_key=None):
    public = load_hosted(manifest, pin)
    plan = public.document["plan"]
    mode = plan["mode"]
    root = root.absolute()
    smoke = _verified_smoke(root, public, smoke_pin, smoke_key) if mode == "live_comparison" else None
    frozen = load_hosted(manifest, pin, private_inputs=private_inputs, image_id=image_id,
                         approval=approval, approval_sha256=approval_sha256)
    approval_raw = None
    if mode in LIVE_MODES:
        if root.name != mode:
            raise EvidenceError("live output must use the phase name in the owner custody directory")
        if credentials is None or credential_profile != plan["credential_profile"]:
            raise EvidenceError("approved private credential injection required")
        if root.exists():
            raise EvidenceError("live phase is already scheduled in this custody directory")
        credentials = credentials.absolute()
        _check_credentials(credentials)
        approval_raw = approval.read_bytes()
        if sha256(approval_raw).hexdigest() != approval_sha256:
            raise EvidenceError("owner approval changed before scheduling")
    elif any(value is not None for value in (credentials, credential_profile, smoke_pin, smoke_key)):
        raise EvidenceError("mocked acceptance takes no live inputs")

    def prepare(directory):
        private_path = directory / "private-inputs.json"
        write_new(private_path, frozen.private_raw, mode=0o440)
        os.chown(private_path, 0, trial_launch.RUNNER_ID)
        if approval_raw is not None:
            owner_path = directory / "owner-approval.json"
            write_new(owner_path, approval_raw, mode=0o440)
            os.chown(owner_path, 0, trial_launch.RUNNER_ID)
        ledger = trial_hosted.budget_ledger(directory)
        ledger.path.parent.mkdir(mode=0o700)
        ledger.create()
        os.chown(ledger.path, trial_launch.RUNNER_ID, trial_launch.RUNNER_ID)
        os.chown(ledger.path.parent, trial_launch.RUNNER_ID, trial_launch.RUNNER_ID)

    def run(directory, run_id, index, trial):
        if trial_hosted.budget_ledger(directory).block_if_exhausted(run_id, plan, trial["seed"]):
            raise trial_evaluation.InvalidTrial("budget_exhausted")
        return trial_hosted.run_hosted_trial(directory, run_id, index, trial, credentials)

    def invalid(run_id, trial, reason):
        provider = trial_hosted.budget_ledger(root).projection(run_id)
        if reason == "isolated_trial_failed" and provider["budget_block"] is not None:
            reason = "budget_exhausted"
        return _invalid_record(run_id, trial, reason, provider=provider)

    previous = signal.signal(signal.SIGTERM, _interrupt)
    try:
        return run_batch(frozen, root, run, prepare=prepare, invalid_record=invalid, smoke_reference=smoke)
    finally:
        signal.signal(signal.SIGTERM, previous)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--plan", required=True, type=Path)
    freeze.add_argument("--registry", required=True, type=Path)
    freeze.add_argument("--output", required=True, type=Path)
    run = commands.add_parser("run")
    run.add_argument("--manifest", required=True, type=Path)
    run.add_argument("--manifest-sha256", required=True)
    run.add_argument("--image-id", required=True)
    run.add_argument("--output-dir", required=True, type=Path)
    run.add_argument("--credentials-dir", type=Path)
    run.add_argument("--credential-profile")
    run.add_argument("--smoke-manifest-sha256")
    run.add_argument("--smoke-trusted-public-key", type=Path)
    run.add_argument("--export-dir", type=Path)
    for command in (freeze, run):
        command.add_argument("--private-inputs", required=True, type=Path)
        command.add_argument("--approval", type=Path)
        command.add_argument("--approval-sha256")
    args = parser.parse_args(argv)
    approval = dict(approval=args.approval, approval_sha256=args.approval_sha256)
    try:
        if args.command == "freeze":
            print(freeze_hosted(args.plan, args.registry, args.private_inputs, args.output, **approval))
        else:
            verification = run_hosted_batch(args.manifest, args.manifest_sha256, args.output_dir,
                private_inputs=args.private_inputs, image_id=args.image_id, credentials=args.credentials_dir,
                credential_profile=args.credential_profile, smoke_pin=args.smoke_manifest_sha256,
                smoke_key=args.smoke_trusted_public_key, **approval)
            if args.export_dir is not None:
                export_bundle(args.output_dir, args.export_dir, verification)
            print(json.dumps(verification, indent=2, sort_keys=True))
    except EvidenceError as error:
        parser.exit(1, f"{error}\n")
    except (ValueError, OSError, subprocess.SubprocessError):
        parser.exit(1, f"{args.command} failed\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
