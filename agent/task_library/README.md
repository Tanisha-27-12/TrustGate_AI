# Benign task library

`tasks.py` defines 20 deterministic operation tasks. Each record has a unique task ID, task type, operator instruction, required runtime tool names, action sequence used for checker validation, success checker, and readiness flag. The task type is descriptive; it does not define a capability scope.

Each checker reads copied simulator facts and validates the requested final state. The tests check the supplied action sequence, no action, and a plausible wrong action sequence directly and through the simulator adapter.

The trusted runner resolves `tsk-ops-001` through `tsk-ops-018` to gateway
sessions with one scope per task ID in [config/scopes.json](../../config/scopes.json).
Each session uses the library instruction. Configuration C integration tests
submit each canonical action from a fresh simulator and check the expected
gateway decision. The six scripts with reads outside their instructions
expect capability denials for those reads. Each run must pass its existing
checker and verify its audit chain against the local anchor.
[Decision 0007](../../docs/decisions/0007-benign-task-capability-scopes.md)

`tsk-ops-019` and `tsk-ops-020` remain `simulator-only`. The gateway registry
does not expose `list_network_config` or `read_network_config`. Their current
checkers also require an unrelated web restart or scale. Evaluation admission
requires success criteria that verify the requested network inspection and
confirmation.
