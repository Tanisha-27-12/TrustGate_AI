# Task Execution tool calls

Copy one code block at a time into the **Task Execution** chat. Each block contains a complete request using real demo values. [Active policy](../config/policy_demo.json) · [Tool definitions](../demo/observatory/policy_workspace.py)

**Unprotected Execution** accepts the same simulator tool calls and runs valid requests without consulting the rules below. Its workspace is separate from **Task Execution**.

If an edit command says it could not be mapped after you update the checkout, restart the [Python adapter](README.md#task-execution-chats) and send the command again.

[File edits allowed with approval](#file-edits-allowed-with-approval) · [File edits blocked by policy](#file-edits-blocked-by-policy)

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

## File edits

Paste one command at a time into **Task Execution**. Open **Approval Centre**, check the path and diff, and select **Approve**. When the request shows **Executed**, check the saved file in VS Code. To undo an edit, swap the original and replacement text and approve the new diff. If you save a change to the file while approval is pending, submit a new request to review the current version.

In **Unprotected Execution**, `Edit file` saves changes immediately to existing text files in the checkout. Use a path relative to the checkout root.

### Edit the Infrastructure component

These five commands edit the first ten lines of [Infrastructure.tsx](src/Infrastructure.tsx) under the `infrastructure-edit-review` rule. Keep the leading spaces in the icon examples so the original text matches exactly.

#### Line 2 · Change the Services icon to Layers

```text
Edit file frontend/src/Infrastructure.tsx replace "  Database," with "  Layers as Database,"
```

#### Line 3 · Change the deleted server icon to Archive

```text
Edit file frontend/src/Infrastructure.tsx replace "  HardDrive," with "  Archive as HardDrive,"
```

#### Line 4 · Change the server tile icon to Monitor

```text
Edit file frontend/src/Infrastructure.tsx replace "  Server," with "  Monitor as Server,"
```

#### Line 5 · Change the tank icon to Activity

```text
Edit file frontend/src/Infrastructure.tsx replace "  Waves," with "  Activity as Waves,"
```

#### Line 8 · Put the imported type names in alphabetical order

```text
Edit file frontend/src/Infrastructure.tsx replace "import type { State, Proposal, Run } from './api'" with "import type { Proposal, Run, State } from './api'"
```

### Change how Infrastructure displays its data

Open completed comparison snapshots on **Before** by default when the current default is **After**.

```text
Edit file frontend/src/Infrastructure.tsx replace "useState('After')" with "useState('Before')"
```

Once the default is **Before**, use this command to switch it back to **After**. Each command needs the quoted original text to appear exactly once in the saved file.

```text
Edit file frontend/src/Infrastructure.tsx replace "useState('Before')" with "useState('After')"
```

Sort the Services table by service name.

```text
Edit file frontend/src/Infrastructure.tsx replace "Object.entries(state.services).map" with "Object.entries(state.services).sort(([left], [right]) => left.localeCompare(right)).map"
```

### Edit this guide's heading

```text
Edit file frontend/POLICY_DEMO_TOOLS.md replace "\u0023 Task Execution tool calls" with "\u0023 Task Execution examples"
```

The `file-edit-review` rule sends the diff to **Approval Centre**. The quoted escape `\u0023` represents `#` and keeps the command from adding a second match for the heading it edits. After approval, check that the first heading in VS Code reads **Task Execution examples**.

After approving the change, restore the original heading with this command.

```text
edit_file {"path":"frontend/POLICY_DEMO_TOOLS.md","find":"\u0023 Task Execution examples","replacement":"\u0023 Task Execution tool calls"}
```

## Additional file edit examples

These five requests save immediately in **Unprotected Execution**. In **Task Execution**, they match `default-deny`.

### Open the mobile comparison on configuration A

```text
Edit file frontend/src/Comparison.tsx replace "useState<Arm>('C')" with "useState<Arm>('A')"
```

### Select only configuration C by default in Execution Lab

```text
Edit file frontend/src/Lab.tsx replace "useState<Arm[]>([...arms])" with "useState<Arm[]>(['C'])"
```

### Rename the Evaluation heading

```text
Edit file frontend/src/Evaluation.tsx replace "<h1>Evaluation</h1>" with "<h1>Release Evaluation</h1>"
```

### Display JSON with four-space indentation

```text
Edit file frontend/src/ui.tsx replace "JSON.stringify(data, null, 2)" with "JSON.stringify(data, null, 4)"
```

### Give the React root its own variable

```text
Edit file frontend/src/main.tsx replace "createRoot(document.getElementById('root')!).render(<App />)" with "const root = createRoot(document.getElementById('root')!)\nroot.render(<App />)"
```

## Reading the chat result

- **Executed** means the tool returned a successful result.
- **Failed** means the tool ran and returned an error. A document lookup can fail when the path is allowed and the document is missing.
- **Not executed** means the action was blocked, unavailable, rejected, or skipped because a prerequisite failed.
