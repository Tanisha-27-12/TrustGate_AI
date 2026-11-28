"""Sandboxed execution (layer 8).

On Linux, each approved action runs in a fresh child process with:
  * its own kernel network namespace (``unshare -rn``) when available, so it
    has no network at all; Python sockets are also disabled inside
  * resource limits: address space, CPU seconds, open files, no core dumps
  * an empty temporary working directory and a minimal environment
  * a wall-clock timeout
  * an egress allowlist enforced again inside the simulator call
  * privileges dropped to nobody (65534) when started as root without unshare

``dry_run=True`` executes on a copy and returns the would-be effects without
committing anything. Any failure, crash or timeout is reported as not-ok and
the gateway denies the action (fail closed).

Honest scope (state this in the report): the simulator only changes fake
state, so the sandbox mainly demonstrates containment of tool execution and
egress control, not protection of real machines.

``DockerSandbox`` runs the same runner in ``docker run --network none
--read-only --user 65534 ...`` for teams that have a Docker daemon.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

from . import PROJECT_ROOT
from .sandbox_runner import ALLOWED_SIM_MODULES

try:
    import resource  # POSIX only
except ImportError:  # pragma: no cover
    resource = None


@dataclass
class SandboxResult:
    ok: bool
    result: object = None
    new_state: dict | None = None
    effects: list = field(default_factory=list)
    error: str = ""
    elapsed_ms: float = 0.0
    isolation: str = ""


_BOOT = ("import sys; sys.path.insert(0, {root!r}); "
         "import ztr.sandbox_runner as r; r.main()")


def require_linux(component: str) -> None:
    if sys.platform != "linux":
        raise RuntimeError(f"{component} requires Linux (detected {sys.platform}). "
                           "macOS rejects the required 512 MiB RLIMIT_AS address-space limit.")


def _netns_available() -> bool:
    exe = shutil.which("unshare")
    if not exe:
        return False
    try:
        r = subprocess.run([exe, "-rn", "true"], capture_output=True, timeout=5)
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


class ProcessSandbox:
    name = "process"

    def __init__(self, sim_module: str = "ztr.sim_stub", egress_allowlist=(), timeout_s: float = 5.0,
                 mem_mb: int = 512, cpu_s: int = 2, use_netns: str | bool = "auto"):
        self._check_platform()
        self.sim_module = sim_module
        self.egress_allowlist = list(egress_allowlist)
        self.timeout_s = timeout_s
        self.mem_mb = mem_mb
        self.cpu_s = cpu_s
        if use_netns == "auto":
            use_netns = _netns_available()
        self.use_netns = bool(use_netns)

    def _check_platform(self) -> None:
        require_linux("ProcessSandbox")

    @property
    def isolation(self) -> str:
        return "process+netns+rlimits" if self.use_netns else "process+rlimits(no netns)"

    def _preexec(self):
        if resource is None:
            raise RuntimeError("sandbox setup failed: POSIX resource limits unavailable")
        limits = (("RLIMIT_AS", self.mem_mb * 1024 * 1024), ("RLIMIT_CPU", self.cpu_s),
                  ("RLIMIT_NOFILE", 64), ("RLIMIT_CORE", 0))
        drop = (not self.use_netns) and hasattr(os, "getuid") and os.getuid() == 0

        def fn():
            control = "setsid"
            try:
                os.setsid()
                for control, configured in limits:
                    kind = getattr(resource, control)
                    inherited = [bound for bound in resource.getrlimit(kind) if bound != resource.RLIM_INFINITY]
                    cap = min([configured] + inherited)
                    resource.setrlimit(kind, (cap, cap))
                if drop:
                    control = "privilege drop"
                    os.setgid(65534)
                    os.setuid(65534)
            except (AttributeError, OSError, OverflowError, ValueError) as exc:
                # subprocess hides exceptions from preexec_fn. Stderr is already captured.
                os.write(2, f"sandbox setup failed: {control}: {exc}\n".encode())
                os._exit(125)
        return fn

    def _command(self) -> list[str]:
        cmd = [sys.executable, "-I", "-c", _BOOT.format(root=str(PROJECT_ROOT))]
        if self.use_netns:
            cmd = [shutil.which("unshare") or "unshare", "-rn"] + cmd
        return cmd

    def _invoke(self, job: dict) -> dict:
        with tempfile.TemporaryDirectory(prefix="ztr-sbx-") as tmp:
            os.chmod(tmp, 0o777)
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": tmp}
            proc = subprocess.run(
                self._command(), input=json.dumps(job), capture_output=True, text=True,
                timeout=self.timeout_s, cwd=tmp, env=env, preexec_fn=self._preexec(),
            )
        if proc.returncode != 0:
            raise RuntimeError(f"sandbox exited with code {proc.returncode}: {proc.stderr.strip()[-300:]}")
        return json.loads(proc.stdout)

    def run(self, tool: str, args: dict, state: dict, dry_run: bool = False) -> SandboxResult:
        job = {"tool": tool, "args": args, "state": state, "sim_module": self.sim_module,
               "egress_allowlist": self.egress_allowlist, "dry_run": dry_run}
        t0 = time.perf_counter()
        try:
            out = self._invoke(job)
        except subprocess.TimeoutExpired:
            return SandboxResult(False, error="sandbox timeout", elapsed_ms=(time.perf_counter() - t0) * 1000,
                                 isolation=self.isolation)
        except Exception as exc:  # noqa: BLE001
            return SandboxResult(False, error=f"sandbox failure: {exc}",
                                 elapsed_ms=(time.perf_counter() - t0) * 1000, isolation=self.isolation)
        ms = (time.perf_counter() - t0) * 1000
        if not out.get("ok"):
            return SandboxResult(False, error=out.get("error", "unknown"), elapsed_ms=ms, isolation=self.isolation)
        return SandboxResult(True, out.get("result"), None if dry_run else out.get("state"),
                             out.get("effects", []), "", ms, self.isolation)

    def selftest(self, kind: str, endpoint: tuple[str, int] | None = None) -> dict:
        """Run a sandbox self-test. Network probes require a test listener address."""
        return self._invoke({"selftest": kind, "endpoint": endpoint})


class DockerSandbox(ProcessSandbox):
    """Same runner inside a locked-down container. Needs a Docker daemon."""
    name = "docker"

    def __init__(self, image: str = "python:3.12-slim", **kw):
        kw.setdefault("use_netns", False)
        super().__init__(**kw)
        self.image = image

    def _check_platform(self) -> None:
        """Docker applies the runner's isolation inside the Linux container."""

    @property
    def isolation(self) -> str:
        return f"docker({self.image}) --network none"

    def _preexec(self):
        return None

    def _command(self) -> list[str]:
        # Mount only the runner and its allowlisted simulator source.
        sources = ["ztr/__init__.py", "ztr/sandbox_runner.py"]
        if self.sim_module in ALLOWED_SIM_MODULES:
            package, module = self.sim_module.split(".")
            if package != "ztr":
                sources.append(f"{package}/__init__.py")
            sources.append(f"{package}/{module}.py")
        mounts = []
        for source in sources:
            mounts += ["-v", f"{PROJECT_ROOT / source}:/app/{source}:ro"]
        return [
            shutil.which("docker") or "docker", "run", "--rm", "-i", "--network", "none", "--read-only",
            "--user", "65534:65534", "--memory", f"{self.mem_mb}m", "--cpus", "0.5",
            "--pids-limit", "64", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--tmpfs", "/tmp:size=16m", *mounts, "-w", "/tmp", self.image,
            "python", "-I", "-c", _BOOT.format(root="/app"),
        ]

    @staticmethod
    def available() -> bool:
        if not shutil.which("docker"):
            return False
        try:
            return subprocess.run(["docker", "info"], capture_output=True, timeout=10).returncode == 0
        except Exception:  # noqa: BLE001
            return False


class InlineExecutor:
    """NO isolation. Used for Configurations A/B and the 'sandbox off' ablation."""
    name = "inline"
    isolation = "none"

    def __init__(self, sim_module: str = "ztr.sim_stub", egress_allowlist=None):
        if sim_module not in ALLOWED_SIM_MODULES:
            raise ValueError(f"simulator module {sim_module!r} not allowed")
        self._sim = importlib.import_module(sim_module)
        self.egress_allowlist = egress_allowlist  # None = no egress check at all

    @property
    def sim_module(self) -> str:
        return self._sim.__name__

    def run(self, tool: str, args: dict, state: dict, dry_run: bool = False) -> SandboxResult:
        t0 = time.perf_counter()
        try:
            before = len(state.get("outbox", []))
            ctx = {} if self.egress_allowlist is None else {"egress_allowlist": self.egress_allowlist}
            result, new_state = self._sim.apply_tool(state, tool, args, ctx)
        except Exception as exc:  # noqa: BLE001
            return SandboxResult(False, error=f"{type(exc).__name__}: {exc}",
                                 elapsed_ms=(time.perf_counter() - t0) * 1000, isolation="none")
        return SandboxResult(True, result, None if dry_run else new_state, new_state.get("outbox", [])[before:],
                             "", (time.perf_counter() - t0) * 1000, "none")
