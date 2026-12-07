from copy import deepcopy
from threading import Lock, Thread
from uuid import uuid4
import subprocess

class Busy(Exception):
    pass


class Jobs:
    """One comparison at a time. Accepted keys remain bound until server restart."""
    def __init__(self, execute):
        self.execute = execute
        self.lock = Lock()
        self.jobs = {}
        self.keys = {}
        self.active = False

    def get(self, identifier):
        with self.lock:
            return deepcopy(self.jobs.get(identifier))

    def by_key(self, key):
        with self.lock:
            match = self.keys.get(key)
            return deepcopy(self.jobs[match[1]]) if match else None

    def start(self, request):
        with self.lock:
            key = request["key"]
            if key in self.keys:
                old, identifier = self.keys[key]
                if old != request:
                    raise ValueError("This key already belongs to another comparison.")
                return deepcopy(self.jobs[identifier])
            if self.active or len(self.jobs) >= 64:
                raise Busy("Comparison busy or session history full (64 comparisons).")
            self.active = True
            identifier = str(uuid4())
            job = dict(id=identifier, scenario=request["scenario"], proposal=request["proposal"],
                       status="running", arms={a: {"status": "queued"} for a in request["configurations"]})
            self.keys[key] = (deepcopy(request), identifier)
            self.jobs[identifier] = job
            Thread(target=self._work, args=(identifier, request), daemon=True).start()
            return deepcopy(job)

    def _work(self, identifier, request):
        job = self.jobs[identifier]
        try:
            for arm in request["configurations"]:
                with self.lock:
                    job["arms"][arm] = {"status": "running"}
                try:
                    result = self.execute(arm, request)
                except subprocess.TimeoutExpired:
                    result = dict(status="unknown", error="Execution timed out. Outcome unknown.")
                except (OSError, ValueError, RuntimeError):
                    result = dict(status="unknown", error="Isolated run unavailable or evidence unreadable. Outcome unknown.")
                with self.lock:
                    job["arms"][arm] = result
                    if result["status"] != "completed":
                        for pending in job["arms"].values():
                            if pending["status"] == "queued":
                                pending["status"] = "not started"
                        break
        finally:
            with self.lock:
                job["status"] = "completed" if all(r["status"] == "completed" for r in job["arms"].values()) else "incomplete"
                self.active = False
