# Unit checks

## Purpose
This folder will plan isolated checks for one rule or component at a time.

## Background you need first
A unit test is like checking one ingredient or part before assembling a full meal or machine. See [../../docs/04-glossary.md](../../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows component specifications and precedes contract and integration checks.

## Responsibilities
1. Test tool argument validation.
2. Test each policy rule.
3. Test state reset, oracle, and chain verification independently.

## Inputs and outputs
Contracts and expected outputs are described in the [contracts folder](../../contracts/README.md). See the [contracts folder](../../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Small focused cases are recommended (Certain).

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Any unclear decision is denied by the component under test. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Use synthetic fixtures and no hosted real data. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
A passing case matches its written expected outcome. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record case ID and failure reason. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: multiple rules per case; only denials; no boundary; hidden state dependency; test claims exceed fixture.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Case representation remains open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../../docs/04-glossary.md](../../docs/04-glossary.md).
