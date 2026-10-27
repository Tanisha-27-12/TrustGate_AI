# Test plans

## Purpose
This folder will organize three levels of verification for safe behavior.

## Background you need first
A unit test checks one rule alone; a contract test checks shared agreement between producer and consumer; an integration test checks connected components. They resemble checking a part, checking that parts fit, then checking the whole assembly. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows component plans and precedes final evaluation. All tests will use synthetic simulator state.

## Responsibilities
1. Keep unit, contract, and integration cases distinct.
2. Include allowed and denied outcomes.
3. Include error and timeout cases.

## Inputs and outputs
Contracts and expected outputs are described in the [contracts folder](../contracts/README.md). See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Use layered tests from narrow to broad (Certain), because a failure is easier to locate in a small check.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
A test failure blocks the dependent claim; simulated action errors deny. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Do not use real infrastructure or inspect held-out attack cases during development. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Passing means expected outcomes hold and no denied action changes state. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record category, case, result, and revision. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: only happy paths; integration-only testing; counting tests instead of coverage; held-out leakage; forgetting side effects.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Test framework and coverage goals remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
