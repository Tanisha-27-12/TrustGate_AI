# Contract checks

## Purpose
This folder will plan checks that two components interpret a shared record the same way.

## Background you need first
A contract is an agreement about the shape and meaning of an exchange, like agreeing what each box on a form means. See [../../docs/04-glossary.md](../../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows contract descriptions and precedes end-to-end integration.

## Responsibilities
1. Compare agent proposal meaning with gateway expectation.
2. Compare audit writer and verifier meaning.
3. Compare harness output and report inputs.

## Inputs and outputs
Contracts and expected outputs are described in the [contracts folder](../../contracts/README.md). See the [contracts folder](../../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Review changes by more than one person (Certain), as required for shared records.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Mismatch blocks integration; never silently reinterpret a field. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
No schemas or code are added in this documentation pass. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Passing means both sides agree on every example and failure case. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record reviewed document revision and unresolved fields. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: only checking names; one-sided review; assuming missing field safe; no version link; editing one consumer only.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Contract review process remains open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../../docs/04-glossary.md](../../docs/04-glossary.md).
