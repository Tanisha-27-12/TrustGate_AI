# Runtime architecture

The agent receives an operator task and tool observations. Log, ticket and
alert text is untrusted. For Configuration C, the gateway validates the
request and session, checks the task's capability scope, assigns
argument provenance, checks policy and determines the risk tier. The
detector can raise the tier. Medium- and high-tier calls use a dry-run,
and high-tier calls require approval. The sandbox executes eligible
calls against the synthetic simulator. The simulator records delivery
effects in its outbox. [Project threat model](01-threat-model.md)

In the matched study, A and B use the same passthrough gateway. B appends
the prompt guardrail. C uses the protected gateway and the provenance-aware
scripted approver. All three use the same simulator, tool catalogue and
matched initial inputs. The trusted runner mediates access to the
`/v1/sessions` and `/v1/call` HTTP endpoints. It owns the operator key and
correlates registered calls with terminal decisions. The hosted runner
also links each accepted proposal to its model turn and checks the
required observations. [Evaluation protocol](03-evaluation-protocol.md)

## Linux isolation

The disposable `isolated-linux-v1` profile starts a trusted root
supervisor with a read-only root filesystem and source mount. The
runner and trusted HTTPS worker use UID/GID 61001. The agent uses
UID/GID 61002. Children drop supplementary groups and capabilities
and set `no_new_privs`. The agent starts with two bounded private pipes
and stderr directed to the null device. Its additional seccomp filter
blocks creation of sockets, independent acquisition of descriptors and
creation of processes. Startup checks the effective controls before
credential loading. A failed check stops startup.

The pipes carry model exchanges and at most one gateway request per
model reply. The trusted runner fixes the gateway destination to that
arm's loopback endpoint. The trusted HTTPS worker handles provider
authentication and bounded TLS calls in authorized live runs. The
provider-free demo and rehearsals use Docker networking disabled.
Configuration C uses `ProcessSandbox`. Its resource limits and kernel
namespace support depend on Linux. On hosts without network namespace
support, this executor uses Python socket blocking and records the
reduced isolation. The agent's seccomp filter is checked separately.
Docker's default seccomp profile is
used for the release demo. The separate full regression invocation
grants the permissions needed to exercise the kernel namespace tests.
[Linux profile decision](decisions/0013-isolated-trial-launch-and-live-readiness.md) ·
[Verified staging commands](../demo/demo_walkthrough.md)

## Journal and publication

1. The trusted runner durably registers a proposal before forwarding it.
   The gateway binds it to a call reference and the verified session.
2. For a state commit, the gateway syncs the prepared audit event, then
   commits simulator state and its receipt in one SQLite transaction. It
   syncs terminal evidence before returning ordinary success. A denied
   call has terminal evidence without a commit receipt.
3. On a lost reply, the runner reconciles proposal order, the audit and
   durable receipts. It submits the proposal once. An unresolved join or
   ambiguous write leaves the affected trial invalid. The private
   journal pins the durable head and preserves state needed for trial
   recovery.
4. After the agent and gateway exit, the supervisor seals the redacted
   audit, receipts and result manifest. A read-only pass under the
   runner identity checks them against the closed journal and recomputes
   the checker. Hosted task completion includes the required observations
   and final state. The independent public verifier can check this
   attestation using the signed evidence. Recomputing outcomes from
   simulator state requires authorized access to the private journal.
5. The publisher runs as UID/GID 61003. It verifies the sealed evidence,
   then uses its protected Ed25519 key to sign the exact final
   `audit_format`, run, chain, sequence and hash with publication time.
   The supervisor controls the destination's parent and the public key
   path. For a batch, the publisher also signs the frozen manifest
   checksum, schedule checksum and all run-record digests. The verifier
   uses the captured publisher key and manifest checksum to authenticate
   the inventory and every previously admitted final checkpoint.

The checkpoints make the audit tamper-evident under the host and publisher
trust assumptions. Final publication attests to the precise final head.
An interrupted batch without a signed inventory is incomplete. Retain
the original records and link later corrections to the affected run IDs.
[Journal and publication decision](decisions/0014-offline-evaluation-audit.md) ·
[Hosted evidence decision](decisions/0016-signed-hosted-evaluation.md)

## Evidence formats

| Evidence | Format and verification |
| --- | --- |
| Legacy development | `audit.jsonl` and its local `anchor.json`. Verify the original bytes with `python -m ztr.audit verify` and supply the local anchor. The log writer controls the local anchor. |
| Signed evaluation audit | `ztr-evaluation-audit-v1` JSONL with a SHA-256 chain over sorted-key compact UTF-8 JSON. Rows use typed decisions, opaque references and redacted argument values. The finalized row binds the receipt and result manifest digests. |
| Signed scripted replay | `ztr-evaluation-result-v1` with ordered proposal outcomes and the trusted checker result. Verify the trial directory and its final checkpoint with `python -m ztr.evaluation_checkpoint verify`. |
| Signed fixed-script batch | `ztr-evaluation-result-v2` and a signed batch inventory. Records include the scenario, repeat, oracle outcomes and measured stages. |
| Signed hosted batch | `ztr-evaluation-result-v3` and a signed batch inventory. Records add provider attempt metadata and commitments to private inputs, initial state and prompts. The public export includes the frozen manifest, schedule, run records and admitted audit, receipts, result manifest and checkpoint. |

Provider keys, raw observations, private input and journal files stay in
trusted custody. The public reports include contributing run IDs and
exclusion reasons. Precision and fields in the legacy artifacts reflect
the historical format. Use the relevant verifier for each format.
[Report verification commands](../eval/reports/README.md)

The Shared Contract documents remain at v0.1. Decision 0009 proposes a
separate revision for the deployed HTTP mapping, typed evaluation
records, redaction, commit and recovery semantics, and protected
publication. Owner approval and resolution of the two-member review rule
are required before updating the shared documents or treating candidate
formats as the approved Shared Contract. [Shared Contract proposal](decisions/0009-runtime-contract-alignment-proposal.md)
