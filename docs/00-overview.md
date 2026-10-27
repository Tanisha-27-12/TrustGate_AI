# Project overview

## Why this project exists
An infrastructure agent can read text that was written by people or systems outside the agent, such as logs, tickets, and alerts. Some of that text may contain instructions aimed at changing what the agent does. This is called prompt injection: untrusted text tries to steer the model as if it were a trusted instruction.

The research question is whether an external runtime can constrain proposed actions more reliably than a prompt-only defense, while preserving useful task completion in a simulator. The runtime will sit outside the model. The model may suggest a tool call; it will not directly operate the simulated world.

## Planned path
The agent will propose a tool call. The gateway will validate its shape, check the task’s capability scope, ask the policy engine to evaluate arguments and provenance labels, assign a risk tier, request approval when required, and pass permitted work to sandboxed execution. Decisions and outcomes will be recorded in an audit log whose entries will be linked by hashes. A prompt-injection detector will provide an advisory signal only.

A simulator will model cloud resources in more depth, with thinner network and industrial domains. It will reset to known starting conditions and record outgoing requests in a fake outside world. Because each run can begin from the same state, a success oracle—an automatic check of the intended final conditions—can compare outcomes consistently.

## Comparisons
Configuration A will use an unprotected baseline agent. Configuration B will add a strong prompt-level guardrail as a fair comparison. Configuration C will use the full external runtime. Ablations will remove selected runtime layers to estimate their contribution. None is implemented yet.

## Build sequence
The planned order is environment, baseline agent, attack suite, gateway, capability scopes, policy and provenance, detector, approval, sandbox, audit, integration, evaluation, adaptive attacks, demo, and report. A baseline task success rate will be measured before attack work so that security comparisons can account for ordinary task usefulness.

## Safety boundary
The work will use synthetic data in a closed simulator for defensive research. It will not connect to real infrastructure or use real credentials. Attack descriptions will be general categories rather than payload instructions. The held-out attack set will remain sealed until final evaluation.

## Limits
The design will not establish that all attacks are stopped. It will not solve harmful actions that are allowed by the policy, paraphrase laundering of provenance, careless approvals, compromise of the host that runs the gateway, or gaps between a simulator and real infrastructure. Results will apply only to the tested scenarios and assumptions.

## Reading path
Start with this overview, then read [the threat model](01-threat-model.md), [the architecture plan](02-architecture.md), and [the evaluation protocol](03-evaluation-protocol.md). Use the [glossary](04-glossary.md) for shared vocabulary. Each component README will state its own background, handoffs, failure behavior, test plan, and open decisions.

## Open decisions
The team will settle the exact model choices, scenario count, risk-tier thresholds, approval rules, and evaluation schedule before implementation. Any external factual claim will be marked “source to be verified by the team” until checked.
