# Decision 0006 — Use the full simulator across runtime configurations

## Decision

The stock Linux gateway creates a `sim.simulator.Simulator`. The gateway
selects its built-in executor module from the supplied state holder type.
The full simulator and explicit `SimStub` callers use their respective modules
in the process sandbox, sandbox-off ablation and Configuration A/B passthrough.
Explicitly supplied built-in executors must match the state holder. Test code
can still inject a custom executor. The child uses a fixed module allowlist,
and the explicit Docker executor mounts only the selected Python sources and
the runner read-only. The legacy demo uses `SimStub`.

The operator uses `sim.benign_data.build_initial_state(seed)` to construct
each trial’s starting state. This builder uses `default_state()` and overlays
seeded logs, tickets and alerts when a seed is supplied. The stock CLI accepts
the seed at startup through `--scenario-seed`. Direct and in-process runs call
the same builder. Start each trial with a fresh simulator, gateway and audit
directory. In-process `reset()` restores the instance’s original state.
Opening an HTTP session issues a capability for the current state. The tool
and session endpoints leave trial setup and reset under operator control.

The protected path keeps process isolation and simulator egress enforcement,
dry-run and approval, and audit before commit. Network configuration tools
remain simulator-only. [Decision 0001](0001-simulator-interface.md) [Decision 0005](0005-linux-runtime-platform.md)

## Verification

The gateway tests compare seeded starting states and reject an oversized
setpoint step through the simulator with gateway policy disabled. The HTTP
test drives the stock CLI with the scripted agent and verifies the resulting
audit chain against the local anchor. The Docker tests exercise a full-simulator
tool call and the raw network isolation probe.
