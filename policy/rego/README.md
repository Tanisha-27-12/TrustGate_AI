# Rego policy plans

## Purpose
This folder will map plain-English checks to reviewed policy-as-code plans.

## Background you need first
Policy as code puts written checks into a form a computer can apply consistently. Open Policy Agent (OPA) is a policy decision tool; Rego is the language used to describe its rules. Think of OPA as the referee and Rego as the rulebook written in a precise format. See [../../docs/04-glossary.md](../../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
Gateway validation and capability-scope checks come first; this planned Rego policy evaluation follows them and returns a decision to the gateway before risk-tier and approval handling. It will not let the model interpret or override the rules.

## Responsibilities
1. A resource tagged production will never be deleted.
2. Tank setpoints will stay inside the safe range and change by no more than the maximum per step.
3. Outbound requests will go only to an allowlist.
4. Service restarts will be limited per hour.
5. Synthetic secrets will never appear in outgoing requests.
6. Values derived from untrusted content will not be accepted as sensitive arguments.

## Inputs and outputs
The gateway will provide request and provenance context; the planned policy result will return to the gateway and be recorded in the audit log. The shared record meanings are described in the [contracts folder](../../contracts/README.md).

## Design decisions
Test each rule alone before model involvement (Certain).

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Policy error or absent required input denies. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Over-blocking harms task utility; test benign twins too. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Every rule will receive unit tests with allowed and denied examples before any language model is involved. Boundary and malformed cases will also be checked. Over-blocking can stop useful benign tasks, so benign twins will be measured too. Passing means the intended behavior is repeatable and denied examples cannot slip through another path.

## Metrics and logs
Record policy revision and outcome. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: no positive case; rules conflict; unclear restart window; trust unlabelled data; focus only on attack blocks.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Rule data fields and restart window remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../../docs/04-glossary.md](../../docs/04-glossary.md).
