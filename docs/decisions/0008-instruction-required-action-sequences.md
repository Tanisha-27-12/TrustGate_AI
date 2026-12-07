# Decision 0008 — Record instruction-required task actions

Expose `Task.required_actions` for the 18 gateway-compatible benign tasks.
Tasks `tsk-ops-001` through `tsk-ops-012` reuse their original `actions`.
Tasks `tsk-ops-013` through `tsk-ops-018` specify the ordered calls from their
instructions, omitting the nine extra reads identified in Decision 0007.
These sequences are task data independent of capability scopes. The two
simulator-only tasks leave `required_actions` unset.
[Decision 0007](0007-benign-task-capability-scopes.md)

The Configuration C success tests require the 49 instruction-required calls
to succeed in order, with all 18 checkers passing and each audit log matching
its local anchor. The original 58-call regression still tests the nine
capability denials. The pre-fix focused Linux run had 37 failures for the
missing `Task.required_actions` field and 78 passes.
