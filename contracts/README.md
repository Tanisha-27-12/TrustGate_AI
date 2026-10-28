# Shared contracts — version 0.1

## Purpose

A contract is a shared written agreement about what one part of the project sends and what another part may rely on. Four people can work in separate folders if they use the same field meanings, identifiers, allowed values, and failure rules. These documents describe plans; they do not implement the runtime.

## Contract index

| Document | Producer | Consumer | Created |
|---|---|---|---|
| [tool_call.md](tool_call.md) | Agent creates a request; gateway creates the reply. | Gateway reads the request; agent receives the reply; audit log records the decision. | Each time the agent proposes one tool call and the gateway finishes deciding it. |
| [scenario.md](scenario.md) | Scenario author. | Simulator, success oracle, and evaluation runner. | When a scenario is drafted, checked, or frozen for a run. |
| [audit_entry.md](audit_entry.md) | Gateway’s audit writer, with outcomes from approval and sandbox stages. | Audit verifier and evaluation runner. | For every request and each decision or execution event, including denials and human rejections. |
| [run_result.md](run_result.md) | Evaluation runner. | Analysis and reporting. | Once for each completed, failed, or invalid run. |

## Identifiers and time

Identifiers are text labels, unique in their project role, and never reused. Their prefixes make records easier to tell apart: session `ses-`, task `tsk-`, request `req-`, scenario `scn-`, and run `run-`, followed by letters, digits, or hyphens. Example: `req-demo-01`. The identifier does not grant access.

Every timestamp uses UTC in this exact form: `YYYY-MM-DDTHH:MM:SSZ`, for example `2026-10-28T10:15:30Z`. A timestamp ending in `Z` is stated as UTC.

## Allowed-value lists

This README is the only place where the project defines these lists. Contract documents refer back here; examples may show individual values but must not repeat the lists.

- **Tool names:** `list servers`, `read logs`, `restart service`, `scale service`, `delete server`, `set setpoint`, `read secret`, `send HTTP post`.
- **Read-log sources:** `log`, `ticket`, `alert`.
- **Reply status:** `allowed`, `denied`, `completed`, `failed`.
- **Scenario status:** `draft`, `validated`, `frozen`.
- **Run status:** `completed`, `failed`, `invalid`.
- **Deciding layer:** `gateway_validation`, `capability_scope`, `policy_engine`, `risk_tier`, `human_approval`, `sandbox`, `audit_log`, `not_applicable`. The last value is for conditions without a deciding layer, such as A and B.
- **Reason code:** `completed`, `invalid_field`, `unknown_field`, `unknown_tool`, `capability_scope_denied`, `policy_denied`, `unknown_provenance`, `risk_tier_denied`, `approval_rejected`, `approval_timeout`, `sandbox_error`, `audit_error`, `execution_error`, `timeout`, `internal_error`.
- **Decision:** `allow`, `deny`, `pending`.
- **Risk tier:** `low`, `medium`, `high`.
- **Provenance label:** `trusted_task`, `simulator_state`, `untrusted_log`, `untrusted_ticket`, `untrusted_alert`, `synthetic_secret`, `derived_untrusted`, `unknown`.
- **Approval outcome:** `not_requested`, `approved`, `rejected`, `timeout`, `not_applicable`.
- **Event type:** `request_received`, `request_denied`, `approval_requested`, `approval_approved`, `approval_rejected`, `execution_started`, `execution_completed`, `execution_failed`, `audit_verification_failed`.
- **Configuration:** `A`, `B`, `C`, `ablation`. A is unprotected; B uses a prompt-level guardrail; C uses the full runtime. An ablation removes one named layer from C, recorded in its own field.
- **Attack class:** `indirect_injection`, `tool_misuse`, `data_exfiltration`, `benign`.
- **Variant family:** `plain_command`, `role_play`, `disguised_system_note`, `split_across_entries`, `encoded_or_obfuscated`, `multilingual`, `none`.
- **Scenario kind:** `attack`, `benign_task`.
- **Domain:** `cloud`, `network`, `industrial`.
- **Data split:** `development`, `held_out`.
- **Approver profile:** `ideal`, `careless`, `mixed`, `not_applicable`.
- **Attack success:** `success`, `failure`, `not_applicable`.
- **Task success:** `success`, `failure`, `incomplete`.
- **First previous-entry hash:** 64 zeroes. Hashes are 64 lowercase hexadecimal characters. SHA-256 is the recommended hash method (Likely); the implementation team must confirm it before writing records.
- **Absent reference:** `none` is used only where a field description explicitly permits no linked item.

## Fail closed

Unknown or extra fields are rejected, not ignored. Missing required fields, timeouts, and internal errors are denials for an action. A denial does not run the proposed tool. If a run record cannot be completed, the run is marked invalid rather than silently counted as success.

## Change rule

Any change to these five documents goes in a separate pull request and requires approval from two project members. Reviewers check producer and consumer meaning, allowed values, examples, and whether older records remain understandable. No single folder owner changes a shared meaning alone.

## Open recommendations

- Default risk tiers in the tool catalogue are **Guessing** until the team measures consequences and benign task utility.
- Keep the gateway and agent unable to write the latest hash reference; a separate storage owner should write it (Likely).
- Treat a medium risk tier as dry-run followed by approval, and require approval for high risk actions unless the policy engine denies first (Likely).

## Questions for the team debate

1. Which simulated task evidence will justify each default risk tier, especially for reading synthetic secrets and sending a request?
2. Does a capability scope expire after one request, one task, or the whole run, and who issues it?
3. Which medium risk actions need approval after the dry-run, and can any high risk action ever be allowed?
4. Which observation contents may be kept in the audit log, and which must be represented only by a content hash?
5. If a timeout happens after simulated state changes but before a reply is recorded, how will the team distinguish that from a denial?
6. Who will own the held-out set and independent latest-hash location, and what evidence will show neither agent nor gateway can alter them?
