#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""HTTPS mTLS receiver for peer public certificates (lab management port).

Listens on CERT_INGEST_PORT (default 50052). Clients must present a leaf
issued by the same lab CA (STEPPATH root). After TLS succeeds, POST body
JSON ``{component_id, pem}`` is written and registered via Fed-BioMed CLI.

Lab authorization checks before register:
- the posted PEM leaf must be the same certificate the client presented in
  the TLS handshake (a peer can only push its own certificate);
- ``component_id`` is bound to the client's DNS SAN on first use
  (``$FBM_PATH/pki/peer-bindings.json``); a later push for the same id from a
  different name is rejected with 403.

Server leaf CRT/KEY are re-loaded from disk on every accept so a prior
``step ca renew`` is visible without restarting the container.

Required env: CRT, KEY, STEPPATH, FBM_COMPONENT, FBM_PATH.
Optional: CERT_INGEST_PORT (default 50052), CERT_INGEST_CA (override CA PEM).
"""

from __future__ import annotations

import json
import os
import re
import ssl
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(f"cert_ingest_server: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def _ca_path() -> Path:
    override = os.environ.get("CERT_INGEST_CA")
    if override:
        return Path(override)
    step_path = Path(_require_env("STEPPATH"))
    candidate = step_path / "certs" / "root_ca.crt"
    if not candidate.is_file():
        print(
            f"cert_ingest_server: CA PEM missing at {candidate} "
            "(set CERT_INGEST_CA or run step ca bootstrap)",
            file=sys.stderr,
        )
        sys.exit(2)
    return candidate


COMPONENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class Forbidden(Exception):
    """Request is well formed but not allowed for this client."""


def _first_pem_der(pem_text: str) -> bytes:
    match = re.search(
        r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----",
        pem_text,
        re.DOTALL,
    )
    if not match:
        raise ValueError("pem has no CERTIFICATE block")
    return ssl.PEM_cert_to_DER_cert(match.group(0))


def _client_dns_name(peer_cert: dict) -> str:
    for kind, value in peer_cert.get("subjectAltName", ()):
        if kind == "DNS":
            return value
    raise Forbidden("client certificate has no DNS SAN")


def _check_binding(component_id: str, dns_name: str) -> None:
    """Trust on first use: one component_id stays bound to one DNS name."""
    path = Path(_require_env("FBM_PATH")) / "pki" / "peer-bindings.json"
    bindings = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    bound = bindings.get(component_id)
    if bound is not None and bound != dns_name:
        raise Forbidden(f"{component_id} is bound to {bound}, client is {dns_name}")
    if bound is None:
        bindings[component_id] = dns_name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(bindings, indent=2) + "\n", encoding="utf-8")
        print(f"cert_ingest_server: bound {component_id} -> {dns_name}", flush=True)


def _register(pem_text: str, component_id: str) -> None:
    fbm_component = _require_env("FBM_COMPONENT")
    fbm_path = _require_env("FBM_PATH")
    inbox = Path(fbm_path) / "pki" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    dest = inbox / f"peer-{component_id}.pem"
    dest.write_text(pem_text, encoding="utf-8")
    cmd = [
        "fedbiomed",
        fbm_component,
        "-p",
        fbm_path,
        "certificate",
        "register",
        "-pk",
        str(dest),
        "--component-id",
        component_id,
        "--upsert",
    ]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, text=True)


class PeerCertHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"cert_ingest_server: {self.address_string()} {fmt % args}", flush=True)

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if self.path != "/v1/peer-cert":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            component_id = str(payload["component_id"]).strip()
            pem = str(payload["pem"])
            if not COMPONENT_ID_RE.match(component_id) or not pem:
                raise ValueError("component_id ([A-Za-z0-9_-]+) and pem required")
            presented = self.connection.getpeercert(binary_form=True)
            if presented != _first_pem_der(pem):
                raise Forbidden("posted pem is not the client's TLS certificate")
            _check_binding(component_id, _client_dns_name(self.connection.getpeercert()))
            _register(pem, component_id)
        except Forbidden as exc:
            print(f"cert_ingest_server: rejected: {exc}", file=sys.stderr)
            self._send_json(403, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:
            print(f"cert_ingest_server: register failed: {exc}", file=sys.stderr)
            self._send_json(400, {"ok": False, "error": str(exc)})
            return

        self._send_json(200, {"ok": True, "component_id": component_id})


class ReloadingTLSServer(HTTPServer):
    """Plain listen socket; wrap each accept with CRT/KEY freshly read from disk."""

    def __init__(
        self,
        server_address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        *,
        certificate_path: Path,
        private_key_path: Path,
        ca_file: Path,
    ) -> None:
        self._certificate_path = certificate_path
        self._private_key_path = private_key_path
        self._ca_file = ca_file
        super().__init__(server_address, handler)

    def _tls_context(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_cert_chain(
            certfile=str(self._certificate_path),
            keyfile=str(self._private_key_path),
        )
        context.load_verify_locations(cafile=str(self._ca_file))
        context.check_hostname = False
        return context

    def get_request(self):
        newsocket, fromaddr = self.socket.accept()
        sslsock = self._tls_context().wrap_socket(newsocket, server_side=True)
        return sslsock, fromaddr


def main() -> int:
    certificate_path = Path(_require_env("CRT"))
    private_key_path = Path(_require_env("KEY"))
    ca_file = _ca_path()
    port = int(os.environ.get("CERT_INGEST_PORT", "50052"))

    while not (certificate_path.is_file() and private_key_path.is_file()):
        print(
            f"cert_ingest_server: waiting for leaf {certificate_path}",
            flush=True,
        )
        time.sleep(5)

    server = ReloadingTLSServer(
        ("0.0.0.0", port),
        PeerCertHandler,
        certificate_path=certificate_path,
        private_key_path=private_key_path,
        ca_file=ca_file,
    )
    print(
        f"cert_ingest_server: HTTPS mTLS on 0.0.0.0:{port} "
        f"leaf={certificate_path} ca={ca_file} (reload CRT/KEY each accept)",
        flush=True,
    )
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
