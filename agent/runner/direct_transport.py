"""Configuration A in-process transport. The runner owns the simulator handle."""

class DirectTransport:
    def __init__(self, session_handle):
        self.session_handle = session_handle

    def call(self, tool, **arguments):
        from sim.simulator import apply_tool

        state = self.session_handle.snapshot()
        result, updated = apply_tool(state, tool, arguments)
        self.session_handle.commit(updated)
        return {"result": result, "status": "ok"}

