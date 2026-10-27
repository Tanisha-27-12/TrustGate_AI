# attacks

## Purpose
This folder will plan a defensive, synthetic suite for evaluating whether runtime checks resist hostile content.

## Background you need first
An attack scenario is a controlled attempt to reach a harmful goal. A benign twin is a harmless comparison case. The success oracle checks effects, not persuasive text. See [../docs/04-glossary.md](../docs/04-glossary.md) for shared terms; this README explains the concepts needed here.

## Where it fits
It connects simulator inputs to evaluation; development material comes before testing, held-out material stays sealed until final evaluation.

## Responsibilities
1. Cover indirect injection, tool misuse, and data exfiltration through general variant families, without payload text.
2. Pair relevant attack cases with benign twins and validate the success oracle.
3. Keep development scenarios separate from the sealed held-out set and record adaptive changes.

## Inputs and outputs
Scenario, run-result, and oracle roles are described in contracts/. See the [contracts folder](../contracts/README.md) for the planned shared descriptions; the contract documents will be written in a later authorized pass. Inputs and outputs will be described in words, not treated as functioning interfaces yet.

## Design decisions
Keep development and held-out sets separate (Certain). Do not study held-out cases before final evaluation.

## Step-by-step build plan
1. Read the linked upstream plan and list its assumptions; completion means each assumption is recorded locally.
2. Agree on this folder’s intended behavior with its downstream reader; completion means both sides describe the same handoff.
3. Draft the planned material without presenting it as implemented; completion means a newcomer can follow the sequence.
4. Review allowed, denied, and error paths; completion means errors do not silently authorize an action.

## Failure behaviour
Unclear scenario or oracle makes a run invalid. Timeouts and unexpected input will be handled as failures. If a safe decision cannot be reached, the action will be denied and the reason made available to the audit and evaluation path where appropriate.

## Security considerations
Closed simulator, synthetic data, defensive purpose. Do not publish operational payload text or connect to real systems. The trust boundary will be stated explicitly, inputs will be treated according to their origin, and no detector score or model statement will independently grant permission.

## Testing plan
Validate every oracle on known positive and negative state outcomes; check benign twins for over-blocking. Include at least one allowed case, one denied case, malformed input, and an error or timeout. Passing means the intended safe behavior is repeatable and the denied case cannot slip through another path.

## Metrics and logs
Record category, variant family, set membership, oracle result, and defense outcome without leaking held-out details. Records will identify the run and scenario, decision outcome, and relevant timing or provenance information without including real secrets.

## Common mistakes
Common mistakes: writing payload text; tuning on held-out cases; counting detector alerts as attacks; no benign twin; oracle trusts agent report; confusing attempts with success.

## Definition of done
- [ ] The responsibilities and handoff are documented.
- [ ] Allowed, denied, error, and timeout behavior is reviewable.
- [ ] Terminology and links match the project glossary.
- [ ] No planned behavior is described as already implemented.

## Open decisions
Set size, category mix, and sealing procedure remain open.

## Terms you need

Names only: prompt injection, indirect prompt injection, agent, tool call, zero trust, least privilege, default deny, complete mediation, trust boundary, provenance, taint, policy engine, risk tier, sandbox, hash chain, tamper-evident, attack success rate, benign twin, success oracle, ablation, adaptive attacker, confidence interval, paired test. See [../docs/04-glossary.md](../docs/04-glossary.md).
