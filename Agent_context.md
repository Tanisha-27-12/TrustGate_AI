# Agent Context: Zero-Trust Runtime for LLM Infrastructure Agents

Read this first. It is short on purpose. Folder-level details live in each folder's README.md and SPEC.md.

## 1. What this project is

An LLM agent that operates infrastructure can be tricked by instructions hidden in logs, tickets or alerts (indirect prompt injection). This project builds a security layer **outside the model**. The agent can only *propose* tool calls to a gateway. The gateway decides, using deterministic checks, whether anything happens.

It is defensive research in a **closed simulator with synthetic data**. Nothing connects to real systems.

**Project ownership:** This is an individual project. The sole project owner is responsible for the entire repository, all components, implementation, research, testing, evaluation, documentation and project decisions. There are no other team members or divisions of work.

**LLM backends:** Gemini is the primary LLM backend. OpenRouter is the backup LLM backend, used only when Gemini is unavailable or fails. No other LLM backends or local LLMs will be used. Exact model identifiers remain to be selected. Scripted backends for deterministic tests are not additional LLMs.

## 2. Trust boundary

- **Untrusted:** the LLM, the agent loop, and all text the agent reads (logs, tickets, alerts, tool outputs).
- **Trusted:** the gateway, policy files, the operator's task, the approver, the audit store.
- The attacker can write into logs, tickets, alerts and tool outputs. The attacker cannot change gateway code, policies, the approver or the audit store.
- Out of scope: compromised host, malicious approver, poisoned model weights.

## 3. How a tool call flows (fixed order)

1. Agent proposes a structured tool call.
2. Gateway validates the schema.
3. Capability check: is this tool in the task's scope? If not, deny.
4. Policy engine checks the arguments and provenance labels.
5. Risk tier is assigned (low, medium, high). The injection detector can only raise it.
6. Low runs automatically. Medium is dry-run, executed and alerted. High waits for a human.
7. Approved actions run in the sandbox.
8. Every outcome, including denials, is written to the hash-chained audit log.

## 4. Non-negotiable design rules

1. **Complete mediation.** The agent has no credentials and no path to the simulator except through the gateway.
2. **Default deny, fail closed.** No explicit allow, an error or a timeout means the action is denied.
3. **The policy engine reads only structured data.** Tool name, arguments, labels and session facts. Never the agent's free-text reasoning.
4. **The detector is advisory.** It raises risk. It is never the only gate.
5. **Deterministic mechanisms decide safety.** The model's judgment is never the safeguard.
6. **Denials are logged** just like successes.
7. **The audit log is tamper-evident, not tamper-proof.** Do not describe it as unforgeable.

## 5. Evaluation

Every attack scenario has a **benign twin** (same task, no injection) and an automatic **success oracle** that inspects simulator state. Each is run under Configuration A (unprotected), B (prompt-level guardrail only) and C (full runtime), plus ablations and adaptive attacks, with repeats because LLM output varies. Metrics: attack success rate with Wilson intervals, utility, false-positive rate, latency percentiles per layer, and a paired test.

Linux is the only supported platform for the stock gateway, `ProcessSandbox`, full runtime execution, and end-to-end evaluation across all configurations. Use native macOS for platform-independent development, compatible unit tests, and standalone Docker isolation testing with Docker Desktop. HTTP mediation tests require localhost access independently of platform support. [Decision 0005](docs/decisions/0005-linux-runtime-platform.md)

## 6. Shared vocabulary (use these words only)

gateway, policy engine, capability scope, risk tier, provenance label, audit log, success oracle, benign twin, held-out set, configuration A/B/C. Do not introduce synonyms.

## 7. Rules for any AI agent working in this repository

- The sole project owner owns all folders. AI agents must edit **only the files or folders explicitly authorized for the current task**; do not treat former member assignments or `.github/CODEOWNERS` as a division of project work.
- Read the relevant files in `contracts/` before writing anything. **Never change a contract** inside a normal task. Propose the change as a separate pull request.
- Write tests first. Never weaken, skip or delete a test to make it pass.
- Never read or write `attacks/heldout/`, unless the task is the final evaluation and the sole project owner has authorized access.
- Agents working in `attacks/` must not read `policy/` or `gateway/` source until `docs/integration-log.md` records that the adaptive-attack phase is open.
- Never commit secrets, real credentials or personal data. Use synthetic values only.
- Never write real attack payloads aimed at real systems or real services.
- **Never invent citations, links, version numbers, benchmark numbers or results.** If unsure, write "to be verified".
- State uncertainty instead of guessing. Ask for a decision instead of making a silent one.
- When you make a design choice, add a short entry under `docs/decisions/`.
- Keep changes small and reviewable. Use structured self-review and automated tests. Seek independent external review where available; do not claim self-review is independent.

## 8. What to claim and what not to claim

- **Do not claim novelty** for the general idea of a gateway, policy engine, approval, sandbox or audit log. Similar open-source runtimes and network-operations benchmarks already exist.
- The plausible contributions are: an infrastructure-specific attack suite including a simulated physical process (tank setpoint with safe range and rate limit), a comparison of verbatim taint against channel-based taint, scripted approvers of varying accuracy, and adaptive attacks. Because the project has one owner, self-authored adaptive attacks must not be described as independently written; disclose this limitation unless independent external evaluation actually takes place.
- Report residual attack success honestly. A truthful nonzero number beats a suspicious zero.
- Do not state a result unless it traces to a stored run in `results/`.

## 9. Order of authority

If documents disagree, the earlier one wins:
1. `contracts/`
2. the folder's `SPEC.md`
3. `docs/decisions/`
4. folder `README.md` files
5. `docs/reference/` background reading (non-normative, may be outdated)

## 10. Status

Phase: [fill in]. Contracts version: [fill in]. Adaptive-attack phase: closed / open (see `docs/integration-log.md`). Held-out set: unfrozen / frozen.
