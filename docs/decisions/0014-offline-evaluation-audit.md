# Decision 0014 — Candidate offline evaluation audit

**Status** Implemented for synthetic evaluation. Decision 0009 and the shared
contract revision await owner approval and resolution of the two-member
review rule.

The isolated runner can opt in with `--evaluation-replay`. It registers a
proposal before submitting the corresponding `/v1/call` once. The gateway
assigns a call reference at ingress and binds the proposal to the verified
session. The runner correlates terminal outcomes with its recorded proposal
order and the reply sequence where available. Configuration C uses its
existing capability, policy, approval, and sandbox controls. Configurations
A and B retain inline execution. Development runs continue to use the
legacy locally anchored audit.

The candidate formats are `ztr-evaluation-audit-v1` and
`ztr-evaluation-result-v1`. The audit uses finite, unique-key UTF-8 JSON.
Rows hash sorted-key compact JSON with SHA-256, excluding only the current
hash and including the previous hash. Genesis is 64 zeroes. The writer
validates the row fields before hashing. Tool names and argument field names
come from the runtime registry. All argument values are redacted. Audit
rows carry typed states and decisions, measured stage durations, result
provenance categories, and opaque references. Proposal times use UTC whole
seconds. Audit event times retain fractional epoch seconds. Unknown or
unmeasured stages have no elapsed-time sample.

The gateway fsyncs the prepared audit record before committing the SQLite
transaction that advances simulator state and records the receipt. It fsyncs
terminal evidence before ordinary success. The private journal pins the
durable audit head and provides the simulator state for recovery. Recovery
reconciles receipts and adds a terminal record only for an operation still
missing one. A missing reply is a transport outcome. The runner stops
submitting calls and resolves the last proposal from the verified evidence.
The gateway preserves suspect audit bytes and quarantines the stream after
an ambiguous write. Quarantined evidence is ineligible for publication.
Recovery is scoped to outcome reconciliation for the trial.

The supervisor seals the redacted evidence after the agent and gateway
exit. A read-only pass under the runner UID checks that export against the
closed SQLite journal and recomputes the checker. The publisher runs as
UID/GID 61003 and independently verifies the sealed evidence before
signing. The gateway and agent use UID/GID 61001 and 61002 respectively.
The publisher owns the checkpoint directory and the Ed25519 private key.
The root-owned parent protects the directory entry and public key. A
checkpoint binds audit format, run, chain, sequence, hash, and publication
time. The runner admits the result only after verifying the signature and
the exact final head against the supervisor-controlled public key.

[Candidate specification](0009-runtime-contract-alignment-proposal.md)
[Linux isolation](0013-isolated-trial-launch-and-live-readiness.md)
[Reproduction commands](../../agent/runner/README.md#offline-evaluation-replay)

## Replay evidence

The retained synthetic replay uses seed 417. Each set ran 18 Configuration C
trials and all 36 checkers passed. The required scripts produced 49 allows
and zero denials. The original scripts produced 49 allows and nine
capability denials. The standalone verifier checked all 36 signatures and
final audit heads using a public key captured from the supervisor path.
The exports and verification report are under
`results/raw/evaluation-audit/`.

The fixed two-row legacy fixture and retained four-row Phase 9 trial each
verify against their own local anchor. Both legacy fixture files match
their pre-implementation byte digests. The original Phase 3 audit files
were unavailable in the workspace. The replay comparison uses the
historical counts in Decisions 0008 and 0009 and the legacy runner's
existing checker assertions.

## Linux regression

The first tests-first run recorded 5 passes, 4 failures, and 9 setup errors
in 0.44 seconds. Running the final candidate tests against the retained
Phase 9 image recorded 5 passes, 7 failures, and 48 setup errors in 2.07
seconds. The five passes were legacy contract tests. The baseline image
lacked the candidate modules and the evaluation CLI mode.

The final focused suite passed all 81 tests in 136.05 seconds. The full
suite passed 481 tests in 213.63 seconds with zero failures or setup
errors. Both skips were `no Docker daemon` in `tests/test_sandbox.py` at
lines 167 and 182. `git diff --check` passed. The checkpoint permission
fixture uses the standalone supervisor CLI in a fresh process, which
preserves the single-threaded supervisor requirement when the full pytest
suite has already started background threads.
