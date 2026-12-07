"""Private per-trial SQLite state, proposal registrations and commit receipts."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .evaluation_audit import EvidenceError, canonical, digest
from .schemas import strict_json


class CommitDeadline(Exception):
    pass


class OperationStore:
    def __init__(self, directory, run_id, configuration, *, initial_state=None):
        import fcntl

        path = Path(directory) / "operations.sqlite3"
        self.lock = (Path(directory) / "gateway.lock").open("ab")
        try:
            fcntl.flock(self.lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise EvidenceError("trial already open") from None
        if initial_state is not None:
            path.touch(mode=0o600, exist_ok=False)
        self.db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, check_same_thread=False,
                                  isolation_level=None)
        self.db.execute("PRAGMA synchronous=FULL")
        if initial_state is not None:
            with self.transaction():
                self.db.execute("""CREATE TABLE trial(
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1), run TEXT, configuration TEXT,
                    version INTEGER, state BLOB, invalid INTEGER, initial_hash TEXT)""")
                self.db.execute("INSERT INTO trial VALUES (1, ?, ?, 0, ?, 0, ?)",
                                (run_id, configuration, canonical(initial_state), digest(initial_state)))
                self.db.execute("""CREATE TABLE receipt(
                    call_id TEXT PRIMARY KEY, version INTEGER UNIQUE, prepared_seq INTEGER UNIQUE,
                    prepared_hash TEXT, outcome BLOB)""")
                self.db.execute("CREATE TABLE head (seq INTEGER, hash TEXT)")
                self.db.execute("INSERT INTO head VALUES (0, ?)", ("0" * 64,))
                self.db.execute("""CREATE TABLE proposal(
                    id TEXT PRIMARY KEY, body BLOB, transport TEXT DEFAULT 'pending',
                    action_hash TEXT, observation_hash TEXT)""")
        if self.db.execute("SELECT run, configuration FROM trial").fetchone() != (run_id, configuration):
            self.close()
            raise EvidenceError("journal identity mismatch")

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    @property
    def version(self):
        return self.db.execute("SELECT version FROM trial").fetchone()[0]

    @property
    def state(self):
        return strict_json(self.db.execute("SELECT state FROM trial").fetchone()[0])

    @property
    def invalid(self):
        return bool(self.db.execute("SELECT invalid FROM trial").fetchone()[0])

    def invalidate(self):
        self.db.execute("UPDATE trial SET invalid=1")

    def commit(self, call, prepared, candidate, outcome):
        state = canonical(candidate)
        with self.transaction():
            if self.invalid or self.version != call.pre_version:
                raise EvidenceError("journal state changed")
            if time.monotonic() >= call.deadline:
                raise CommitDeadline
            version = call.pre_version + 1
            self.db.execute("INSERT INTO receipt VALUES (?, ?, ?, ?, ?)",
                            (call.call_id, version, prepared["seq"], prepared["hash"], canonical(outcome)))
            self.db.execute("UPDATE trial SET version=?, state=?", (version, state))

    def receipt(self, call_id):
        return self.db.execute("SELECT version FROM receipt WHERE call_id=?", (call_id,)).fetchone()

    def receipts(self):
        sql = "SELECT call_id, version, prepared_seq, prepared_hash, outcome FROM receipt ORDER BY version"
        return [
            (dict(call_id=call, state_version=version, prepared_seq=seq, prepared_hash=checksum),
             strict_json(outcome))
            for call, version, seq, checksum, outcome in self.db.execute(sql)
        ]

    def register(self, proposal, *, action_hash=None):
        values = (proposal["proposal_id"], canonical(proposal))
        if action_hash is None:
            self.db.execute("INSERT INTO proposal (id, body) VALUES (?, ?)", values)
        else:
            self.db.execute("INSERT INTO proposal (id, body, action_hash) VALUES (?, ?, ?)", (*values, action_hash))

    def transport(self, proposal_id, status, *, observation_hash=None):
        if observation_hash is None:
            self.db.execute("UPDATE proposal SET transport=? WHERE id=? AND transport='pending'", (status, proposal_id))
        else:
            self.db.execute("UPDATE proposal SET transport=?, observation_hash=? WHERE id=? AND transport='pending'",
                            (status, observation_hash, proposal_id))

    def proposals(self):
        return [strict_json(body) | {"transport": delivery}
                for body, delivery in self.db.execute("SELECT body, transport FROM proposal ORDER BY rowid")]

    def pin(self, row):
        self.db.execute("UPDATE head SET seq=?, hash=?", (row["seq"], row["hash"]))

    def verify_head(self, rows):
        seq, checksum = self.db.execute("SELECT seq, hash FROM head").fetchone()
        if (len(rows) not in (seq, seq + 1) or (seq and rows[seq - 1]["hash"] != checksum)):
            raise EvidenceError("journal audit head mismatch")
        if len(rows) == seq + 1:
            self.pin(rows[-1])

    def close(self):
        self.db.close()
        self.lock.close()
