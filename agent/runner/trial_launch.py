"""Disposable Linux supervisor for a hosted trial."""

from __future__ import annotations

import ctypes
import errno
import os
import re
import signal
import socket
import stat
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from agent.runner.trial_ipc import TrialIPC

ROOT = Path(__file__).resolve().parents[2]
RUNNER_ID = 61001
AGENT_ID = 61002
AGENT_ENV = {"LANG": "C.UTF-8"}
RUNNER_ENV = {"LANG": "C.UTF-8", "PATH": os.defpath}
STARTUP_TIMEOUT = 10
SUPERVISOR_TIMEOUT = 150
_AGENT_READY = {"ready": True}

_PR_SET_PDEATHSIG = 1
_PR_CAPBSET_DROP = 24
_PR_SET_NO_NEW_PRIVS = 38
# KILL, SETGID, SETUID and SETPCAP, respectively.
_SUPERVISOR_CAPS = (1 << 5) | (1 << 6) | (1 << 7) | (1 << 8)


def _status(pid):
    return dict(line.split(":\t", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines()
                if ":\t" in line)


def _readonly_source():
    if any(not os.statvfs(path).f_flag & os.ST_RDONLY for path in ("/", ROOT)):
        raise ValueError("read-only mounts required")
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        _, _, _, _, encoded_mount, options, *_ = line.split()
        mount = Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), encoded_mount))
        if mount.is_relative_to(ROOT) and "ro" not in options.split(","):
            raise ValueError("writable source submount")


def _verify_identity(pid, identity):
    status = _status(pid)
    if (any(status[field].split() != [str(identity)] * 4 for field in ("Uid", "Gid"))
            or status["Groups"].strip()
            or any(int(status["Cap" + field], 16) for field in ("Inh", "Prm", "Eff", "Bnd", "Amb"))
            or status["NoNewPrivs"] != "1"):
        raise ValueError("unexpected child privileges")
    return status


def _require_supervisor():
    if sys.platform != "linux" or os.geteuid() != 0 or len(os.listdir("/proc/self/task")) != 1:
        raise ValueError("Linux supervisor required")
    capabilities = int(_status("self")["CapEff"], 16)
    if capabilities & _SUPERVISOR_CAPS != _SUPERVISOR_CAPS:
        raise ValueError("supervisor capabilities unavailable")
    _readonly_source()


def _prctl(libc, operation, value):
    if libc.prctl(operation, ctypes.c_ulong(value), 0, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def _start(command, identity, *, env, **options):
    libc = ctypes.CDLL(None, use_errno=True)
    last_cap = int(Path("/proc/sys/kernel/cap_last_cap").read_text())
    supervisor = os.getpid()

    def drop_privileges():
        _prctl(libc, _PR_SET_NO_NEW_PRIVS, 1)
        for capability in range(last_cap + 1):
            _prctl(libc, _PR_CAPBSET_DROP, capability)
        os.setgroups([])
        os.setresgid(identity, identity, identity)
        os.setresuid(identity, identity, identity)
        _prctl(libc, _PR_SET_PDEATHSIG, signal.SIGKILL)
        if os.getppid() != supervisor:
            os._exit(1)

    # The supervisor checks that it is single-threaded before using preexec_fn.
    return subprocess.Popen(command, cwd=ROOT, env=env, close_fds=True, start_new_session=True,
                            preexec_fn=drop_privileges, **options)


def _agent_command():
    script = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
              "from agent.runner.trial_launch import bootstrap; bootstrap()")
    return [sys.executable, "-I", "-B", "-S", "-c", script, str(ROOT)]


def _runner_command():
    script = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
              "from agent.runner.trial_live import worker; sys.exit(worker(sys.argv[1:]))")
    return [sys.executable, "-I", "-B", "-S", "-c", script, str(ROOT)]


def _restrict_agent():
    library = ctypes.CDLL("libseccomp.so.2")
    library.seccomp_init.argtypes = [ctypes.c_uint32]
    library.seccomp_init.restype = ctypes.c_void_p
    library.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    library.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    library.seccomp_load.argtypes = [ctypes.c_void_p]
    library.seccomp_release.argtypes = [ctypes.c_void_p]

    allow, deny = 0x7FFF0000, 0x00050000 | errno.EPERM
    rules = library.seccomp_init(allow)
    if not rules:
        raise ValueError("seccomp initialization failed")
    try:
        # Block socket creation and other ways to acquire an independent connection.
        for name in (b"socket", b"socketpair", b"socketcall", b"io_uring_setup", b"io_uring_enter",
                     b"io_uring_register", b"pidfd_getfd", b"clone", b"clone3", b"fork", b"vfork",
                     b"execve", b"execveat", b"unshare", b"setns"):
            syscall = library.seccomp_syscall_resolve_name(name)
            if syscall < 0 and name in {b"socketcall", b"fork", b"vfork"}:
                continue  # These syscalls have no entry on some native ABIs.
            if syscall < 0 or library.seccomp_rule_add(rules, deny, syscall, 0) != 0:
                raise ValueError("seccomp rule failed")
        if library.seccomp_load(rules) != 0:
            raise ValueError("seccomp load failed")
    finally:
        library.seccomp_release(rules)


def bootstrap(entry=None):
    """Verify effective controls before importing the trial agent."""
    _readonly_source()
    status = _verify_identity("self", AGENT_ID)
    for fd in (0, 1):
        if not stat.S_ISFIFO(os.fstat(fd).st_mode):
            raise ValueError("agent IPC requires pipes")
    fds = {int(fd) for fd in os.listdir("/proc/self/fd") if os.path.exists(f"/proc/self/fd/{fd}")}
    if fds != {0, 1, 2} or not stat.S_ISCHR(os.fstat(2).st_mode):
        raise ValueError("unexpected agent descriptors")
    _restrict_agent()
    filtered = _verify_identity("self", AGENT_ID)
    if (filtered["Seccomp"] != "2"
            or int(filtered["Seccomp_filters"]) != int(status["Seccomp_filters"]) + 1):
        raise ValueError("agent filter unavailable")
    for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
        try:
            with socket.socket(family):
                pass
        except PermissionError as error:
            if error.errno == errno.EPERM:
                continue
            raise
        raise ValueError("agent socket creation permitted")
    TrialIPC(0, 1).send(_AGENT_READY, time.monotonic() + STARTUP_TIMEOUT)
    if entry is None:
        from agent.runner.trial_agent import main

        sys.argv[1:] = ["--isolated-model-proxy"]
        entry = main
    entry()


def _stop(child):
    if child.poll() is None:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    child.wait()


def _watch(runner, agent, control):
    deadline = time.monotonic() + SUPERVISOR_TIMEOUT
    reported = False
    while runner.poll() is None:
        if not reported and (status := agent.poll()) is not None:
            try:
                control.sendall(b"\x00" if status == 0 else b"\x01")
            except BrokenPipeError:
                pass
            reported = True
        if time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(runner.args, SUPERVISOR_TIMEOUT)
        time.sleep(0.02)
    return runner.returncode


def launch(runner_args, *, runner_command=None):
    """Start one verified agent and one unprivileged trusted runner."""
    try:
        _require_supervisor()
        agent = _start(_agent_command(), AGENT_ID, env=AGENT_ENV, bufsize=0,
                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        with agent:
            try:
                read_fd, write_fd = agent.stdout.fileno(), agent.stdin.fileno()
                ipc = TrialIPC(read_fd, write_fd)
                if ipc.receive(time.monotonic() + STARTUP_TIMEOUT) != _AGENT_READY:
                    raise ValueError("invalid bootstrap reply")
                if _verify_identity(agent.pid, AGENT_ID)["Seccomp"] != "2":
                    raise ValueError("agent filter unavailable")
                parent, control = socket.socketpair()
                with parent, control:
                    inherited = (read_fd, write_fd, control.fileno())
                    command = [*(runner_command or _runner_command()), *map(str, inherited), *runner_args]
                    with _start(command, RUNNER_ID, env=RUNNER_ENV, stdin=subprocess.DEVNULL,
                                pass_fds=inherited) as runner:
                        try:
                            control.close()
                            agent.stdin.close()
                            agent.stdout.close()
                            return _watch(runner, agent, parent)
                        finally:
                            _stop(runner)
            finally:
                _stop(agent)
    except subprocess.TimeoutExpired:
        print("supervisor_timeout", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, EOFError, subprocess.SubprocessError):
        print("isolation_unavailable", file=sys.stderr)
        return 1


@dataclass
class TrialChannel:
    """Agent pipe ends held by the trusted runner after supervisor verification."""

    input_pipe: BinaryIO
    output_pipe: BinaryIO
    control: socket.socket

    @classmethod
    def from_supervisor(cls, read_fd, write_fd, control_fd):
        if min(read_fd, write_fd, control_fd) < 3 or len({read_fd, write_fd, control_fd}) != 3:
            raise ValueError("invalid inherited descriptors")
        control = socket.socket(fileno=control_fd)
        try:
            peer = control.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            pid, uid, _ = struct.unpack("3i", peer)
            if uid != 0 or pid != os.getppid():
                raise ValueError("unverified supervisor")
            _verify_identity("self", RUNNER_ID)
            _readonly_source()
            if any(not stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (read_fd, write_fd)):
                raise ValueError("invalid inherited pipes")
            for fd in (read_fd, write_fd, control_fd):
                os.set_inheritable(fd, False)
            return cls(os.fdopen(read_fd, "rb", buffering=0), os.fdopen(write_fd, "wb", buffering=0), control)
        except (OSError, ValueError, KeyError):
            control.close()
            raise

    def confirm_exit(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("trial deadline expired")
        self.control.settimeout(remaining)
        if self.control.recv(1) != b"\x00":
            raise ValueError("invalid child exit")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.output_pipe.close()
        self.input_pipe.close()
        self.control.close()
