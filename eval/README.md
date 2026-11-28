# eval

## Purpose
This folder will plan repeatable comparisons of baseline, prompt guardrail, and full runtime configurations.

## Background you need first
A metric is a defined measurement. Repeats show variability; an ablation removes one part to estimate its contribution. A confidence interval gives a plausible uncertainty range around an estimate. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It follows scenario and runtime plans, consumes run results, and produces reports.

## Responsibilities
1. Compare A unprotected, B strong prompt guardrail, and C full runtime, plus predeclared ablations.
2. Repeat matched scenarios, preserve invalid runs, and report uncertainty.
3. Keep adaptive tests separate from sealed held-out material.

## Inputs and outputs
Scenario and run-result plans are in contracts/; outcomes flow to results and reports. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions

Run end-to-end evaluation on Linux across all configurations and ablations.
Evaluations through the stock HTTP gateway also require localhost access.
[Decision 0005](../docs/decisions/0005-linux-runtime-platform.md)

Use paired scenarios (Likely) because each configuration can be compared on matched cases. Repeat count must be chosen before final runs.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Missing or invalid runs are tracked and not silently dropped. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Avoid tuning on held-out outcomes. Simulator-only findings do not establish real-world effects. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Check calculations on small hand-worked illustrations and report denominators and uncertainty. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record configuration, scenario, repeat, seed if available, outcome, latency, and exclusions. Attack success rate will be the share of attack scenarios where the success oracle confirms the attacker’s goal. Utility will be the share of benign tasks whose intended goal is reached. False-positive rate will be the share of benign cases incorrectly blocked or flagged under the predeclared definition. Latency percentiles will show how long requests take at selected points in the timing distribution, including slow cases. An ablation removes a selected runtime layer to estimate its contribution. Adaptive results will summarize outcomes after the attacker changes approach based on observed defenses. Records will identify run and scenario, decision, timing, and relevant provenance without real secrets.

## Common mistakes
Common mistakes: comparing different tasks; reporting only averages; hiding invalid runs; overclaiming significance; tuning on held-out set; confusing detector score with success.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Repeat count, paired test choice, and metric definitions remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
