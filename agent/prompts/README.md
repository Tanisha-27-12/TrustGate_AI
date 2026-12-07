# Trial prompts

The hosted trial runner builds the common system prompt from
[`agent_prompt.md`](agent_prompt.md) and the descriptions and argument rules
in the tool registry. The operator's task is the first user message. The
model proposes one JSON action per turn. [Tool registry](../../config/tools.json)

Configuration B appends the guardrail to the common system prompt. A and C
share the same initial system prompt. C's gateway enforces capability scope.
The runner records the SHA-256 digest of the assembled system prompt with
each trial summary. [Guardrail](guardrail_prompt.md) [Runner](../runner/README.md)
