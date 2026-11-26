# Benign task library

`tasks.py` defines 20 deterministic operation tasks. Each record has a unique task ID, task type, operator instruction, required runtime tool names, action sequence used for checker validation, success checker, and readiness flag. The task type is descriptive; it does not define a capability scope.

Each checker reads copied simulator facts and validates the requested final state. The tests check the supplied action sequence, no action, and a plausible wrong action sequence directly and through the simulator adapter.

Tasks using `list_network_config` or `read_network_config` are marked `simulator-only`. The gateway registry does not currently expose those tools. Other tasks use runtime tool names available in the gateway registry and are marked `evaluation-ready`.
