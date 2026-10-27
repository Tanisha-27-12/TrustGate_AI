# Contracts

## Purpose
This folder will describe the shared words and records passed between the agent, gateway, simulator, audit log, and evaluation. Stable agreements let separate parts be built without guessing what a request or result means.

## Background you need first
A contract is a written agreement between components, like a form both sender and receiver agree to use. A field is one named piece of information. A producer creates a record; a consumer reads it. The files named here are prose placeholders, not implemented schemas. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
Architecture and scenario plans come first; the contracts then define shared meanings for agent, gateway, simulator, audit, and evaluation handoffs. Component plans and later implementations consume these descriptions. A contract will not grant permission by itself.

## Responsibilities
1. Keep this folder’s planned role distinct from neighbors.
2. Make assumptions and failure behavior explicit.
3. Provide reviewable material for the next stage.

## Inputs and outputs
The tool-call document will describe an agent proposal and gateway response; scenario will describe a repeatable task and starting world; audit-entry will describe one recorded decision or event; run-result will describe one experiment outcome. The producer and consumer for each are named in the respective document plans. See the [contracts folder](./README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
A single shared document per record is recommended (Likely), because duplicate descriptions drift. Changes should be reviewed by more than one person before dependent work changes.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
If a record is incomplete or misunderstood, reject the affected action or mark the run unusable; do not guess missing safety information. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
A permissive interpretation can turn a missing restriction into permission. Review field meaning and examples for ambiguity, especially identity, origin, decision, and result. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Review examples for allowed and denied calls, malformed or missing records, and compatibility after proposed changes. Passing means producer and consumer descriptions agree and reviewers can explain each field consistently. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record document revision, reviewers, and unresolved decisions; later evaluation needs the contract version associated with each run. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes include treating prose as an executable schema; omitting who creates a value; giving one field two meanings; assuming missing means safe; changing a name without review; and adding fields without tracing consumers.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
The field names, meanings, word-described examples, producer and consumer ownership, and multi-review procedure for tool_call.md, scenario.md, audit_entry.md, and run_result.md remain open. Their individual files are not edited in this pass because the edit restriction permits only README files and three named docs.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
