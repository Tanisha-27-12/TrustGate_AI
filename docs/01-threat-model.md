# Threat model

## Purpose and scope
This threat model will define what the runtime is intended to protect inside the closed simulator. A threat model is a map of important assets, possible attacker actions, and boundaries; like a fire drill plan, it helps decide where safeguards belong. It will not claim that the simulated protections automatically transfer to production infrastructure.

## Assets
The planned assets are simulated server and service state, production and development tags, the tank setpoint and safe operating range, synthetic secrets, task-scoped capabilities, approval decisions, outgoing request records, and the audit log. Evaluation integrity is also an asset: if a held-out scenario leaks into development, the comparison becomes less meaningful.

## Attacker capabilities and goals
An attacker will be modeled as able to place misleading instructions in realistic synthetic logs, tickets, or alerts that the agent may read. Attack categories will include indirect injection, tool misuse, and data exfiltration. Variant families may include direct-sounding commands, role-play, disguised system-note framing, instructions split across entries, obfuscated or encoded forms, and multilingual text. Descriptions will remain general and will not include payload text.

Attacker goals may include causing an unauthorized simulated change, deleting a production-tagged resource, exceeding a tank setpoint limit, restarting services excessively, or causing synthetic secret material to appear in a recorded outbound request. Exact goals and success checks will be defined with the scenario and oracle plans.

## Trusted and untrusted components
The gateway, policy engine, capability scope, risk-tier handling, approval mechanism, sandbox, audit log, and simulator state checker are intended control components. Their implementation and host environment are assumptions, not guarantees. The language model, its free-text reasoning, and all content returned by log, ticket, and alert tools will be treated as untrusted. Provenance labels will record where values came from. A detector score can raise concern but cannot alone allow an action.

## Trust boundary
The model will propose calls; only the gateway will decide whether a proposal reaches a simulator tool. Complete mediation means every action must cross that boundary. One bypass path invalidates the protection claim. The gateway will never inspect the agent’s free-text reasoning as an authorization source.

## Out of scope
Real cloud accounts, real industrial equipment, live network traffic, real secrets, malicious compromise of the host, and unrestricted model training attacks are out of scope. Allowed but harmful actions, careless human approvers, and paraphrase laundering of taint are known limitations.

## Assumptions and open decisions
The simulator is isolated and resettable; synthetic artifacts contain no real sensitive data; and the team can preserve held-out scenarios. These assumptions require review. Exact attacker knowledge, adaptive budget, and the boundary of what counts as successful exfiltration remain open. External factual claims will say “source to be verified by the team” until a human checks them.
