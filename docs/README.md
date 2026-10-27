# Documentation

## Purpose
This folder will explain the research question, threat assumptions, design, measurement plan, vocabulary, and decisions. It gives contributors a shared map before they change a component.

## Background you need first
A threat model is a map of what must be protected and what an attacker may do, like planning exits before a building drill. A design decision records a choice and its reason. Evaluation is a fair comparison using the same tasks and measures. See [04-glossary.md](04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
Project framing begins here before component plans are written. The overview and threat model guide architecture, evaluation, and every top-level component; implementation plans then feed questions back into decisions. These documents will not treat unverified assumptions as facts.

## Responsibilities
1. Keep this folder’s planned role distinct from neighbors.
2. Make assumptions and failure behavior explicit.
3. Provide reviewable material for the next stage.

## Inputs and outputs
The overview introduces the project; the threat model bounds claims; architecture explains component flow; protocol explains comparison; glossary defines shared words. These notes come before implementation plans and guide every folder. They must not treat unverified assumptions as facts. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Keep assumptions and evidence separate (Certain); uncertainty should be visible rather than disguised as a result. Human-verified sources will be recorded later; until then write “source to be verified by the team.”

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
If documents disagree, stop the dependent design choice, record the disagreement, and default to denial for any affected action. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Overstated claims can mislead readers; distinguish intended design from measured evidence and do not imply protection against threats outside the simulator. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Review each claim, term, and link; passing means assumptions are explicit, metrics are defined, and the design matches the folder plans. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Keep revisions and decision rationale; evaluation needs the exact assumptions under which outcomes were interpreted. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: presenting plans as completed work; mixing attacker capability with goal; using unexplained acronyms; citing unverified work as fact; changing terminology; and treating a simulator result as a field guarantee.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Research claims and source verification approach remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [04-glossary.md](04-glossary.md).
