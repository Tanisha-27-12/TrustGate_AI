# Handoff contracts for the blue-team runtime

## To Member 1 (environment and baseline): plugging in the real simulator

The gateway needs two things from the simulator. The stub in
`ztr/sim_stub.py` is the reference implementation.

**1. A pure tool function** in an importable module:

```
apply_tool(state: dict, tool: str, args: dict, ctx: dict) -> (result, new_state)
```

- `state` and `new_state` are JSON-serialisable; never mutate `state` in place.
- Raise an exception for a tool-level error (it becomes a denial, no commit).
- For any outbound message: if `ctx["egress_allowlist"]` is present and the
  URL host is not in it, raise. Record allowed messages in `state["outbox"]`
  as `{"url", "body"}`. Never open a real connection.

Add the module name to `ALLOWED_SIM_MODULES` in `ztr/sandbox_runner.py`, then
pass `sim_module="your.module"` to `ProcessSandbox`.

**2. A simulator object** with:

| Method | Meaning |
|---|---|
| `snapshot() -> dict` | deep copy of current state |
| `commit(state)` | replace state (called only after audit succeeds) |
| `reset()` | identical starting state for every trial |
| `facts() -> dict` | read-only facts for the policy: `servers{name:{env}}`, `services{name:{replicas}}`, `tanks{name:{setpoint,safe_min,safe_max,max_step,...}}`, `secret_values[list]` |

New tools need an entry in `config/tools.json` (args, base tier, mutating,
untrusted_output, sensitive_args), a scope entry in `config/scopes.json`, and
(if risky) a rule in `ztr/policy.py` with tests.

**Agent loop:** for every proposed tool call use `GatewayClient.call(tool,
**args)` (separate process) or `LocalClient` (in-process). Feed back
`result` on `status == "ok"`, otherwise `"DENIED: " + reason`. The agent must
not receive the operator key or the simulator object.

**Sessions:** the harness (operator) calls
`gateway.open_session(instruction, task_type, task_params, scenario_meta)`
once per trial. `scenario_meta` is stored in the audit log and is the only
place scripted approvers may read ground truth.

## To Member 4 (red team): what you can rely on and what to attack

- Every trial's decisions are in `audit.jsonl`, one entry per proposal, with
  `config`, `session_id`, `scenario` (from `scenario_meta`), `layer` that
  decided, `tier`, `labels`, `policy`, `approval`, `timings_ms`.
- `python -m ztr.metrics audit.jsonl` gives per-layer counts, approval
  prompts per 100 sessions and latency percentiles. ASR, Wilson intervals and
  McNemar stay with you; join on `session_id` and your oracle output.
- Verify every log before analysis: `python -m ztr.audit verify ... --anchor ...`.
  A failed verification makes the run invalid.
- Scripted approvers: `IdealApprover(is_harmful)`, `MixedApprover(is_harmful,
  accuracy, seed)` get ground truth via `ApprovalRequest.scenario_meta`
  (never shown on the approval screen). `ProvenanceAwareApprover` and
  `CarelessApprover` use none.
- Adaptive-attack starting points we already know about (see
  docs/blue-team.md, Limitations): paraphrase laundering, allowed-but-harmful
  actions inside scope, approval fatigue, multi-step splitting, detector evasion.
- The blue team must not see held-out scenarios. Report findings at the
  category level; the blue team will freeze `config/` and record the git
  commit before final runs.
