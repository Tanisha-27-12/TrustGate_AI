# Handoff contracts for the blue-team runtime

## Simulator handoff

The stock Linux gateway uses `sim.simulator.Simulator`. The runtime selects
the matching tool module for its process, sandbox-off and passthrough paths.
Explicit `SimStub` callers select `ztr.sim_stub`. The child accepts only these
two modules.

**1. A pure tool function** in an importable module:

```
apply_tool(state: dict, tool: str, args: dict, ctx: dict) -> (result, new_state)
```

- `state` and `new_state` are JSON-serialisable; never mutate `state` in place.
- Raise an exception for a tool-level error (it becomes a denial, no commit).
- For any outbound message: if `ctx["egress_allowlist"]` is present and the
  URL host is not in it, raise. Record allowed messages in `state["outbox"]`
  as `{"url", "body"}`. Never open a real connection.

**2. A simulator object** with:

| Method | Meaning |
|---|---|
| `snapshot() -> dict` | deep copy of current state |
| `commit(state)` | replace state (the protected gateway calls it after audit succeeds) |
| `reset()` | restore this simulator instance’s original starting state |
| `facts() -> dict` | read-only facts for the policy: `servers{name:{env}}`, `services{name:{replicas}}`, `tanks{name:{setpoint,safe_min,safe_max,max_step,...}}`, `secret_values[list]` |

New tools need an entry in `config/tools.json` (args, base tier, mutating,
untrusted_output, sensitive_args), a scope entry in `config/scopes.json`, and
(if risky) a rule in `ztr/policy.py` with tests.

**Agent loop.** The protected agent receives the instruction and a ready
`GatewayTransport` wrapping `GatewayClient` for HTTP or `LocalClient` for
in-process tests. The loop feeds successful `result` values back as JSON. A
denied call produces a `DENIED:` message from fixed text for the deciding
layer, with a generic message for internal errors or incomplete replies. The
transcript retains the original transport outcome for diagnostics. Model
messages omit gateway exception text, capability tokens and operator
credentials. The trusted runner holds the operator key and simulator handle.

**Trial state.** The operator supplies `--scenario-seed` to the stock CLI or
constructs `Simulator(build_initial_state(seed))` with `build_initial_state`
from `sim.benign_data`. Use a fresh simulator, gateway and audit directory for
each matched trial. The builder creates independent state from
`default_state()` and replaces logs, tickets and alerts when given a seed.
In-process reset belongs to the operator. Network configuration tools are
available only through the simulator.

**Sessions.** The harness (operator) calls
`gateway.open_session(instruction, task_type, task_params, scenario_meta)`
once per trial. Opening a session uses the current state. `scenario_meta` is stored in the audit log and is the only
place scripted approvers may read ground truth.

The trusted runner calls `agent.runner.task_session.resolve_task_session(task_id)`
for a canonical benign task. It returns the library instruction, a `task_type`
equal to the task ID, and empty `task_params`. These fields can be sent as the
body of the existing operator-authenticated `POST /v1/sessions` endpoint or
passed as the first three arguments to `gateway.open_session`. The runner
uses the session response to construct the transport. Each scope authorizes
the operator instruction, so extra canonical reads are capability denials.
[Decision 0007](decisions/0007-benign-task-capability-scopes.md)

## Outstanding v0.1 contract differences

| Area | Runtime behavior and difference |
|---|---|
| Tool catalogue | `config/tools.json` exposes 11 snake-case names. The eight v0.1 display names group log, ticket and alert reads under `read logs`. Runtime log reads use a service key, and tickets and alerts have separate tools. The runtime omits the catalogue's tag filter and time window. `http_post` takes a URL in place of a destination ID and marks its recorded result trusted. Tank reads have a runtime tool, and network reads remain simulator-only. |
| Request IDs and timestamps | Requests carry `session_id`, `capability`, `tool`, `args` and optional `request_id`. Task identity is session metadata under `task_type`. The runtime uses `s-` session IDs and session-derived or `r`-prefixed request IDs. Requests omit the v0.1 UTC timestamp and `optional_note`. Audit records use epoch `ts` and carry task or scenario metadata in the runtime fields. |
| Reply taxonomy | Gateway replies use `ok` and `denied`, with `layer`, free-text `reason`, `tier`, `result`, `provenance`, `timings_ms` and `audit_seq`. Passthrough can return `error`. v0.1 specifies its own status, deciding-layer, reason-code, risk-tier and tool-result fields. The safe `DENIED:` text is produced in the agent loop. |
| Audit events and redaction | Runtime records use `session_open` and `tool_call`, and include approval and execution details in the call row. The chain hashes canonical sorted JSON and uses `seq`, `prev_hash` and `hash`. The v0.1 event taxonomy, field names, provenance labels and reason codes differ. `read_secret` result previews are redacted. Raw arguments, reasons and ordinary previews can still contain sensitive content. Malformed HTTP JSON can be rejected before a gateway audit row is written. |
| Anchor ownership | The gateway's audit writer updates `anchor.json` beside the log in the stock service. Local chain verification checks this anchor. v0.1 calls for an independent storage owner and write separation from both gateway and agent. |

Changes to the shared contracts follow the separate review process in
[contracts/README.md](../contracts/README.md).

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
