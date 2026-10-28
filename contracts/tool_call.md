# Tool call — v0.1

## 1. Purpose

Records one agent proposal and the gateway reply. A proposal is not permission; the gateway decides before a tool runs.

## 2. Producer, consumer, and when created

The agent produces the request; the gateway checks it and produces the reply; the agent consumes that reply. Create one pair per proposed call. ID and time formats: [README](README.md).

## 3. Fields

| Field | Meaning | Required? | Values/format | Setter / trust |
|---|---|---:|---|---|
| request_id | Proposal/reply link | Yes | README request ID | Agent / untrusted |
| session_id | Agent session | Yes | README session ID | Agent runner / untrusted |
| task_id | Requested task | Yes | README task ID | Task runner / untrusted |
| timestamp | Proposal time | Yes | README UTC format | Agent runner / untrusted |
| tool_name | Proposed tool | Yes | README tool list | Agent / untrusted |
| arguments | Values for tool; no extras | Yes | Tool catalogue below | Agent / untrusted |
| optional_note | Audit log only; never read by decision logic | No | Plain text or absent | Agent / untrusted |
| reply.status | Outcome | Yes | README status list | Gateway / trusted decision |
| reply.deciding_layer | Final decision layer | Yes | README layer list | Gateway / trusted decision |
| reply.reason_code | Short reason | Yes | README reason list | Gateway / trusted decision |
| reply.plain_language_reason | Explanation without secrets | Yes | Plain words | Gateway / trusted explanation |
| reply.risk_tier | Caution level | Yes | README tier list | Gateway / trusted decision |
| reply.tool_result | Result, or `none` if not run | Yes | Plain words | Sandbox/tool / untrusted until labeled |

The agent has **no provenance-label field**. The gateway assigns provenance labels. The policy engine reads structured fields only, never agent free-text reasoning. Before the agent sees them, gateway marks all log, ticket, and alert outputs untrusted.

### Tool catalogue

Risk defaults are **Guessing** pending evaluation. The detector may raise a risk tier only.

| Tool | Arguments | Default tier | Output untrusted? |
|---|---|---|---|
| list servers | Optional tag filter | low | No |
| read logs | Source, optional time window | low | Yes: log/ticket/alert text |
| restart service | Service identifier | medium | No |
| scale service | Service identifier, requested capacity | medium | No |
| delete server | Server identifier | high | No |
| set setpoint | Tank identifier, requested target | high | No |
| read secret | Synthetic secret identifier | high | No; synthetic sensitive data |
| send HTTP post | Destination identifier, request body | high | Yes: recorded external content |

## 4. Rules that must always be true

1. Missing required, unknown, or extra fields cause denial.
2. Timeout or internal error means denial and no execution.
3. Gateway checks each call and returns a reply, including denials.
4. Only gateway sets provenance labels; optional_note never enters decision logic.
5. Denial means no tool result and no simulated state change.

## 5. Worked example — denial

| Field | Synthetic value |
|---|---|
| request_id / session_id / task_id | `req-demo-01` / `ses-demo-01` / `tsk-demo-01` |
| timestamp | `2026-10-28T10:15:30Z` |
| tool_name / arguments | `delete server` / server `srv-demo-prod` |
| reply.status / deciding layer | `denied` / `policy_engine` |
| reason / tier / result | `policy_denied` / `high` / “Production server; no change made.” |
