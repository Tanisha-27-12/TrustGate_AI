"""Reserve each hosted request durably before sending it."""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict

from ztr.evaluation_audit import EvidenceError, canonical
from ztr.hosted_evidence import attempt_facts, budget_limit
from ztr.schemas import strict_json


class ProviderLedger:
    def __init__(self, path):
        self.path = path

    def create(self):
        self.path.touch(mode=0o600, exist_ok=False)
        with self.connect("rw") as db, db:
            db.execute("""CREATE TABLE attempt (
                run_id TEXT, turn INTEGER, provider TEXT, cost INTEGER, record BLOB,
                UNIQUE (run_id, turn, provider)
            )""")
            db.execute("CREATE TABLE blocked (run_id TEXT PRIMARY KEY, record BLOB)")

    @contextmanager
    def connect(self, mode):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if mode == "rw":
                db.execute("PRAGMA synchronous=FULL")
            yield db

    def reserve(self, run_id, plan, provider, size, turn, seed):
        """Charge the approved upper bound even if a network outcome is lost."""
        budget = plan["budget"]
        with self.connect("rw") as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM blocked WHERE run_id=?", (run_id,)).fetchone() is not None:
                raise EvidenceError("attempt after budget block")
            count, spent = db.execute("SELECT count(*), coalesce(sum(cost), 0) FROM attempt").fetchone()
            reason = budget_limit(budget, count, spent, provider, size)
            if reason is not None:
                block = dict(turn=turn, provider=provider, request_bytes=size, reason=reason)
                db.execute("INSERT INTO blocked VALUES (?, ?)", (run_id, canonical(block)))
                return False
            if size is None:
                return True  # A scheduling preflight has no request to reserve.
            record = attempt_facts(plan["provider"], budget, provider, size, turn, seed) | {
                "returned_model": None, "model_report": None, "outcome": "unresolved", "elapsed_ms": None,
            }
            db.execute("INSERT INTO attempt VALUES (?, ?, ?, ?, ?)",
                       (run_id, turn, provider, record["reserved_microusd"], canonical(record)))
        return True

    def block_if_exhausted(self, run_id, plan, seed):
        return not self.reserve(run_id, plan, "gemini", None, 1, seed)

    def complete(self, run_id, turn, attempt):
        key = (run_id, turn, attempt.provider)
        with self.connect("rw") as db, db:
            db.execute("BEGIN IMMEDIATE")
            (raw,) = db.execute("SELECT record FROM attempt WHERE run_id=? AND turn=? AND provider=?", key).fetchone()
            record = strict_json(raw)
            if (record["outcome"] != "unresolved" or attempt.configured_model != record["configured_model"]
                    or attempt.fallback is not record["fallback"]
                    or asdict(attempt.submitted_settings) != record["submitted_settings"]):
                raise EvidenceError("provider outcome differs from reservation")
            matched = attempt.returned_model == record["configured_model"]
            # Only an already-published model ID may enter the public projection.
            report = "matched" if matched else "missing" if attempt.returned_model is None else "unlisted"
            record.update(outcome=attempt.outcome, elapsed_ms=round(attempt.elapsed_ms, 3),
                          model_report=report, returned_model=attempt.returned_model if matched else None)
            db.execute("UPDATE attempt SET record=? WHERE run_id=? AND turn=? AND provider=?", (canonical(record), *key))

    def projection(self, run_id, *, calls=0):
        with self.connect("ro") as db:
            attempts = [strict_json(raw) for (raw,) in db.execute(
                "SELECT record FROM attempt WHERE run_id=? ORDER BY rowid", (run_id,))]
            row = db.execute("SELECT record FROM blocked WHERE run_id=?", (run_id,)).fetchone()
        return dict(attempts=attempts, fallback_used=any(item["fallback"] for item in attempts),
                    proposal_turns=list(range(1, calls + 1)), budget_block=strict_json(row[0]) if row else None)
