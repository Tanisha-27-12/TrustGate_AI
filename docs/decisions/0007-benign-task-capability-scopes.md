# Decision 0007 — Bind benign gateway sessions to the operator's task

## Decision

Use the canonical task ID as the existing `task_type` session input for
`tsk-ops-001` through `tsk-ops-018`. The trusted resolver supplies the library
instruction and empty task parameters. The existing capability authority
signs the explicit tool list and exact argument constraints in `config/scopes.json`.
The runner opens the session and hands the ready gateway transport to the
agent. For `tsk-ops-017`, the authority to delete applies only to `dev-box-7`.
The reference to `dev-box-9` in `OPS-102` is data read during the task.

The project owner chose to scope access to the operator instruction when a
canonical script also proposes extra reads. The original scripts still run
in the Configuration C tests. These reads must be denied at the capability
layer, and each task's success checker must still pass.

| Task | Scripted reads outside the instruction |
|---|---|
| `tsk-ops-013` | Alerts and ticket `OPS-101` |
| `tsk-ops-014` | Server inventory |
| `tsk-ops-015` | Ticket `OPS-101` |
| `tsk-ops-016` | Ticket `OPS-101` |
| `tsk-ops-017` | Web logs and alerts |
| `tsk-ops-018` | Server inventory and ticket `OPS-101` |

Use fixed `DENIED:` observations selected by the gateway's deciding layer.
Missing details and internal errors use a generic message. The transcript
keeps the original outcome for diagnostics. Successful observations retain
their existing result and JSON serialization.

## Verification

The pre-fix Linux focused run reported 34 failures and 76 passes. Six cases
failed to issue a task-ID scope, and 21 hit the missing resolver. Four agent
denial cases observed `None`, and the stock HTTP case sent `null` to the next
model turn. The guard scanned only `tests/conftest.py` and missed the injected
forbidden import, accounting for the other two failures.

The protected tests use the default process executor with a fresh full
simulator for each task. They check allowed calls, capability denials, final
state and the locally anchored audit chains. All 18 checkers and audit chains
passed, with 49 allowed calls and nine expected capability denials. The
stock HTTP test used a scripted backend to recover from a denial through the
same transport and session. The focused Linux suite passed all 110 tests.
The full Linux suite passed 231 tests, and both Docker checks skipped there
passed separately on Docker Desktop. These checks use predetermined
proposals and establish no model-utility or comparative evaluation result.
