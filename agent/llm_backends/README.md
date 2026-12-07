# Model backends

`ScriptedBackend` drives the scripted trial CLI. Hosted adapters implement the
same `ModelBackend.propose(messages)` interface for a trusted caller.
`GeminiBackend` and `OpenRouterBackend` require an explicit model ID, API key
and injected `HTTPSender`. Each returns proposal text to `Agent` for its
existing parser. The gateway mediates tool calls.

## Requests

- Gemini sends `POST /v1beta/interactions`, the revision in `.env.example`.
  It sends the system message in `system_instruction` and text history as
  `input` steps with `store: false`. It reads text from `model_output` steps
  and skips thought steps. [Gemini Interactions REST reference](https://aistudio.google.com/api-reference/interactions-api/create-interaction)
- OpenRouter sends `POST /api/v1/chat/completions`. It keeps the system,
  operator and assistant messages in order and requests one non-streaming
  completion. The request sets `provider.allow_fallbacks` to `false`.
  [OpenRouter Chat Completions reference](https://openrouter.ai/docs/api/api-reference/chat/create-a-chat-completion)
- Both encode each gateway observation as user-role conversation data with a
  `gateway_observation` JSON field. Both send an empty tool list and select
  `none` for native tool choice. Provider keys go in `x-goog-api-key` for
  Gemini and `Authorization: Bearer …` for OpenRouter.

## Fallback and deadlines

`FallbackBackend` starts each proposal with Gemini. It makes one OpenRouter
request if Gemini raises a connection failure or timeout, or returns HTTP
429, 500, 502, 503 or 504, and the proposal deadline has time remaining.
Each request receives the earlier of the shared monotonic deadline and its
adapter's local deadline. A shorter Gemini timeout can reserve time for
OpenRouter. Late successes are discarded. The sender owns the network I/O and
must enforce the absolute deadline through response body reads, send once
without retries or redirects, return HTTP statuses as received, and surface
timeouts and transient connection failures as `TimeoutError` and
`ConnectionError`.

Other HTTP statuses, authentication and configuration failures, unexpected
native tool calls, structured refusals, truncation, missing output text and
malformed provider responses are terminal. `Agent` stops with `timeout` for
a final timeout or `provider_error` for other provider failures. Completed
text, including a plain-text refusal or malformed proposal, goes to `Agent`'s
parser. Parser failure stops before transport and ends the proposal.

## Attempt metadata and verification

The optional `on_attempt` callback on either adapter receives an immutable
`ProviderAttempt` after every HTTP attempt. Supply the same callback to both
adapters to collect the fallback sequence. It receives provider, configured
model, returned model if available, elapsed milliseconds, a fixed outcome
category, the fallback flag and submitted generation settings. It carries no
prompts, raw response bodies, headers or credentials. A `success` category
means the adapter received completed text. The parser decides whether that
text is a valid proposal.

Both adapters can submit a seed and an output token limit. OpenRouter also
submits temperature. The selected Gemini revision omits temperature from
its request schema, so the common configured temperature is retained in
`settings` and is absent from the Gemini payload. `confirmed_settings`
remains `None` because these responses do not confirm the applied controls.
`returned_model` is the provider-reported model identifier when available
and is `None` when absent or unusable. This field cannot establish an exact
checkpoint or reproducibility. Fixture tests establish the request shape,
response handling and fallback behavior with synthetic data. Exact model
IDs, live compatibility and operational integration remain pending.

[Decision 0010](../../docs/decisions/0010-hosted-backends-and-fallback.md)
