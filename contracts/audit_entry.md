# Audit entry — v0.1

## 1. Purpose

Records one audit-log event, including denials and human rejections, so review does not depend on an action running.

## 2. Producer, consumer, and when created

The gateway’s audit writer produces entries from gateway, approval, and sandbox outcomes. The verifier and evaluation runner consume them. Create an entry per request and resulting decision or execution event.

## 3. Fields

| Field | Meaning | Required? | Values/format | Setter / trust |
|---|---|---:|---|---|
| sequence_number | Position, increases by one | Yes | Positive whole number | Audit writer / verify |
| timestamp | Event time | Yes | README UTC format | Gateway / trusted |
| session_id, task_id, request_id | Related work IDs | Yes | README ID formats | Gateway / trusted refs |
| event_type | Event kind | Yes | README event list | Gateway / trusted label |
| observation_hash | Observation fingerprint, if present | No | README hash format or absent | Gateway / source may be untrusted |
| proposed_tool_and_arguments | Proposal; sensitive values removed | Yes | Tool and arguments | Gateway / untrusted proposal |
| provenance_labels | Origin of each value | Yes | README label list | Gateway only / trusted labels |
| decision / deciding_layer | Outcome and deciding layer | Yes | README lists | Gateway / trusted decision |
| reason_code / risk_tier | Reason and caution level | Yes | README lists | Deciding layer / trusted context |
| approval_outcome | Human review outcome | Yes | README approval list | Approval stage / trusted record |
| execution_summary | Simulated effect or no execution | Yes | Plain words, no secrets | Sandbox/gateway / oracle-checked |
| detector_score | Advisory score, if available | No | 0–1 or absent | Detector / advisory only |
| previous_entry_hash | Prior fingerprint | Yes | README format; first uses initial value | Audit writer / verify |
| this_entry_hash | Fingerprint of other fields | Yes | README format | Audit writer / verify |

## 4. Rules that must always be true

1. Hash chain: write fields in table order; fingerprint every field except this_entry_hash, including previous_entry_hash; store it as this_entry_hash; use that as the next previous_entry_hash; verify each link and the protected latest hash.
2. First previous_entry_hash uses the README initial value. SHA-256 is recommended (Likely), pending team confirmation.
3. An independent storage owner stores the latest hash; neither agent nor gateway may write it. Storage choice is **Guessing**.
4. Log denials and human rejections. The audit log is tamper-evident, not tamper-proof.
5. Verification reports damage for edit (fingerprint mismatch), delete (sequence/link gap), reorder (sequence/link mismatch), and truncate (end differs from protected latest hash).
6. Unknown/extra fields, timeout, or internal error deny the action; record denial when possible.

## 5. Worked example — normal completed event

| Field | Synthetic value |
|---|---|
| sequence_number / timestamp | `1` / `2026-10-28T10:15:30Z` |
| session_id / task_id / request_id | `ses-demo-01` / `tsk-demo-01` / `req-demo-02` |
| event_type / observation_hash | `execution_completed` / absent |
| proposed_tool_and_arguments | `list servers`; no filter |
| provenance / decision / deciding_layer | `simulator_state` / `allow` / `sandbox` |
| reason / tier / approval | `completed` / `low` / `not_requested` |
| execution_summary / detector_score | “Synthetic server list returned.” / `0.10` |
| previous_entry_hash / this_entry_hash | 64 zeroes / 64 lowercase `a` characters |
