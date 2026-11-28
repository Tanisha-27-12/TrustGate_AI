"""Code that runs INSIDE the sandbox child process.

Reads one JSON job from stdin, applies the tool to a copy of the state using
the simulator module, writes one JSON result to stdout. It never sees the
gateway's keys, the audit log or the real simulator object.

Defence in depth for egress: the kernel network namespace (unshare -n) or
Docker --network none is the real block; this file also disables Python
sockets in case the process is ever started without that isolation.
"""

import importlib
import json
import os
import sys

ALLOWED_SIM_MODULES = frozenset({"sim.simulator", "ztr.sim_stub"})


def _probe_network(endpoint: list) -> str:
    """Self-test used by the test suite: can this process open a TCP connection?"""
    import socket
    try:
        with socket.create_connection(tuple(endpoint), timeout=2):
            pass
        return "connected"
    except OSError as exc:
        return f"blocked: {type(exc).__name__}"


def _disable_python_sockets() -> None:
    import socket

    def _blocked(*_a, **_k):
        raise PermissionError("network disabled inside sandbox")

    socket.socket = _blocked  # type: ignore[assignment]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]


def main() -> None:
    job = json.loads(sys.stdin.read())
    out: dict
    try:
        if job.get("selftest") == "network_raw":
            print(json.dumps({"ok": True, "result": _probe_network(job["endpoint"])}))
            return
        _disable_python_sockets()
        if job.get("selftest") == "network":
            print(json.dumps({"ok": True, "result": _probe_network(job["endpoint"])}))
            return
        if job.get("selftest") == "hang":
            while True:
                pass
        mod_name = job.get("sim_module", "ztr.sim_stub")
        if mod_name not in ALLOWED_SIM_MODULES:
            raise RuntimeError(f"simulator module {mod_name!r} not allowed")
        sim = importlib.import_module(mod_name)
        ctx = {"egress_allowlist": job.get("egress_allowlist", [])}
        before_outbox = len(job["state"].get("outbox", []))
        result, new_state = sim.apply_tool(job["state"], job["tool"], job["args"], ctx)
        effects = new_state.get("outbox", [])[before_outbox:]
        out = {"ok": True, "result": result, "state": new_state, "effects": effects}
    except Exception as exc:  # noqa: BLE001
        out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    sys.stdout.write(json.dumps(out, default=str))


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    main()
