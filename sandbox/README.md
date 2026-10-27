# sandbox

## Purpose
This folder will plan restricted execution for approved simulator actions.

## Background you need first
A container packages a process with some separated resources; a sandbox limits what that process can reach, like a fenced workbench. The planned profile includes no network by default, allowlisted egress only, non-root user, and limited memory and processor. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows approval and precedes audit outcome recording. It will execute only simulator-facing tools and will not imply safety for real equipment.

## Responsibilities
1. Run approved simulated actions inside a restricted container profile.
2. Default to no network, non-root use, and limited memory and processor; permit only reviewed egress.
3. Use dry-run for medium risk actions and measure startup latency.

## Inputs and outputs
Approved call and profile description enter; simulated outcome or error leaves, following tool-call and run-result contract plans. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Use restrictive defaults (Likely); measure container start-up latency because it may affect task completion.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Startup, resource, or execution failure denies; no fallback to host execution. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
A sandbox can reduce available paths but does not prove host security. With tools changing only simulated state, it demonstrates process boundary behavior, not protection of real infrastructure. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Test no egress, allowlisted egress, non-root intent, resource limits, dry-run, and failure. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record profile, startup and action latency, and outcome. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: assuming container equals perfect isolation; host fallback; default network enabled; omitting startup cost; claiming physical safety from simulated state.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Container technology and resource limits remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
