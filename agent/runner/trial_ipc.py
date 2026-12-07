"""Bounded JSON messages over the hosted trial child's private stdio pipes."""

import json
import os
import selectors
import time

MAX_FRAME_BYTES = 256 * 1024


class TrialIPC:
    def __init__(self, read_fd: int, write_fd: int):
        self._read_fd = read_fd
        self._write_fd = write_fd
        self._pending = bytearray()
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)

    def send(self, message: dict, deadline: float) -> None:
        frame = json.dumps(message, allow_nan=False).encode("ascii") + b"\n"
        if len(frame) > MAX_FRAME_BYTES:
            raise ValueError("oversized IPC frame")
        remaining = memoryview(frame)
        with selectors.DefaultSelector() as selector:
            selector.register(self._write_fd, selectors.EVENT_WRITE)
            while remaining:
                self._wait(selector, deadline)
                try:
                    written = os.write(self._write_fd, remaining)
                except BlockingIOError:
                    continue
                remaining = remaining[written:]

    def receive(self, deadline: float) -> dict:
        with selectors.DefaultSelector() as selector:
            selector.register(self._read_fd, selectors.EVENT_READ)
            while (end := self._pending.find(b"\n")) < 0:
                if len(self._pending) >= MAX_FRAME_BYTES:
                    raise ValueError("oversized IPC frame")
                self._wait(selector, deadline)
                try:
                    chunk = os.read(self._read_fd, min(8192, MAX_FRAME_BYTES - len(self._pending)))
                except BlockingIOError:
                    continue
                if not chunk:
                    if self._pending:
                        raise ValueError("incomplete IPC frame")
                    raise EOFError("IPC pipe closed")
                self._pending.extend(chunk)
        frame = self._pending[:end]
        del self._pending[:end + 1]
        try:
            message = json.loads(frame)
        except (ValueError, RecursionError):
            raise ValueError("invalid IPC JSON") from None
        if not isinstance(message, dict):
            raise ValueError("invalid IPC message")
        return message

    @staticmethod
    def _wait(selector, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not selector.select(remaining):
            raise TimeoutError("IPC deadline expired")
