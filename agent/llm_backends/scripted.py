"""Fixed-output backend for deterministic tests; it makes no network calls."""

from collections import deque

from .interface import BackendSettings


class ScriptedBackend:
    def __init__(self, outputs, *, provider="scripted", model="fixed-sequence", temperature=0.0, seed=None):
        self.settings = BackendSettings(provider, model, temperature, seed)
        self._outputs = deque(outputs)

    def propose(self, messages):
        if not self._outputs:
            raise RuntimeError("scripted backend exhausted")
        value = self._outputs.popleft()
        if isinstance(value, BaseException):
            raise value
        return value

