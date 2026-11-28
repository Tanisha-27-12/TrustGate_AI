# Decision 0004 — Preserve sandbox limits and verify the Linux process path

## Context

On macOS 15.8.3 x86_64 with Python 3.13.0, `RLIMIT_AS` was inherited as unlimited. Setting both bounds to 536,870,912 bytes raised `ValueError: current limit exceeds maximum limit` even with loopback enabled. Independent CPU, file-descriptor, and core-dump limit assignments succeeded. The original `preexec_fn` hid the failed control from the gateway, and the stock HTTP read was denied. Darwin can reject an address-space cap below the current VM map size. `RLIMIT_DATA` also rejected the 512 MiB setting on this host. [Apple XNU resource-limit implementation](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/kern/kern_resource.c)

## Decision

Keep the address-space cap and apply the stricter of the configured cap and the inherited limits. Report setup failures before the runner starts, and use Linux for the stock baseline when macOS rejects the cap. Keep the stock gateway on the process executor. Restrict the explicit Docker executor to read-only mounts of the runner and simulator source files.

## Verification

Debian 13.8 x86_64 on Linux 6.10.14-linuxkit with Python 3.12.16 passed the focused suite with 48 passes and the full suite with 179 passes, including all 38 simulator and task-library cases. The Linux run verified the resource limits, wall-clock timeout, Python socket blocking, and the raw Linux network namespace probe. The Docker test skipped in that run because the daemon socket was unavailable in the test environment. It passed separately through Docker Desktop using `python:3.12-slim`, with a reachable internal bridge control and a blocked raw probe under `--network none`.
