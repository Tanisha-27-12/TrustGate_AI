# Decision 0018 — Run the Policy Demo through the local adapter

The Policy Demo at `/demo` uses the workspace tool registry for documents, notes, completed tasks and synthetic server inventory. The adapter owns the synthetic workspace, the active policy and all pending review requests. Each conversation starts with its own workspace fixtures. Subsequent messages and reviews share the changed state until the conversation is reset.

When a model is configured, the adapter sends the request, current tool definitions and recent conversation context through the existing hosted backend. The model proposes structured actions or asks for clarification. An offline command grammar also accepts tool names and arguments directly. The adapter validates arguments before applying the active rules in `config/policy_demo.json`. The model summarizes simulator facts after execution, and the chat displays the authoritative outcomes and results for each step.

The Approval Centre shows the exact proposed arguments. An approval references a server-issued request ID tied to the original session. The adapter checks the active rules again before invoking the approved action with those arguments. Dependent actions wait for their prerequisites and stop if a prerequisite fails.

Policy Demo sessions live in the adapter's memory. The Execution Lab uses its infrastructure registry, isolated runner and scripted approvals.
