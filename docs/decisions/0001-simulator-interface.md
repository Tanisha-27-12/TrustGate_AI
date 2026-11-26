# Decision 0001: simulator boundary

- **Choice:** Keep `apply_tool(state, tool, args, ctx)` pure and stub-compatible, with state ownership, reset, and success-oracle facts on `Simulator`.
- **Rationale:** This preserves the current runtime tool names and state fields while keeping invalid calls side-effect free. Contract names are translated only in `sim/contract_adapter.py`.
- **Consequence:** The gateway runner must allow and select the new simulator module in a separate change. Network configuration inspection tools are simulator-only until the contract and runtime registry define them.
- **Status:** Implemented in `sim/`; reviewer: pending.
