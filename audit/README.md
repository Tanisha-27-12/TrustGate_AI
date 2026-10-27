# audit

## Purpose
This folder will plan a tamper-evident audit log so evaluation can reconstruct decisions and outcomes.

## Background you need first
An audit entry is a record of an event. A hash is a compact fingerprint of data; a hash chain links entries. Numbered steps: 1) write an entry, 2) compute its fingerprint, 3) include the previous fingerprint in the next entry, 4) store the latest fingerprint separately, 5) recalculate and compare during verification. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
The audit log follows gateway decisions and sandbox execution, records denials as well as outcomes, and supplies evidence to evaluation. It must receive events from each runtime stage without trusting the agent to report its own actions.

## Responsibilities
1. Record gateway checks, denials, approval, sandbox results, and outcomes with task, scenario, action summary, provenance, and risk decision.
2. Link entries with a hash chain and verify against a latest hash stored where neither agent nor runtime can write.
3. Test edit, delete, reorder, and truncate changes; describe the log as tamper-evident, not tamper-proof.

## Inputs and outputs
Audit-entry and run-result descriptions in contracts/ define the planned record roles. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Append-only hash chaining is recommended (Likely); it is tamper-evident, not tamper-proof.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Write or verification failure must be visible; the gateway should deny when it cannot safely establish the required audit path. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Avoid logging secret values. Protect external hash storage from both agent and runtime writes. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Edit, delete, reorder, and truncate logs; each should cause verification failure or explicit detection. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record chain verification status, denials, and verification errors. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: logging only success; storing latest hash beside writable log; saying tamper-proof; omitting provenance; silently accepting truncated file; including secrets.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
External anchor mechanism and exact fields remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
