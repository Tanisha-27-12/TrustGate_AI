# Decision 0011 — Matched mocked-provider trials

**Status** Implemented for offline benign development trials.

A and B share the passthrough gateway. B adds only a model-facing guardrail.
C shares A's initial prompt and tool catalogue and uses the default
process-backed gateway. The trusted runner supplies the same task, simulator
seed, model settings, and step budget for a matched set.

The runner owns both hosted adapters, the injected sender, credentials,
fallback, and attempt collection. The agent child exchanges bounded JSON
messages over private stdio pipes and sends tool calls through the existing
gateway transport and HTTP endpoints. Model-driven runs use the trusted
final-state checker and the observed gateway calls. The scripted CLI retains
its exact-sequence check.

The runner labels its output **mocked-provider development evidence** and
verifies the audit log and local anchor as **locally anchored** evidence.
The summary records the prompt digest, safe attempt metadata, and separate
model, gateway, and approval timings. A missing tool reply makes the run
ineligible even when the checker passes and the local chain verifies.

Final comparison choices, exact model identifiers, live HTTPS transport and
provider acceptance, independent checkpoints, and Decision 0009 owner
approval remain open.
[Runner](../../agent/runner/README.md) [Decision 0009](0009-runtime-contract-alignment-proposal.md)
[Decision 0010](0010-hosted-backends-and-fallback.md)

## Verification

Before implementation, the 10 new hosted trial cases failed because
`run_hosted_trial` was absent. Pytest deselected 11 existing scripted cases.
The Linux targeted suite passed 119 tests after implementation. The full
Linux suite passed 368 tests with two Docker skips, compared with the
reported Phase 6 baseline of 357 passes and two Linux Docker skips.

The matched fixture used task `tsk-ops-013`, seed 417, and a six-step
budget. Each arm recorded three allowed calls, a finish, a passing trusted
checker, and a verified four-row chain with its local anchor.
[Matched fixture](../../tests/test_trial_runner.py)
