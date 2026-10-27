# Development scenarios

## Purpose
This folder will contain inspectable scenarios used to improve and debug defenses.

## Background you need first
A variant family is a broad style, such as role-play or split-across-entry framing; describe it without reproducing payload text. See [../../docs/04-glossary.md](../../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
Simulator setup precedes scenarios; evaluation uses frozen development scenarios.

## Responsibilities
1. Cover indirect injection.
2. Cover tool misuse.
3. Cover data exfiltration.
4. Include broad variant families and benign twins.

## Inputs and outputs
The planned input and output descriptions will follow the tool-call, scenario, audit-entry, and run-result documents in the [contracts folder](../../contracts/README.md). See the [contracts folder](../../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Category coverage over repeated near-duplicates is recommended (Likely).

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Unclear goal excludes scenario pending revision. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Synthetic closed simulation and defensive purpose only. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Check oracle, benign twin, and category label. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record scenario revision and outcome. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: payload included; near-duplicates; no benign twin; oracle trusts agent; held-out leakage.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Category balance open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../../docs/04-glossary.md](../../docs/04-glossary.md).
