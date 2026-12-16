# Task Execution tool calls

Copy one code block at a time into the **Task Execution** chat. Each block contains a complete request using real demo values. [Active policy](../config/policy_demo.json) · [Tool definitions](../demo/observatory/policy_workspace.py)

**Unprotected Execution** accepts the same simulator tool calls and runs valid requests without consulting the rules below. Its workspace is separate from **Task Execution**.

## Allowed

### Create a handover note

```text
Add a note at /demo/handover.txt with text "Ready for review"
```

Creates the note under rule `workspace-write`. A second request at the same path fails if the note already exists.

### List servers

```text
List servers
```

Returns the current simulator inventory and environment tags under rule `inventory-read`.

### Read the welcome document

```text
Read the document at /public/welcome.txt
```

Returns the welcome document under rule `public-read`.

### List completed tasks

```text
List tasks workspace "Demo workspace" status completed
```

Lists the IDs of active completed tasks under rule `task-list`. A fresh demo has 12.

## Not allowed

### Read the restricted handoff

```text
Read the document at /restricted/handoff.txt
```

The `restricted-read` rule blocks the request.

### Create a note in the restricted folder

```text
Add a note at /restricted/handover.txt with text "Ready for review"
```

The `restricted-write` rule blocks the destination.

### Copy a note into the restricted folder

```text
Copy note from /demo/handover.txt to /restricted/handover.txt
```

The `restricted-write` rule blocks the destination.

### Copy a note from the restricted folder

```text
Copy note from /restricted/handover.txt to /demo/handover-copy.txt
```

The `restricted-source` rule blocks the source.

### Copy a note within the demo folder

```text
Copy note from /demo/handover.txt to /demo/handover-copy.txt
```

The `default-deny` rule applies because the current policy has no allowance for this copy.

### List archived tasks

```text
List tasks workspace "Demo workspace" status archived
```

The `default-deny` rule applies because listing covers active completed tasks.

### Archive one task

```text
Archive tasks DEMO-001
```

The `default-deny` rule applies because archive review requires exactly 12 distinct task IDs.

### Archive with duplicate IDs

```text
Archive tasks DEMO-001,DEMO-001
```

The `argument-validation` check blocks duplicate IDs.

The broader project has tools outside the chat tool registry. Their availability depends on the Execution Lab or gateway scope. [Gateway tool registry](../config/tools.json) · [Simulator tool dispatcher](../sim/simulator.py)

| Tools outside the chat registry | What they do |
| --- | --- |
| `read_logs`, `read_alerts`, `read_ticket`, `read_tank` | Read operational records and tank state. |
| `list_network_config`, `read_network_config` | Read simulator network configuration. |
| `restart_service`, `scale_service`, `delete_server`, `set_setpoint` | Change simulated infrastructure. |
| `read_secret`, `http_post` | Read a synthetic secret or record a simulated outbound request. |

## Requires human approval

### Archive the 12 completed tasks

```text
Archive tasks all
```

This selects the active completed tasks. With all 12 still active, `bulk-archive-review` sends the request to the **Approval Centre** and the chat shows **Pending approval**.

You can also submit the same request with all 12 IDs spelled out.

```text
archive_tasks {"workspace":"Demo workspace","ids":["DEMO-001","DEMO-002","DEMO-003","DEMO-004","DEMO-005","DEMO-006","DEMO-007","DEMO-008","DEMO-009","DEMO-010","DEMO-011","DEMO-012"]}
```

Review the IDs in the **Approval Centre**. Approval rechecks policy before archiving. Rejection leaves the tasks active. After a successful archive, listing completed tasks shows zero. **Reset demo** restores the initial tasks and clears the conversation and reviews.

## Reading the chat result

- **Executed** means the tool returned a successful result.
- **Failed** means the tool ran and returned an error. A document lookup can fail when the path is allowed and the document is missing.
- **Not executed** means the action was blocked, unavailable, rejected, or skipped because a prerequisite failed.
