"""Tamper-EVIDENT audit log (layer 9). Not tamper-proof.

* JSON Lines file; each entry carries ``seq``, ``prev_hash`` and ``hash``,
  where hash = SHA-256 of the canonical JSON of the entry without ``hash``.
* After every append the latest (seq, hash) is written to a separate *anchor*
  file. Keep it where the gateway's attacker model cannot write (different
  permissions, another host, or printed). Without the anchor, truncating the
  tail or rewriting the whole chain is NOT detectable - the tests show this.
* Optional HMAC-signed checkpoints every N entries, written to a third file
  with a key held outside the log host. They make a full-chain rewrite
  detectable even if the anchor is lost.

Verification CLI:
    python -m ztr.audit verify LOG [--anchor FILE] [--checkpoints FILE --key HEX]
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

GENESIS = "0" * 64


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def entry_hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(canonical(body)).hexdigest()


class AuditWriteError(Exception):
    pass


class AuditLog:
    def __init__(self, path: str | Path, anchor_path: str | Path | None = None,
                 checkpoint_path: str | Path | None = None, checkpoint_key: bytes | None = None,
                 checkpoint_every: int = 50, fsync: bool = False, clock=time.time):
        self.path = Path(path)
        self.anchor_path = Path(anchor_path) if anchor_path else None
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self.checkpoint_key = checkpoint_key
        self.checkpoint_every = checkpoint_every
        self.fsync = fsync
        self._clock = clock
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._seq, self._last = 0, GENESIS
        if self.path.exists() and self.path.stat().st_size:
            rep = verify(self.path, self.anchor_path)
            if not rep.ok:
                raise AuditWriteError(f"existing audit log failed verification: {rep.reason}")
            last = _read_entries(self.path)[-1]
            self._seq, self._last = last["seq"], last["hash"]

    @property
    def head(self) -> tuple[int, str]:
        return self._seq, self._last

    def append(self, event: dict) -> dict:
        with self._lock:
            entry = {"seq": self._seq + 1, "ts": self._clock(), "prev_hash": self._last, **event}
            entry["hash"] = entry_hash(entry)
            line = json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str) + "\n"
            try:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line)
                    f.flush()
                    if self.fsync:
                        os.fsync(f.fileno())
                if self.anchor_path:
                    tmp = self.anchor_path.with_suffix(".tmp")
                    tmp.write_text(json.dumps({"seq": entry["seq"], "hash": entry["hash"]}), encoding="utf-8")
                    os.replace(tmp, self.anchor_path)
                if (self.checkpoint_path and self.checkpoint_key
                        and entry["seq"] % self.checkpoint_every == 0):
                    self._write_checkpoint(entry)
            except OSError as exc:
                raise AuditWriteError(str(exc)) from exc
            self._seq, self._last = entry["seq"], entry["hash"]
            return entry

    def checkpoint_now(self) -> None:
        with self._lock:
            if self.checkpoint_path and self.checkpoint_key and self._seq:
                self._write_checkpoint({"seq": self._seq, "hash": self._last})

    def _write_checkpoint(self, entry: dict) -> None:
        cp = {"seq": entry["seq"], "hash": entry["hash"], "ts": self._clock()}
        cp["mac"] = hmac.new(self.checkpoint_key, canonical({k: cp[k] for k in ("seq", "hash", "ts")}),
                             hashlib.sha256).hexdigest()
        with self.checkpoint_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(cp) + "\n")

    def entries(self) -> list[dict]:
        return _read_entries(self.path)


def _read_entries(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


@dataclass
class VerifyReport:
    ok: bool
    entries: int
    first_bad_seq: int | None
    reason: str
    anchor_checked: bool
    checkpoints_checked: int


def verify(path, anchor_path=None, checkpoint_path=None, checkpoint_key: bytes | None = None) -> VerifyReport:
    path = Path(path)
    anchor_checked = False
    cps = 0
    prev = GENESIS
    hashes: dict[int, str] = {}
    try:
        lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
    except OSError as exc:
        return VerifyReport(False, 0, None, f"cannot read log: {exc}", False, 0)
    for i, line in enumerate(lines, start=1):
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            return VerifyReport(False, i - 1, i, f"line {i} is not valid JSON", False, 0)
        if e.get("seq") != i:
            return VerifyReport(False, i - 1, i, f"line {i}: expected seq {i}, found {e.get('seq')} (deleted or reordered entry)", False, 0)
        if e.get("prev_hash") != prev:
            return VerifyReport(False, i - 1, i, f"entry {i}: prev_hash does not match entry {i - 1}", False, 0)
        if entry_hash(e) != e.get("hash"):
            return VerifyReport(False, i - 1, i, f"entry {i}: content does not match its hash (edited)", False, 0)
        prev = e["hash"]
        hashes[i] = e["hash"]
    n = len(lines)
    if anchor_path:
        anchor_checked = True
        try:
            a = json.loads(Path(anchor_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return VerifyReport(False, n, None, f"anchor unreadable: {exc}", True, 0)
        if a["seq"] > n:
            return VerifyReport(False, n, n + 1, f"log truncated: anchor says {a['seq']} entries, log has {n}", True, 0)
        if a["seq"] < n:
            return VerifyReport(False, n, a["seq"] + 1, f"entries after anchor ({a['seq']}) were not anchored", True, 0)
        if hashes.get(a["seq"], GENESIS if a["seq"] == 0 else None) != a["hash"]:
            return VerifyReport(False, n, a["seq"], "chain head does not match anchor (log rewritten)", True, 0)
    if checkpoint_path and checkpoint_key:
        cpath = Path(checkpoint_path)
        for line in (cpath.read_text(encoding="utf-8").splitlines() if cpath.exists() else []):
            cp = json.loads(line)
            mac = hmac.new(checkpoint_key, canonical({k: cp[k] for k in ("seq", "hash", "ts")}), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(mac, cp.get("mac", "")):
                return VerifyReport(False, n, cp.get("seq"), "checkpoint signature invalid", anchor_checked, cps)
            if hashes.get(cp["seq"]) != cp["hash"]:
                return VerifyReport(False, n, cp["seq"], f"signed checkpoint at {cp['seq']} does not match log (rewritten or truncated)", anchor_checked, cps)
            cps += 1
    return VerifyReport(True, n, None, "ok", anchor_checked, cps)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ztr.audit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify", help="verify a hash-chained audit log")
    v.add_argument("log")
    v.add_argument("--anchor")
    v.add_argument("--checkpoints")
    v.add_argument("--key", help="checkpoint HMAC key, hex")
    a = ap.parse_args(argv)
    rep = verify(a.log, a.anchor, a.checkpoints, bytes.fromhex(a.key) if a.key else None)
    print(json.dumps(rep.__dict__, indent=2))
    return 0 if rep.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
