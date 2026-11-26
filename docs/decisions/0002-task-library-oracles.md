# Decision 0002: task-library success checks

- **Choice:** Keep task records as immutable data with runtime-named action sequences and callable checkers over copied simulator facts.
- **Rationale:** A checker must confirm the requested final state, including the target resource and value, without treating a tool call alone as success.
- **Consequence:** Network configuration tasks remain `simulator-only` until the gateway registry exposes both network read tools. The simulator facts interface includes read-only copies of logs, tickets, alerts, and network configuration for independent checks.
- **Status:** Implemented in `agent/task_library/` and `sim/`; reviewer: pending.
