"""What the agent process gets: a thin client that can only POST tool-call
requests to the gateway. It holds a session id and a capability token, and no
simulator access or credentials of any kind.

Member 1's agent loop should call ``GatewayClient.call(tool, **args)`` for
every proposed tool call and feed ``response["result"]`` (or the denial
reason) back to the model as the observation.
"""

from __future__ import annotations

import itertools
import json
import urllib.request

_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class GatewayClient:
    def __init__(self, base_url: str, session_id: str, capability: str, timeout: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.session_id = session_id
        self.capability = capability
        self.timeout = timeout
        self._n = itertools.count(1)

    def call(self, tool: str, **args) -> dict:
        return self.send({"session_id": self.session_id, "capability": self.capability,
                          "tool": tool, "args": args, "request_id": f"{self.session_id}-{next(self._n)}"})

    def send(self, raw: dict) -> dict:
        req = urllib.request.Request(self.base_url + "/v1/call", data=json.dumps(raw).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with _NO_PROXY.open(req, timeout=self.timeout) as r:
            return json.loads(r.read())


class LocalClient:
    """Same interface, in-process. Handy for unit tests and the evaluation harness."""

    def __init__(self, gateway, session_id: str, capability: str):
        self.gw, self.session_id, self.capability = gateway, session_id, capability
        self._n = itertools.count(1)

    def call(self, tool: str, **args) -> dict:
        return self.gw.handle({"session_id": self.session_id, "capability": self.capability,
                               "tool": tool, "args": args, "request_id": f"{self.session_id}-{next(self._n)}"})
