# docs/decisions

## Purpose
This folder will record decisions that affect multiple project parts so contributors can understand what was chosen and why.

## Background you need first
A decision record is a short note explaining a choice, the options considered, and consequences; like a meeting note that preserves the reason behind a plan. See [../04-glossary.md](../04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows questions raised by docs and component plans, and informs later work.

## Responsibilities
1. Record decision context, options, recommendation confidence, rationale, consequences, and reviewers.
2. Link affected folders and revisit assumptions when evidence changes.

## Inputs and outputs
Decision context comes from project plans; decision notes inform connected folders. See the [contracts folder](../../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Keep one concise record per decision and require more than one reviewer for shared contracts (Likely).

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Unsettled decisions remain marked open and do not become hidden assumptions. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Do not invent names, citations, or evidence. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Review whether the decision matches component READMEs and affects held-out integrity. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record decision ID, status, reviewers, and affected folders. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: recording outcome without reason; treating guess as fact; omitting alternatives; failing to revisit assumptions; changing shared contract alone.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Decision ownership and approval process remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../04-glossary.md](../04-glossary.md).
