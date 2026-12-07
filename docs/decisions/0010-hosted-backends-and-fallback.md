# Decision 0010 — Hosted adapters and fallback

**Status** Implemented and verified with offline HTTP fixtures. Model
selection and live integration remain pending.

Use Gemini Interactions `/v1beta/interactions` with stateless text history,
and OpenRouter Chat Completions as the second provider. Encode gateway
observations as JSON-marked conversation data. Disable provider-native tools
and let `Agent` parse completed proposal text before it can reach transport.
[Gemini REST reference](https://aistudio.google.com/api-reference/interactions-api/create-interaction)
[OpenRouter REST reference](https://openrouter.ai/docs/api/api-reference/chat/create-a-chat-completion)

Give the trusted caller ownership of the HTTP sender and the per-attempt
metadata callback. Permit one OpenRouter attempt after a Gemini connection
failure, timeout, HTTP 429 or HTTP 500/502/503/504 within the same proposal
deadline. Treat other outcomes as terminal. Record submitted controls and
any returned model ID as observed request and response data. Applied
settings and exact checkpoints remain unverified.

The CLI continues to use `ScriptedBackend`. Live provider acceptance,
trusted sender integration and model selection need a separate phase.
[Backend documentation](../../agent/llm_backends/README.md)
[Decision 0009 proposal](0009-runtime-contract-alignment-proposal.md)
