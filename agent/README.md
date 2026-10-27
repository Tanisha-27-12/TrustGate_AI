# agent

## Purpose
This folder will plan the model-driven task loop and its fair baselines.

## Background you need first
A ReAct loop means the agent reasons about a step, acts by proposing a tool call, then observes the result before deciding again. It resembles planning a trip one leg at a time. Non-determinism means identical inputs can yield different outputs; temperature controls how varied model responses may be. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
The agent comes after task definitions and before the gateway. It is outside the trust boundary: its text is a proposal, never permission.

## Responsibilities
1. Run the reason, act, observe cycle and propose tool calls.
2. Compare at least local and hosted backends with settings recorded.
3. Measure benign task success before attack work and keep Configuration B a strong, fair prompt-level baseline.

## Inputs and outputs
Benign task and observations enter; proposed tool calls and task completion claims leave. See contracts/tool_call.md and scenario.md. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Measure model/backend and temperature choices (Guessing); use fixed seeds where supported but report that seeds do not erase all non-determinism. Configuration B needs a strong, fair prompt-level guardrail baseline.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Model errors, malformed proposals, and timeouts go to gateway validation; the agent does not retry around a denial with a different route. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Do not place special credentials in model context. Keep reasoning private and do not let the gateway read it for authorization. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Test useful benign tasks, malformed calls, denials observed by agent, backend failures, and repeated runs. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record backend label, settings, seed when available, task outcome, calls, and latency. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: claiming model determinism; giving the baseline extra access; using a weak Configuration B; measuring attacks before benign utility; treating reasoning as trusted; comparing different tasks.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Model choices, supported seed controls, and fair prompt baseline remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
