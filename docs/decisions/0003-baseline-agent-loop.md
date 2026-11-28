# Decision 0003: baseline agent boundary

## Context

The baseline agent needs one strict proposal per turn, a record of each step, and a replaceable backend and transport. The runtime tool schema is `config/tools.json`; the simulator tool registry and adapter are placeholders or absent on `member1-task-library-phase`.

## Decision

The agent parses one JSON tool action or a local finish action. It does not retry malformed output or errors. Tool descriptions and argument validation come from `config/tools.json`. Provider settings record provider, model, temperature, and seed. Gemini Flash-Lite is labelled as the main model, and OpenRouter's free router as a separate option; neither provider is implemented here. The gateway transport accepts a ready `GatewayClient` handle; session setup stays in the runner. Configuration A uses a plain operations-assistant prompt. Direct simulator access is confined to the direct transport module.

## Consequences

Malformed output, provider errors, timeouts, transport errors, and the step limit stop the run with a recorded reason. Finish text is not a success oracle. Real gateway integration and simulator-backed evaluation remain to be verified because the required simulator implementation and evaluation-ready task definitions are absent on this branch.

## Dependencies and open questions

- `ztr/client.py` requires `base_url`, `session_id`, and `capability` at construction; it does not open sessions or obtain credentials. The runner that supplies the ready handle must own that setup.
- `sim/tools/tool_definitions.py` is a placeholder, and `sim/contract_adapter.py` is absent here. Tool descriptions therefore use the runtime schema until the simulator registry interface is available.
- `agent/task_library/README.md` documents `tasks.py`, but that module is absent here. Parameterized success-oracle checks for every evaluation-ready task are to be verified when the task library is present.
- `contracts/tool_call.md` uses display names and argument labels such as “read logs” and “source”; the runtime schema uses names such as `read_logs` and argument `service`. This mismatch needs a separate contract update or agreed adapter interface.

## Status

Open pending simulator and task-library interfaces and real-gateway integration in a supported environment.
