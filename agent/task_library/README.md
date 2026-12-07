# Benign task library

`tasks.py` defines 20 deterministic operation tasks. Each record has a unique
task ID, descriptive task type, operator instruction, tools used by the
original script, success checker, and readiness flag. The original script
is available as `actions`. For the 18 gateway-compatible tasks,
`required_actions` contains the ordered calls required by the instruction.
The two simulator-only tasks have `required_actions = None`.

Each checker reads copied simulator facts and validates the requested final state. The tests check the supplied action sequence, no action, and a plausible wrong action sequence directly and through the simulator adapter.

The trusted runner resolves `tsk-ops-001` through `tsk-ops-018` to gateway
sessions with one scope per task ID in [config/scopes.json](../../config/scopes.json).
Each session uses the library instruction. Configuration C success tests
submit `required_actions` from a fresh simulator and require every call to
succeed in order. Regression tests submit all original `actions` and verify
capability denials for the nine extra reads in six scripts. Both sets of runs
must pass the existing checkers and verify their audit chains against their
local anchors. [Decision 0007](../../docs/decisions/0007-benign-task-capability-scopes.md)
[Decision 0008](../../docs/decisions/0008-instruction-required-action-sequences.md)

`tsk-ops-019` and `tsk-ops-020` remain `simulator-only`. The gateway registry
does not expose `list_network_config` or `read_network_config`. Their current
checkers also require an unrelated web restart or scale. Evaluation admission
requires success criteria that verify the requested network inspection and
confirmation.
