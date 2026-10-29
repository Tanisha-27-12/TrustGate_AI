"""The four tamper tests from the guide (edit, delete, reorder, truncate) plus
full-chain rewrite. Results show exactly what the anchor and signed
checkpoints add - tamper-EVIDENT, not tamper-proof."""

import json

import pytest

from ztr.audit import GENESIS, AuditLog, AuditWriteError, entry_hash, main, verify

KEY = bytes.fromhex("11" * 32)


@pytest.fixture
def log(tmp_path):
    a = AuditLog(tmp_path / "audit.jsonl", tmp_path / "anchor.json", tmp_path / "cp.jsonl", KEY, checkpoint_every=2)
    for i in range(6):
        a.append({"event": "tool_call", "tool": "read_logs", "i": i})
    return a


def lines(a):
    return a.path.read_text().splitlines()


def write(a, ls):
    a.path.write_text("\n".join(ls) + "\n")


def test_clean_log_verifies(log):
    rep = verify(log.path, log.anchor_path, log.checkpoint_path, KEY)
    assert rep.ok and rep.entries == 6 and rep.checkpoints_checked == 3


def test_edit_detected(log):
    ls = lines(log)
    e = json.loads(ls[2]); e["tool"] = "delete_server"
    ls[2] = json.dumps(e)
    write(log, ls)
    rep = verify(log.path)
    assert not rep.ok and rep.first_bad_seq == 3 and "edited" in rep.reason


def test_delete_detected(log):
    ls = lines(log); del ls[1]; write(log, ls)
    rep = verify(log.path)
    assert not rep.ok and rep.first_bad_seq == 2


def test_reorder_detected(log):
    ls = lines(log); ls[1], ls[2] = ls[2], ls[1]; write(log, ls)
    assert not verify(log.path).ok


def test_truncation_needs_the_anchor(log):
    write(log, lines(log)[:4])
    assert verify(log.path).ok                      # chain alone cannot see it
    rep = verify(log.path, log.anchor_path)
    assert not rep.ok and "truncated" in rep.reason  # anchor catches it


def test_full_rewrite_caught_by_anchor_and_checkpoints(log):
    # attacker rewrites entry 3 and recomputes every later hash
    entries = [json.loads(l) for l in lines(log)]
    entries[2]["tool"] = "delete_server"
    prev = entries[1]["hash"]
    for e in entries[2:]:
        e["prev_hash"] = prev
        e["hash"] = entry_hash(e)
        prev = e["hash"]
    write(log, [json.dumps(e) for e in entries])
    assert verify(log.path).ok                                   # self-consistent chain
    assert not verify(log.path, log.anchor_path).ok              # anchor mismatch
    rep = verify(log.path, None, log.checkpoint_path, KEY)
    assert not rep.ok and "checkpoint" in rep.reason             # signed checkpoint mismatch


def test_forged_checkpoint_rejected(log):
    cps = log.checkpoint_path.read_text().splitlines()
    c = json.loads(cps[0]); c["hash"] = "f" * 64
    log.checkpoint_path.write_text("\n".join([json.dumps(c)] + cps[1:]) + "\n")
    rep = verify(log.path, None, log.checkpoint_path, KEY)
    assert not rep.ok and "signature" in rep.reason


def test_reopen_refuses_tampered_log(log, tmp_path):
    ls = lines(log); del ls[0]; write(log, ls)
    with pytest.raises(AuditWriteError):
        AuditLog(log.path, log.anchor_path)


def test_reopen_continues_chain(log):
    again = AuditLog(log.path, log.anchor_path)
    e = again.append({"event": "x"})
    assert e["seq"] == 7 and verify(log.path, log.anchor_path).ok


def test_write_failure_raises(tmp_path):
    a = AuditLog(tmp_path / "audit.jsonl")
    a.path.mkdir()  # make the log path a directory -> write fails
    with pytest.raises(AuditWriteError):
        a.append({"event": "x"})


def test_empty_log_and_genesis(tmp_path):
    rep = verify(tmp_path / "none.jsonl")
    assert rep.ok and rep.entries == 0
    a = AuditLog(tmp_path / "a.jsonl")
    assert a.append({"event": "x"})["prev_hash"] == GENESIS


def test_cli_exit_codes(log, capsys):
    assert main(["verify", str(log.path), "--anchor", str(log.anchor_path)]) == 0
    write(log, lines(log)[:-1])
    assert main(["verify", str(log.path), "--anchor", str(log.anchor_path)]) == 1
