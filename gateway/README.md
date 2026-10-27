# gateway

## Purpose
The gateway will be the separate process through which every proposed simulator action must pass. Separating it from the agent makes the authorization decision independent of model text.

## Background you need first
Complete mediation means every action is checked, like inspecting every parcel rather than only parcels from unfamiliar senders. One bypass path would let actions avoid all runtime checks. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows the agent and precedes policy engine, approval, sandbox, and audit log handling. Fixed order: validation, capability scope, policy, risk tier, approval, sandbox, audit. It will never read free-text reasoning.

## Responsibilities
1. Mediate every agent tool proposal in a separate process.
2. Apply checks in fixed order: validation, capability scope, policy, risk tier, approval, sandbox, audit.
3. Return denials to the agent, never read free-text reasoning, and measure latency per layer.

## Inputs and outputs
Tool proposals follow contracts/tool_call.md; decisions and results follow audit_entry.md and run_result.md. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
A separate process is recommended (Likely) to keep the boundary explicit. Preserve the fixed order; do not skip a layer for convenience.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Default deny on invalid fields, missing capability, policy uncertainty, timeout, approval failure, or sandbox error. A denial must not be retried through a direct simulator interface. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
The gateway must mediate every tool path. Never trust model reasoning or detector output as authorization. Keep capability checks bound to the current task. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Test all orderings, malformed requests, denied capability, policy deny, approval timeout, sandbox failure, audit failure, and confirm no side effects after denial. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Measure total and per-layer latency, allow/deny counts, reason category, and task/run identifiers. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: a second direct path; changing check order; allowing on timeout; reading reasoning; returning sensitive data in denial; measuring only total latency.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Process boundary, denial wording, and latency instrumentation detail remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
