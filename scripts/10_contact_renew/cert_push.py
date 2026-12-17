#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Push local public leaf to peer cert-ingest endpoints over HTTPS mTLS.

Uses the same CRT/KEY as Fed-BioMed / renew (Compose env). Trust store is
the lab root CA under STEPPATH (or CERT_INGEST_CA).

Required env: CRT, KEY, STEPPATH, FBM_PATH (for component id from config.ini).
Optional: PEER_CERT_URLS (comma-separated https URLs), CERT_INGEST_CA,
COMPONENT_ID (override).
"""

from __future__ import annotations

import configparser
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(f"cert_push: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def _ca_path() -> Path:
    override = os.environ.get("CERT_INGEST_CA")
    if override:
        return Path(override)
    step_path = Path(_require_env("STEPPATH"))
    candidate = step_path / "certs" / "root_ca.crt"
    if not candidate.is_file():
        print(f"cert_push: CA PEM missing at {candidate}", file=sys.stderr)
        sys.exit(2)
    return candidate


def _component_id(fbm_path: Path) -> str:
    override = os.environ.get("COMPONENT_ID")
    if override:
        return override.strip()
    config_path = fbm_path / "etc" / "config.ini"
    parser = configparser.ConfigParser()
    if not parser.read(config_path):
        print(f"cert_push: cannot read {config_path}", file=sys.stderr)
        sys.exit(2)
    if parser.has_option("default", "id"):
        return parser.get("default", "id").strip()
    print("cert_push: [default] id= missing in config.ini", file=sys.stderr)
    sys.exit(2)


def _ssl_context(cert: Path, key: Path, ca: Path) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = False  # Docker aliases; pin via CA only
    context.load_verify_locations(cafile=str(ca))
    context.load_cert_chain(certfile=str(cert), keyfile=str(key))
    return context


def push_once(url: str, pem: str, component_id: str, context: ssl.SSLContext) -> None:
    body = json.dumps({"component_id": component_id, "pem": pem}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, context=context, timeout=30) as response:
        raw = response.read().decode("utf-8")
        print(f"cert_push: {url} -> {response.status} {raw}", flush=True)


def main() -> int:
    certificate_path = Path(_require_env("CRT"))
    private_key_path = Path(_require_env("KEY"))
    fbm_path = Path(_require_env("FBM_PATH"))
    ca_file = _ca_path()
    urls_raw = os.environ.get("PEER_CERT_URLS", "").strip()
    if not urls_raw:
        print("cert_push: PEER_CERT_URLS empty — nothing to do", flush=True)
        return 0

    if not certificate_path.is_file():
        print(f"cert_push: missing {certificate_path}", file=sys.stderr)
        return 2

    pem = certificate_path.read_text(encoding="utf-8")
    component_id = _component_id(fbm_path)
    context = _ssl_context(certificate_path, private_key_path, ca_file)
    urls = [u.strip() for u in urls_raw.split(",") if u.strip()]

    failures = 0
    for url in urls:
        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                push_once(url, pem, component_id, context)
                last_error = None
                break
            except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
                last_error = exc
                print(
                    f"cert_push: attempt {attempt}/3 failed for {url}: {exc}",
                    file=sys.stderr,
                )
                time.sleep(2 * attempt)
        if last_error is not None:
            failures += 1

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
