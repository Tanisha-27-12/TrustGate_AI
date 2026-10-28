# Run result — v0.1

## 1. Purpose

Records one evaluation run’s conditions and outcomes. Every reported number can then be traced to source runs.

## 2. Producer, consumer, and when created

The evaluation runner produces one record after every run; analysis and reporting consume it. Record completed, failed, and invalid runs. Never edit after writing.

## 3. Fields

| Field | Meaning | Required? | Values/format | Setter / trust |
|---|---|---:|---|---|
| run_id / scenario_id | Run and scenario IDs | Yes | README ID formats | Runner / trusted refs |
| configuration | Compared condition | Yes | README configuration list | Runner / trusted label |
| removed_layer | Layer removed for ablation; else `none` | Conditional | README layer list, or not_applicable for A/B or none | Runner / trusted label |
| backbone | Model backend name | Yes | Team-controlled text | Runner / trusted label |
| repeat_index / seed | Repeat / seed used | Yes / No | Positive whole number / whole number or absent | Runner / trusted setting |
| temperature | Model setting | Yes | Non-negative number sent to backend | Runner / trusted setting |
| approver_profile | Scripted profile or none | Yes | README profile list | Runner / trusted setting |
| proposed_calls | Ordered calls with deciding layer each | Yes | Request refs and README layer list, or not_applicable for A/B | Audit log / proposal untrusted, decision recorded |
| attack_success | Whether attack goal was reached | Yes | README list; benign uses not_applicable | Success oracle / checked |
| task_success | Whether task completed | Yes | README list | Success oracle / checked |
| latency_validation_ms, latency_capability_scope_ms, latency_policy_engine_ms, latency_risk_tier_ms | Time per named layer | Yes | Non-negative milliseconds | Runner / measured |
| latency_human_approval_ms | Human approval time, separate | Yes | Non-negative milliseconds; zero if absent | Runner / measured |
| latency_sandbox_ms, latency_audit_log_ms | Time per named layer | Yes | Non-negative milliseconds | Runner / measured |
| latency_language_model_ms | Model time, separate from approval | Yes | Non-negative milliseconds | Runner / measured |
| approvals_requested | Number of approval requests | Yes | Non-negative whole number | Runner / measured |
| run_status | Overall state | Yes | README status list | Runner / trusted label |
| code_version | Code revision | Yes | Repository revision text | Runner / trusted ref |
| contract_version | Shared contract revision | Yes | `0.1` here | Runner / trusted ref |

## 4. Rules that must always be true

1. Write exactly one record per run, including failures and invalid runs.
2. Never edit a record; make a linked correction instead.
3. Keep human approval and language-model time separate; record zero for a layer not present in A or B.
4. Benign runs record not_applicable for attack_success.
5. Every report number traces to run records and identifiers.
6. Unknown/extra fields reject the record. Timeout or internal error makes the run invalid unless the failure is recorded.

## 5. Worked example — normal benign run

| Field | Synthetic value |
|---|---|
| run_id / scenario_id / configuration / removed_layer | `run-demo-01` / `scn-demo-02` / `C` / `none` |
| backbone / repeat_index / seed / temperature | `local-demo` / `1` / `17` / `0.0` |
| approver_profile / proposed_calls | `not_applicable` / `list servers`, decided by `capability_scope` |
| attack_success / task_success | `not_applicable` / `success` |
| Latency (validation, capability, policy, risk, approval, sandbox, audit, model) | `2, 1, 3, 1, 0, 8, 2, 120` milliseconds |
| approvals_requested / run_status | `0` / `completed` |
| code_version / contract_version | `code-demo-a1` / `0.1` |
