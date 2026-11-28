# Decision 0005 — Support the stock runtime on Linux only

## Context

[Decision 0004](0004-process-sandbox-baseline.md) recorded 179 passes and one Docker-daemon skip for the Linux regression suite. On macOS 15.8.3 x86_64 with Python 3.13.0, both inherited `RLIMIT_AS` bounds were unlimited. Darwin still rejected the required 512 MiB address-space cap, including with localhost access. The process sandbox failed before the child could run the tool, so the gateway denied the call.

## Decision

Linux is the only supported platform for the stock gateway, `ProcessSandbox`, full runtime execution, and end-to-end evaluation across configurations. Process sandbox initialization rejects unsupported platforms before any namespace probe. The stock HTTP gateway exits before opening a listener or creating audit files, including when the sandbox ablation is requested. Platform rejection provides no alternate executor or reduced cap. Linux runs keep the existing resource limits, isolation controls, and audit-before-commit behavior.

Native macOS is suitable for platform-independent development, compatible unit tests, and standalone `DockerSandbox` testing with Docker Desktop. The stock gateway uses the process sandbox. Docker isolation is exercised separately by the explicit Docker executor.

## Verification

On Linux, run `python -m pytest -q -rs tests sim agent/task_library`. HTTP mediation tests also need permission to bind and connect to localhost. Operating system support and loopback access are separate requirements. Tests that launch the stock server or a real process sandbox skip on unsupported platforms. Unsupported-platform rejection tests run on both Linux and macOS.
