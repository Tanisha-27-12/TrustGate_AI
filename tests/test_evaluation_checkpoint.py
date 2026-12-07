"""Independent checkpoint checks in the disposable Linux profile."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or os.geteuid() != 0,
    reason="checkpoint permissions require a disposable Linux root supervisor",
)


@pytest.fixture(scope="module")
def accepted():
    with tempfile.TemporaryDirectory(dir="/tmp") as temp:
        parent = Path(temp)
        parent.chmod(0o755)
        root = parent / "replay"
        # Other pytest modules can leave background threads during the full
        # suite. Give the supervisor the same single-threaded entry as the CLI.
        replay = subprocess.run(
            [sys.executable, "-m", "agent.runner.trial_runner", "--evaluation-replay",
             "--output-dir", str(root), "--seed", "417"],
            capture_output=True, check=True, timeout=240,
        )
        result = json.loads(replay.stdout)
        yield root, result


def test_replays_require_protected_checkpoint(accepted):
    from ztr.evaluation_checkpoint import verify_checkpoint

    root, result = accepted
    assert result["required"] == {"trials": 18, "allows": 49, "capability_denials": 0, "checker_passes": 18}
    assert result["original"] == {"trials": 18, "allows": 49, "capability_denials": 9, "checker_passes": 18}
    summaries = list(root.glob("*/*/evidence/summary.json"))
    assert len(summaries) == 36
    for path in summaries:
        summary = json.loads(path.read_bytes())
        assert summary["evidence_valid"]
        rows = verify_checkpoint(path.parent, summary["run_id"], root / "checkpoints", root / "publisher.pub")
        assert rows[-1]["hash"] == summary["final_head"]
    # Optional export from the disposable acceptance container contains only public evidence.
    destination = os.environ.get("ZTR_REPLAY_EXPORT")
    if destination:
        dest = Path(destination)
        dest.mkdir()
        for path in summaries:
            shutil.copytree(path.parent, dest / path.parent.relative_to(root))
        shutil.copytree(root / "checkpoints", dest / "checkpoints")
        for name in ("publisher.pub", "replay.json"):
            shutil.copyfile(root / name, dest / name)


@pytest.mark.parametrize("identity", [61001, 61002, 61003])
def test_linux_role_permissions(accepted, identity):
    root, _ = accepted
    evidence = root / "required/tsk-ops-001/evidence"
    run = json.loads((evidence / "summary.json").read_text())["run_id"]
    probe = """
import os, sys
from pathlib import Path
role = int(sys.argv[1])
root, evidence = map(Path, sys.argv[2:4])
store = root / 'checkpoints'
checkpoint = store / (sys.argv[4] + '.json')
assert os.getuid() == role and os.getgroups() == []
def denied(operation):
    try:
        operation()
    except PermissionError:
        return
    raise AssertionError("unexpected writer permission")
denied(lambda: (evidence / 'audit.jsonl').open('ab'))
denied(lambda: evidence.rename(evidence.with_suffix('.moved')))
denied(lambda: (root / 'publisher.pub').open('wb'))
denied(lambda: store.rename(root / 'replaced'))
denied(lambda: root.rename(root.with_suffix('.moved')))
if role == 61003:
    assert checkpoint.read_bytes() and (evidence / 'audit.jsonl').read_bytes()
    denied(lambda: (evidence.parent / 'work/private/operations.sqlite3').read_bytes())
    (store / 'probe').touch(exist_ok=False)
    (store / 'probe').unlink()
else:
    denied(lambda: (root / 'publisher.key').read_bytes())
    denied(lambda: (store / 'probe').touch(exist_ok=False))
    denied(lambda: checkpoint.open('wb'))
    denied(lambda: checkpoint.unlink())
    denied(lambda: checkpoint.rename(store / 'renamed'))
    with tempfile.TemporaryDirectory(dir='/tmp') as d:
        source = Path(d) / 'replacement'
        source.touch()
        denied(lambda: os.replace(source, checkpoint))
        source.unlink()
        source.mkdir()
        denied(lambda: os.replace(source, store))
"""
    launcher = """
import sys
from agent.runner.trial_launch import _require_supervisor, _start, RUNNER_ENV
_require_supervisor()
identity = int(sys.argv[1])
with _start([sys.executable, '-c', sys.argv[2], sys.argv[1], *sys.argv[3:]], identity, env=RUNNER_ENV) as child:
    sys.exit(child.wait(timeout=10))
"""
    subprocess.run([sys.executable, "-c", launcher, str(identity), "import tempfile\n" + probe,
                    str(root), str(evidence), run], check=True, timeout=20)


@pytest.mark.parametrize("damage", ["partial", "duplicate", "edit", "delete", "reorder", "truncate",
                                    "rehash", "receipt", "manifest", "summary", "stale", "wrong_run", "signature", "missing"])
def test_refuse_damaged_or_stale_evidence(accepted, tmp_path, damage):
    from ztr.evaluation_audit import EvidenceError, canonical, digest, read_chain
    from ztr.evaluation_checkpoint import publish, verify_checkpoint

    root, _ = accepted
    evidence = tmp_path / "evidence"
    shutil.copytree(root / "required/tsk-ops-001/evidence", evidence)
    store = tmp_path / "checkpoints"
    store.mkdir()
    key = root / "publisher.pub"
    run = json.loads((evidence / "summary.json").read_text())["run_id"]
    target = store / (run + ".json")
    target.write_bytes((root / "checkpoints" / target.name).read_bytes())
    audit = evidence / "audit.jsonl"
    lines = audit.read_bytes().splitlines(keepends=True)
    if damage == "partial":
        audit.write_bytes(b"".join(lines)[:-1])
    elif damage == "duplicate":
        audit.write_bytes(lines[0].replace(b'{', b'{"seq":1,', 1) + b"".join(lines[1:]))
    elif damage == "edit":
        audit.write_bytes(b"".join(lines).replace(b'"completed"', b'"denied"', 1))
    elif damage == "delete":
        audit.write_bytes(b"".join(lines[:2] + lines[3:]))
    elif damage == "reorder":
        audit.write_bytes(b"".join([lines[1], lines[0], *lines[2:]]))
    elif damage == "truncate":
        audit.write_bytes(b"".join(lines[:-1]))
        assert len(read_chain(audit, run)) == len(lines) - 1
    elif damage == "rehash":
        final = json.loads(lines[-1])
        final["ts"] += 1
        final["hash"] = digest({k: v for k, v in final.items() if k != "hash"})
        audit.write_bytes(b"".join(lines[:-1]) + canonical(final) + b"\n")
    elif damage == "summary":
        (evidence / "summary.json").write_text("{}")
    elif damage == "receipt":
        (evidence / "receipts.json").write_text("[]")
    elif damage == "manifest":
        (evidence / "manifest.json").write_text("{}")
    elif damage == "wrong_run":
        run = "run-" + "0" * 32
    elif damage == "missing":
        target.unlink()
    else:
        cp = json.loads(target.read_bytes())
        if damage == "stale":
            cp["head"]["seq"] -= 1
        else:
            cp["signature"] = "AA=="
        target.write_text(json.dumps(cp))
    with pytest.raises(EvidenceError):
        verify_checkpoint(evidence, run, store, key)
    if target.exists():
        last = target.read_bytes()
        with pytest.raises((ValueError, OSError)):
            publish(evidence, run, store, root / "publisher.key", key)
        assert target.read_bytes() == last


@pytest.mark.parametrize("configuration", ["A", "B"])
def test_protected_comparison_arms(accepted, configuration):
    root, _ = accepted
    alternate = root.parent / configuration
    program = """
import json, sys
from pathlib import Path
from agent.runner.trial_evaluation import run_trial, setup_roles
root = Path(sys.argv[1])
setup_roles(root)
print(json.dumps(run_trial(root, sys.argv[2], 'tsk-ops-013', 'required', 417)))
"""
    process = subprocess.run([sys.executable, "-c", program, str(alternate), configuration],
                             check=True, capture_output=True, timeout=60)
    result = json.loads(process.stdout)
    assert result["checker_passed"] and result["evidence_valid"]
    assert all(call["deciding_layer"] == "not_applicable" for call in result["proposed_calls"])


def test_closed_journal_disagrees_with_internally_valid_export(accepted, tmp_path):
    import sqlite3
    from agent.runner.trial_evaluation import verify_closed_journal
    from ztr.evaluation_audit import EvidenceError

    root, _ = accepted
    task = "tsk-ops-001"
    trial = root / "required" / task
    evidence = trial / "evidence"
    run_id = json.loads((evidence / "summary.json").read_text())["run_id"]
    database = tmp_path / "operations.sqlite3"
    shutil.copyfile(trial / "work/private/operations.sqlite3", database)
    verify_closed_journal(database, evidence, run_id, "C", task)
    with sqlite3.connect(database) as db:
        db.execute("DELETE FROM receipt WHERE version=1")
    with pytest.raises(EvidenceError, match="receipt mismatch"):
        verify_closed_journal(database, evidence, run_id, "C", task)
