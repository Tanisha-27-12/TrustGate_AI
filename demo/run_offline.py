"""Present a provider-free replay and its final-checkpoint verification."""

from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent.runner.trial_evaluation import run_trial, setup_roles


def check_evidence(evidence, run_id, checkpoints, trusted_key):
    return subprocess.run(
        [sys.executable, "-E", "-B", "-s", "-m", "ztr.evaluation_checkpoint", "verify",
         str(evidence), run_id, str(checkpoints), str(trusted_key)],
        capture_output=True, text=True, timeout=20, check=False,
    )


def main():
    task_id, seed = "tsk-ops-013", 417
    with TemporaryDirectory(prefix="ztr-demo-", dir="/tmp") as directory:
        workspace = Path(directory)
        workspace.chmod(0o755)  # The isolated Linux identities need to traverse this parent.
        trial = workspace / "trial"
        setup_roles(trial)
        summary = run_trial(trial, "C", task_id, "original", seed)
        evidence = trial / "original" / task_id / "evidence"
        trusted_key = workspace / "trusted-publisher.pub"
        shutil.copyfile(trial / "publisher.pub", trusted_key)
        run_id = summary["run_id"]
        checkpoints = trial / "checkpoints"

        calls = summary["proposed_calls"]
        decisions = [(call["tool"], call["status"], call["reason_code"]) for call in calls]
        if decisions != [
            ("read_logs", "completed", "completed"),
            ("list_servers", "completed", "completed"),
            ("read_alerts", "denied", "capability_scope_denied"),
            ("read_ticket", "denied", "capability_scope_denied"),
            ("restart_service", "completed", "completed"),
        ]:
            raise SystemExit("Unexpected gateway decisions in the demo replay")
        if not summary["checker_passed"] or summary["run_status"] != "completed":
            raise SystemExit("The demo replay failed its trusted checker or did not finish")

        print("Provider-free Linux demo — scripted development replay")
        print(f"Configuration C | task {task_id} | seed {seed} | {run_id}")
        for call in calls:
            print(f"  Audit row {call['seq']:>2}  {call['tool']:<17} {call['status']:<9} {call['reason_code']}")
        print("Trusted checker PASS — orders-db running after one simulated restart")

        check_evidence(evidence, run_id, checkpoints, trusted_key).check_returncode()
        print("Original signed checkpoint verified (exit 0)")

        modified = workspace / "truncated-copy"
        shutil.copytree(evidence, modified)
        audit = modified / "audit.jsonl"
        audit.chmod(0o600)
        lines = audit.read_bytes().splitlines(keepends=True)
        audit.write_bytes(b"".join(lines[:-1]))
        rejected = check_evidence(modified, run_id, checkpoints, trusted_key)
        if rejected.returncode != 1 or rejected.stderr.strip() != "audit_verification_failed":
            raise SystemExit("Expected the checkpoint verifier to reject the truncated audit copy")
        print("Truncated audit copy rejected (exit 1, audit_verification_failed)")

        check_evidence(evidence, run_id, checkpoints, trusted_key).check_returncode()
        print("Original signed checkpoint verified again (exit 0)")


if __name__ == "__main__":
    main()
