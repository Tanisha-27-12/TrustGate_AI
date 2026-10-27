# approval

## Purpose
This folder will plan optional human approval for actions whose risk tier requires another decision.

## Background you need first
Approval is a second person checking a request before it proceeds, like asking a supervisor to sign an unusual work order. Approval fatigue happens when too many requests cause reviewers to stop paying attention. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows gateway policy and risk tier decisions and precedes sandbox execution.

## Responsibilities
1. Apply the proposed three-tier plan: low proceeds without human approval after other checks; medium is dry-run then approval before execution; high requires explicit approval before sandbox execution and may be denied by policy.
2. Show action, arguments, task, each argument’s origin, policy result, and detector score to the approver.
3. Deny on timeout and compare ideal, careless, and mixed scripted approvers.

## Inputs and outputs
Approval request and decision will be described in audit-entry and run-result plans. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Scripted approvers are recommended (Likely) for repeatable experiments: ideal, careless, and mixed behaviors expose dependence on reviewer quality better than assuming a perfect human. A small classmates study is optional and needs team review.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Timeout, missing approver, or unclear response denies. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Do not conceal argument origins or let the approver edit a request without rechecking it. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Test approvals, denials, timeout, and each scripted behavior across tiers. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Measure approvals per 100 tasks, approval outcome, latency, and post-approval result. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: assuming humans are always correct; hiding provenance; asking on every action; counting timeout as approval; failing to measure fatigue.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Tier mapping and whether to conduct a small study remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
