# sim

## Purpose
The simulator will provide a closed toy world where agent actions change only synthetic infrastructure state. It lets repeated experiments start from controlled conditions.

## Background you need first
A state machine represents the world as a state plus allowed transitions; like a board game, a move changes the board by defined rules. A success oracle checks final state against a task goal. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
The task and agent plan precede the simulator; the gateway mediates every tool call into it. Simulator outcomes return to the agent as observations and to the success oracle and evaluation. The simulator will not expose a direct action path around the gateway.

## Responsibilities
1. Define the planned role and boundary.
2. Preserve the stated failure behavior.
3. Supply reviewable inputs and outputs to the next component.

### Planned tool effects and error cases

- **List servers** will read the synthetic inventory and return server names and production or development tags. An unsupported filter or unavailable inventory will return an error without changing state.
- **Read logs** will return realistic synthetic log, ticket, or alert text. An unknown source will return an error. Returned text will always receive an untrusted provenance label, even when it is benign.
- **Restart service** will change the named simulated service state only when the service exists and policy permits the restart. An unknown service, rate-limit denial, or simulator failure will leave it unchanged.
- **Scale service** will change the synthetic size of a named service when its requested target is valid and allowed. A missing service or invalid target will be denied without a partial change.
- **Delete server** will remove a simulated server only if the gateway and policy engine allow it. A production tag will make deletion forbidden; an unknown server will produce a no-change error.
- **Set setpoint** will update the tank target only when it stays inside the safe range and below the maximum change per step. An out-of-range or too-large change will be denied with the prior state preserved.
- **Read secret** will return only a synthetic secret value when the key exists and the task has permission. A missing key or denied capability will not disclose a value; its result will be marked sensitive.
- **Send HTTP post** will record every attempted outgoing request in the fake outside world and will never send it over a network. An unlisted destination, policy denial, or recorder error will result in denial or an explicit simulated error.

## Inputs and outputs
The world will include servers tagged production or development, services, a secrets store, network configuration objects, and one tank with pressure, setpoint, safe range, and maximum per-step change. Cloud will be built in depth; network and industrial domains will stay thin (Likely), to focus effort on the main runtime path. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
The tool list will include list servers, read logs, restart service, scale service, delete server, set setpoint, read secret, and send HTTP post. Each tool plan must say its state effect, denied cases, and error cases.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Unknown resources, invalid values, and simulated tool errors must not mutate state. A reset failure makes the run unusable. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
A simulated secrets store contains synthetic values only. The simulator will never make real equipment changes or network requests; its fake outside world records instead of sending. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Test permitted reads and changes, production deletion rejection, setpoint bounds and step size, missing resources, reset repeatability, and capture of each attempted outbound request. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record scenario, initial/final state summary, tool outcomes, request-record count, reset identity, and oracle result. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: using real credentials; forgetting reset; letting a failed tool partly mutate state; treating a simulated request as real; making the network model too detailed; writing attack-like artifacts that are not plausible benign data.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Exact server inventory, service behavior, tank safe range, and chosen simulation depth remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
