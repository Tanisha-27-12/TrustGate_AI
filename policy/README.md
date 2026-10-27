# policy

## Purpose
The policy engine will make deterministic allow-or-deny decisions outside the language model.

## Background you need first
Policy as code means expressing a written rule in a form a machine can check consistently, like an electronic checklist. A rule should be tested before it is connected to model-generated requests. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows gateway validation and capability scope, then informs risk tier and approval. It must not treat a model answer as evidence that a rule passed.

## Responsibilities
1. Define deterministic rules and provenance-label checks for action arguments.
2. Unit-test allowed and denied examples before any language model is involved.
3. Measure benign over-blocking as well as attack resistance; keep detector signals advisory.

## Inputs and outputs
Requests and provenance descriptions feed the policy engine; decisions inform gateway and audit. See contracts/tool_call.md. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Deterministic reviewed rules are recommended (Likely). Strictness improves safety but over-blocking can make benign tasks fail, so utility must also be measured.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Missing data, rule error, or conflict denies. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Test adversarially chosen inputs, normalization differences, rule combinations, and sensitive outbound content. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Every rule needs unit tests before any language model is involved. Include allowed and denied cases. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record rule-set identity, decision, reason, and provenance summary. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: letting model decide rule meaning; untested rule; contradictory rules; measuring only attack blocks; assuming a detector is a policy; treating unknown provenance as trusted.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Rule language and final rule interactions remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
