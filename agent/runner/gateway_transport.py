"""Transport adapter for a ready GatewayClient-compatible session handle."""

from ztr.client import GatewayClient


class GatewayTransport:
    def __init__(self, session_handle: GatewayClient):
        self.session_handle = session_handle

    def call(self, tool, **arguments):
        return self.session_handle.call(tool, **arguments)

