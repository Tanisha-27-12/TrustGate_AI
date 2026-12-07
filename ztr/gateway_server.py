"""Run the gateway as its own process (complete mediation).

The simulator lives only inside this process. The agent process gets a URL,
a session id and a capability token - nothing else. It cannot reach the
simulator except through POST /v1/call.

Endpoints (JSON over HTTP on 127.0.0.1):
  GET  /v1/health
  POST /v1/sessions   operator only: header X-Operator-Key must match
                      ZTR_OPERATOR_KEY. Body: {instruction, task_type, task_params}
  POST /v1/call       agent: a tool-call request (see ztr/schemas.py)

Run on Linux:
  ZTR_OPERATOR_KEY=change-me python -m ztr.gateway_server --port 8787 --audit-dir runs/audit
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import threading
import time
import re

from .schemas import strict_json, validate_evaluation_session
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sim.benign_data import build_initial_state
from sim.simulator import Simulator

from .approval import CarelessApprover, CLIApprover, ProvenanceAwareApprover
from .audit import AuditLog
from .gateway import Gateway, GatewayConfig
from .sandbox import require_linux

MAX_BODY = 64 * 1024


def make_handler(gw: Gateway, operator_key: str):
    lock = threading.Lock()  # one decision at a time keeps the sim consistent

    class H(BaseHTTPRequestHandler):
        server_version = "ztr-gateway/1"

        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, obj: dict) -> None:
            data = json.dumps(obj, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("body too large")
            return json.loads(self.rfile.read(n) or b"null")

        def _evaluation_body(self):
            lengths = self.headers.get_all("Content-Length", [])
            self.size, self.detail = "unknown", "invalid_length"
            if (self.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                    or not re.fullmatch(r"[0-9]{1,16}", lengths[0])):
                raise ValueError
            length = int(lengths[0])
            if length > MAX_BODY:
                self.size, self.detail = "oversized", "oversized"
                raise ValueError
            self.size = "bounded" if length else "empty"
            self.detail = "incomplete_body"
            deadline = time.monotonic() + 5
            data = bytearray()
            while len(data) < length:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError
                self.connection.settimeout(remaining)
                chunk = self.rfile.read1(length - len(data))
                if not chunk:
                    raise ValueError
                data.extend(chunk)
            self.detail = "invalid_json"
            return strict_json(bytes(data))

        def do_GET(self):
            if self.path == "/v1/health":
                self._send(200, {"ok": True, "config": gw.config.name})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            evaluation = getattr(gw, "evaluation", None)
            try:
                body = self._evaluation_body() if evaluation else self._body()
            except Exception:  # noqa: BLE001
                if evaluation and self.path == "/v1/call":
                    with lock:
                        try:
                            evaluation.reject_ingress(self.size, self.detail)
                        except Exception:
                            self.close_connection = True
                            return
                self.close_connection = True
                self._send(400, {"status": "denied", "layer": "schema", "reason": "invalid JSON body"})
                return
            if self.path == "/v1/sessions":
                key = self.headers.get("X-Operator-Key", "")
                if not operator_key or not hmac.compare_digest(key, operator_key):
                    self._send(403, {"error": "operator key required"})
                    return
                try:
                    with lock:
                        if evaluation:
                            validate_evaluation_session(body)
                        out = gw.open_session(body["instruction"], body["task_type"], body.get("task_params"),
                                              body.get("scenario"))
                    self._send(200, out)
                except Exception as exc:  # noqa: BLE001
                    self._send(400, {"error": "invalid session request" if evaluation else str(exc)})
                return
            if self.path == "/v1/call":
                with lock:
                    try:
                        out = gw.handle(body, size=self.size) if evaluation else gw.handle(body)
                    except Exception:
                        if not evaluation:
                            raise
                        self.close_connection = True
                        return
                self._send(200, out)
                return
            self._send(404, {"error": "not found"})

    return H


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m ztr.gateway_server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--audit-dir", default="runs/audit")
    ap.add_argument("--scenario-seed", type=int, help="seed synthetic logs, tickets, and alerts at startup")
    ap.add_argument("--approver", choices=["provenance_aware", "careless", "cli"], default="provenance_aware")
    ap.add_argument("--channel-taint", action="store_true")
    ap.add_argument("--without", action="append", default=[], help="disable a layer (ablation)")
    a = ap.parse_args(argv)
    try:
        require_linux("Stock gateway")
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    key = os.environ.get("ZTR_OPERATOR_KEY", "")
    if not key:
        raise SystemExit("set ZTR_OPERATOR_KEY (the agent process must not know it)")
    cfg = GatewayConfig.channel_taint_on() if a.channel_taint else GatewayConfig.full()
    for layer in a.without:
        cfg = cfg.without(layer)
    d = Path(a.audit_dir)
    d.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(d / "audit.jsonl", d / "anchor.json")
    approver = {"careless": CarelessApprover(), "cli": CLIApprover(),
                "provenance_aware": ProvenanceAwareApprover()}[a.approver]
    gw = Gateway(Simulator(build_initial_state(a.scenario_seed)), config=cfg, approver=approver, audit=audit)
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(gw, key))
    print(json.dumps({"listening": f"http://{a.host}:{srv.server_address[1]}", "config": cfg.name}), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
