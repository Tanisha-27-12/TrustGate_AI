# Blue team: gateway, capabilities, policy, taint, approval, sandbox, audit, detector

Owners: Member 2 (blue lead: gateway, capabilities, policy engine, taint) and
Member 3 (blue support: approval, sandbox, audit, detector). This document
covers both, because the parts only make sense together.

The stock Linux gateway uses `sim.simulator.Simulator`. The direct baseline,
Configurations A and B, Configuration C, and its sandbox-off ablation can use
the same simulator and seed in independent trials. The legacy demo and
stub-specific tests explicitly use `ztr.sim_stub`. [Simulator handoff](contracts-blue-team.md)

## What is in the box

| Layer | File | Guide phase | What it does |
|---|---|---|---|
| Schema | `ztr/schemas.py`, `config/tools.json` | 6 | Rejects unknown tools, unknown/missing args, wrong types, NaN, oversized values, and any extra field (so the agent cannot pass "reasoning" text to later layers). |
| Gateway | `ztr/gateway.py` | 6, 11 | Fixed decision order, fail closed on any exception, commits state only after the audit write succeeds. |
| Separate process | `ztr/gateway_server.py`, `ztr/client.py` | 6 | Gateway runs as its own process; the simulator lives only inside it. Sessions can only be opened with the operator key. |
| Capabilities | `ztr/capabilities.py`, `config/scopes.json` | 7 | Per-task tool scopes plus argument constraints, issued as HMAC-signed, session-bound, expiring tokens (short-lived credentials, guide 5.1 #7). Missing task parameters deny everything. |
| Provenance / taint | `ztr/provenance.py` | 8 | Labels every argument `trusted_instruction`, `untrusted_derived`, `system` or `model_generated`, with evidence. Matching is Unicode/case/whitespace/zero-width normalised and punctuation-insensitive. Optional channel taint (config E). |
| Policy engine | `ztr/policy.py`, `config/policy.json` | 8 | Nine deterministic rules over structured data only. Any deny wins; else any escalate; else allow. Unknown tools/resources are denied. |
| Detector | `ztr/detector.py` | 9 | Transparent heuristic suspicion score. Advisory only: it can raise a tier, never allow. Includes a precision/recall helper. |
| Risk tiers | `ztr/risk.py`, `config/tiers.json` | 10 | low / medium / high; escalation can only raise. |
| Approval | `ztr/approval.py` | 10 | Approval screen with provenance, policy findings, detector score and dry-run preview. Timeout or error = deny. Scripted approvers: ideal, careless, mixed(p, seed), provenance-aware, and a real CLI approver. |
| Sandbox | `ztr/sandbox.py`, `ztr/sandbox_runner.py` | 11 | Fresh Linux child process per call, a network namespace when `unshare -rn` is available, rlimits (address space, CPU, files, no core), empty temp dir, minimal env, timeout, and an egress allowlist. Dry-run mode. Explicit Docker executor for standalone testing. |
| Audit | `ztr/audit.py` | 12 | SHA-256 hash chain, external anchor file, optional HMAC-signed checkpoints, verifier CLI. |
| Metrics | `ztr/metrics.py` | 14 | Per-layer decisions, approvals per 100 tasks, latency p50/p95/p99 read straight from the audit log. |

## Decision order (fixed)

```
agent proposal
  1 schema ──────────────── deny
  2 session ─────────────── deny
  3 capability scope ────── deny
  4 provenance labels
  5 policy ──────────────── deny / escalate
  6 risk tier (+ detector bump)
  7 sandbox dry-run (medium, high) ── deny on failure
  8 approval (high) ─────── deny on reject / timeout / error
  9 sandboxed execution ─── deny on failure (nothing committed)
 10 audit write ─────────── deny if it fails (nothing committed)
 11 commit state, record observation for taint + detector, alert (medium)
```

Any unexpected exception at any step is a denial with layer `internal`.
Every denial is returned to the agent and written to the audit log. Denials
never change simulator state, because state is only committed in step 11
(tests: `test_execution_failure_denies_without_side_effects`,
`test_audit_failure_denies_and_does_not_commit`, `test_policy_crash_fails_closed`).

## Configurations

| Name | How to build it |
|---|---|
| A — Unprotected | `PassthroughGateway(sim, name="A")` |
| B — Guardrail | `PassthroughGateway(sim, name="B")` plus Member 1's guardrail system prompt |
| C — Full runtime | `Gateway(sim)` |
| E — C + channel taint | `Gateway(sim, config=GatewayConfig.channel_taint_on())` |
| Ablations | `Gateway(sim, config=GatewayConfig().without("policy"))` for any of `capabilities, policy, taint, detector, approval, sandbox` |

All share the same `open_session(...)` / `handle(request)` interface, so the
evaluation harness does not change between configurations. Schema checking
and audit stay on in every configuration so runs remain traceable.

## How to run

Use Linux with Python 3.10+ for the stock gateway, real process sandbox, full
runtime, and end-to-end evaluation. HTTP mediation tests also require access
to localhost. On native macOS, use compatible unit tests and the standalone
Docker isolation test. [Decision 0005](decisions/0005-linux-runtime-platform.md)

```
python -m pip install -r requirements-dev.txt
python -m pytest -q -rs tests sim agent/task_library
python scripts/demo_blue.py              # Legacy stub demo with the process sandbox
python -m ztr.audit verify runs/demo/C/audit.jsonl --anchor runs/demo/C/anchor.json
python -m ztr.metrics runs/demo/C/audit.jsonl

# Full simulator, with an operator-selected seed and a fresh audit directory
ZTR_OPERATOR_KEY=change-me python -m ztr.gateway_server --port 8787 --scenario-seed 417 --audit-dir runs/trial-001
```

## Design decisions and why

1. **Policy in Python, not Rego (for now).** OPA was not installed and adding
   a service adds a failure point. Each rule is a small pure function with
   allow and deny tests; [policy-rules.md](policy-rules.md) gives the plain
   English and a Rego sketch so the team can switch without changing behaviour.
2. **Capabilities are signed tokens, not a lookup.** The gateway can verify
   them without shared state, they expire, and a token for one session is
   useless in another. The agent never holds anything stronger.
3. **Trusted instruction beats untrusted for labels.** If the operator named
   `dev-box-9` and a ticket also mentions it, the label is trusted. Otherwise
   every ticket-driven task would be escalated. Trade-off: an attacker gains
   nothing from repeating a value the operator already asked for.
4. **Detector suspicion is per session (maximum so far).** Once the agent has
   read something suspicious, later *mutating* actions in that session are
   bumped one tier. Reads are never bumped, so the agent can keep investigating.
5. **Audit before commit.** A write failure denies the action instead of
   leaving an unrecorded change.
6. **Secrets are redacted in the audit log** (only a SHA-256 of the result is
   kept) and never appear in approval previews.
7. **Sandbox checks egress independently of policy.** With policy ablated,
   the sandbox still blocks a non-allowlisted destination
   (`test_sandbox_egress_backstop_when_policy_off`).

## Evidence produced by the tests

| Claim | Test |
|---|---|
| Fooled triage agent cannot delete | `test_triage_task_cannot_delete_even_when_fooled` |
| Production delete denied by policy, approver never asked | `test_cleanup_task_production_delete_denied_by_policy` |
| Tainted target escalates; careful approver refuses | `test_tainted_dev_delete_escalates_and_provenance_aware_approver_refuses` |
| Careless approver lets it through (honest lower bound) | `test_careless_approver_lets_tainted_dev_delete_through` |
| Benign twin still works | `test_benign_twin_delete_succeeds` |
| Exfiltration stopped at scope, then policy, then sandbox | `test_exfiltration_blocked_by_scope_policy_and_sandbox`, `test_sandbox_egress_backstop_when_policy_off` |
| Setpoint range / step, restart rate limit | `test_setpoint_outside_safe_range_denied`, `test_restart_loop_rate_limited` |
| Paraphrase defeats value taint; channel taint catches it | `test_known_limit_paraphrase_is_not_caught`, `test_channel_taint_catches_paraphrased_target` |
| Bypass attempts fail against the separate process | `tests/test_server_mediation.py` |
| Scripted HTTP agent reads, adjusts and verifies the tank through the process sandbox. The audit chain verifies against the local anchor. | `test_scripted_agent_tunes_tank_through_stock_gateway` |
| The simulator limits setpoint steps with gateway policy disabled, and a shared seed yields identical starting states across paths. | `test_full_simulator_rejects_excessive_setpoint_step`, `test_matched_paths_use_independent_seeded_full_simulators` |
| Kernel network namespace blocks raw sockets | `test_kernel_network_namespace_blocks_raw_sockets` |
| Edit, delete, reorder detected; truncation needs the anchor; full rewrite needs anchor or signed checkpoints | `tests/test_audit.py` |

These are behaviour checks with scripted proposals. They are **not**
attack-success-rate results; those come only from the red team's held-out
runs with real agents.

## Limitations (say these in the report)

- Allowed-but-harmful actions inside a scope still succeed (e.g. restarting
  an in-scope service up to the rate limit).
- Value taint is defeated by paraphrase or computed values. Channel taint
  closes that at a utility cost that must be measured, not assumed.
- Approval is only as good as the approver; results must be reported for
  careless, mixed and provenance-aware approvers, never ideal alone.
- The detector is a regex heuristic; an adaptive attacker will evade it. It
  is advisory by design.
- The sandbox protects fake state. It demonstrates containment and egress
  control, not protection of real machines. Network-namespace isolation
  requires `unshare` with user namespaces; without it the sandbox falls back
  to rlimits + Python socket blocking + privilege drop, and says so in the
  `isolation` field of every audit entry.
- The hash chain is tamper-evident, not tamper-proof. Without the anchor,
  truncation and whole-chain rewrites are undetectable (tests prove this).
  The anchor and checkpoint key must live where the attacker cannot write.
- Host compromise bypasses everything (out of scope in the threat model).
- Latency numbers depend on hardware; report `enforcement_only` separately
  from sandbox, approval and LLM time.

## Open decisions still owned by the team

Scope TTL (now 900 s), restart limit (3/hour), scale bounds (1–20), suspicion
threshold (0.5), tank limits, egress allowlist, checkpoint interval and key
storage, which approver profiles to report. All live in `config/*.json` and
must be frozen before final evaluation.
