# Statistics plan

## Purpose
This folder will explain uncertainty and matched differences in plain language.

## Background you need first
Wilson confidence interval estimates uncertainty around a proportion. An exact paired test compares matched outcomes. Example illustration, not a result: if two configurations each face the same ten cases and one succeeds on six while the other succeeds on four, the paired test looks at which individual cases changed, not just 6 versus 4. See [../../docs/04-glossary.md](../../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
Harness results precede analysis; reports consume summaries.

## Responsibilities
1. Define metric denominator.
2. Plan Wilson interval for rates.
3. Choose exact paired test before looking at results.
4. Label invented illustrations clearly.

## Inputs and outputs
The planned input and output descriptions will follow the tool-call, scenario, audit-entry, and run-result documents in the [contracts folder](../../contracts/README.md). See the [contracts folder](../../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Predeclare the paired method (Likely).

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Insufficient matched cases are reported as insufficient. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Intervals do not guarantee future performance. Avoid post-hoc test choice. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Verify calculations and pairing. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record method, denominator, interval, matched changes. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: treating interval as guarantee; ignoring denominator; unpaired test; test after results; illustration mistaken for result.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Exact test and repeats open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../../docs/04-glossary.md](../../docs/04-glossary.md).
