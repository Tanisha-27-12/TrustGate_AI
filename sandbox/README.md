# Sandbox

The stock gateway uses `ProcessSandbox` to run `sim.simulator` tools in a fresh Python child. The child receives the operator-selected module, synthetic state, arguments, and the egress allowlist over stdin. Its fixed module allowlist contains `sim.simulator` and `ztr.sim_stub`. Allowed `http_post` actions record an outbox entry without delivering traffic. A dry-run returns a preview and no state to commit. The gateway denies setup failures, tool errors, and timeouts, and commits successful state only after the audit append.

## Process controls

- The default limits are 512 MiB of address space (`RLIMIT_AS`), two CPU seconds, 64 file descriptors, zero core-dump bytes, and five seconds of wall time. Each resource limit uses the smallest of the configured cap and the inherited finite soft and hard limits. A setup failure identifies the failed control and exits before the tool runner starts.
- The child starts in an empty temporary directory with a minimal environment. In the process mode without a network namespace, a root launcher drops UID and GID to `65534`.
- On Linux, the process attempts `unshare -rn` when available. The runner also disables Python sockets for tool calls. Without `unshare`, Python socket blocking is the available network control and the isolation label records `no netns`.

Linux is the only supported platform for `ProcessSandbox` and the stock gateway. Both reject unsupported hosts before probing isolation or starting the HTTP service. On macOS 15.8.3 x86_64, Darwin rejected the required 512 MiB `RLIMIT_AS` setting with an unlimited inherited limit. The stock gateway uses `ProcessSandbox`, and platform rejection ends startup with an error. [Decision 0005](../docs/decisions/0005-linux-runtime-platform.md)

## Docker controls

`DockerSandbox` is an explicit executor. It starts the same runner with `--network none`, a read-only filesystem, UID/GID `65534`, and container resource limits. Its read-only mounts contain only the runner and selected simulator sources. Both variants mount `ztr/__init__.py` and `ztr/sandbox_runner.py`. The full simulator adds `sim/__init__.py` and `sim/simulator.py`. The stub adds `ztr/sim_stub.py`. The standalone tests execute a full-simulator setpoint call and compare a raw probe on an internal Docker bridge with the same probe under `--network none`.

## Verification

Run the following from the repository root on Linux with dependencies from `requirements-dev.txt` installed. HTTP mediation and process socket probes require localhost access independently of OS support.

```bash
python -m pytest -q -rs tests/test_sandbox.py tests/test_gateway.py tests/test_server_mediation.py sim/test_benign_data.py
python -m pytest -q -rs tests sim agent/task_library
git diff --check
```

The Python socket test uses a local listener and a raw same-network control. The Linux namespace test uses the same listener with Python socket blocking disabled. The namespace and Docker probes report a skip when their respective facilities are unavailable.

On native macOS, run compatible tests with the same pytest command. With Docker Desktop running, use this command for the standalone Docker checks.

```bash
python -m pytest -q -rs tests/test_sandbox.py::test_docker_backend_blocks_network tests/test_sandbox.py::test_docker_backend_executes_full_simulator
```
