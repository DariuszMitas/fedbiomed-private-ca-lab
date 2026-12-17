# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Port 50052 checks in scripts/10_contact_renew/cert_ingest_server.py.

The test starts the real server class (ReloadingTLSServer + PeerCertHandler)
on 127.0.0.1 with throwaway certificates from a test CA, and replaces only
_register (which would call the Fed-BioMed CLI) with a recorder.

Checked:
- mTLS is required: no client certificate, or one from another CA, fails.
- The posted PEM must be the client's own TLS certificate.
- A component_id is bound to the client's DNS name on first use (TOFU):
  hospital-b cannot post its certificate under hospital-a's id.
"""

from __future__ import annotations

import datetime
import http.client
import importlib.util
import json
import ssl
import threading
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[1]
SERVER_PY = ROOT / "scripts" / "10_contact_renew" / "cert_ingest_server.py"

NODE_A = "NODE_aaaaaaaa-0000-0000-0000-000000000001"


def load_server_module():
    spec = importlib.util.spec_from_file_location("cert_ingest_server", SERVER_PY)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ThrowawayPKI:
    """A root CA and leaves shaped like step-ca's (EC P-256, 15 min)."""

    def __init__(self, directory: Path, name: str = "test-ca") -> None:
        self.directory = directory
        self.key = ec.generate_private_key(ec.SECP256R1())
        now = datetime.datetime.now(datetime.timezone.utc)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        self.cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(self.key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=False,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(self.key.public_key()),
                critical=False,
            )
            .sign(self.key, hashes.SHA256())
        )
        self.ca_file = directory / f"{name}.crt"
        self.ca_file.write_bytes(self.cert.public_bytes(serialization.Encoding.PEM))

    def leaf(self, dns_name: str | None) -> tuple[Path, Path]:
        key = ec.generate_private_key(ec.SECP256R1())
        now = datetime.datetime.now(datetime.timezone.utc)
        builder = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, dns_name or "no-san")]))
            .issuer_name(self.cert.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(minutes=15))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.ExtendedKeyUsage(
                    [ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]
                ),
                critical=False,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(self.key.public_key()),
                critical=False,
            )
        )
        if dns_name:
            builder = builder.add_extension(
                x509.SubjectAlternativeName([x509.DNSName(dns_name)]), critical=False
            )
        cert = builder.sign(self.key, hashes.SHA256())
        stem = dns_name or "no-san"
        crt_path = self.directory / f"{stem}.crt"
        key_path = self.directory / f"{stem}.key"
        crt_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        return crt_path, key_path


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    """Running ingest server (as the researcher) plus client certificates."""
    module = load_server_module()
    pki = ThrowawayPKI(tmp_path)
    server_crt, server_key = pki.leaf("researcher.lab")
    hospital_a = pki.leaf("hospital-a.lab")
    hospital_b = pki.leaf("hospital-b.lab")
    no_san = pki.leaf(None)
    other_ca = ThrowawayPKI(tmp_path, name="other-ca")
    rogue = other_ca.leaf("rogue.lab")

    fbm_path = tmp_path / "fbm"
    monkeypatch.setenv("FBM_PATH", str(fbm_path))
    registered: list[tuple[str, str]] = []
    monkeypatch.setattr(
        module, "_register", lambda pem, component_id: registered.append((component_id, pem))
    )

    server = module.ReloadingTLSServer(
        ("127.0.0.1", 0),
        module.PeerCertHandler,
        certificate_path=server_crt,
        private_key_path=server_key,
        ca_file=pki.ca_file,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield {
            "port": server.server_address[1],
            "ca_file": pki.ca_file,
            "a": hospital_a,
            "b": hospital_b,
            "no_san": no_san,
            "rogue": rogue,
            "registered": registered,
            "bindings": fbm_path / "pki" / "peer-bindings.json",
        }
    finally:
        server.shutdown()
        server.server_close()


def post(lab, client, payload, path="/v1/peer-cert"):
    """POST as `client` (a (crt, key) pair, or None for no client certificate)."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.load_verify_locations(cafile=str(lab["ca_file"]))
    if client is not None:
        context.load_cert_chain(certfile=str(client[0]), keyfile=str(client[1]))
    connection = http.client.HTTPSConnection("127.0.0.1", lab["port"], context=context, timeout=10)
    try:
        connection.request(
            "POST", path, body=json.dumps(payload), headers={"Content-Type": "application/json"}
        )
        response = connection.getresponse()
        body = response.read().decode("utf-8")
        return response.status, (json.loads(body) if body.startswith("{") else body)
    finally:
        connection.close()


def pem_of(pair) -> str:
    return pair[0].read_text(encoding="utf-8")


def test_own_certificate_is_registered_and_bound(lab):
    status, body = post(lab, lab["a"], {"component_id": NODE_A, "pem": pem_of(lab["a"])})
    assert status == 200, body
    assert body == {"ok": True, "component_id": NODE_A}
    assert lab["registered"] == [(NODE_A, pem_of(lab["a"]))]
    assert json.loads(lab["bindings"].read_text()) == {NODE_A: "hospital-a.lab"}


def test_same_client_can_push_again(lab):
    for _ in range(2):
        status, body = post(lab, lab["a"], {"component_id": NODE_A, "pem": pem_of(lab["a"])})
        assert status == 200, body
    assert len(lab["registered"]) == 2


def test_posting_another_nodes_certificate_is_refused(lab):
    # hospital-b connects with its own certificate but posts hospital-a's PEM.
    status, body = post(lab, lab["b"], {"component_id": NODE_A, "pem": pem_of(lab["a"])})
    assert status == 403
    assert "not the client's TLS certificate" in body["error"]
    assert lab["registered"] == []


def test_component_id_stays_bound_to_first_dns_name(lab):
    status, _ = post(lab, lab["a"], {"component_id": NODE_A, "pem": pem_of(lab["a"])})
    assert status == 200
    # hospital-b posts its own (valid) certificate under hospital-a's id.
    status, body = post(lab, lab["b"], {"component_id": NODE_A, "pem": pem_of(lab["b"])})
    assert status == 403
    assert "bound to hospital-a.lab" in body["error"]
    assert [cid for cid, _ in lab["registered"]] == [NODE_A]
    assert json.loads(lab["bindings"].read_text()) == {NODE_A: "hospital-a.lab"}


def test_client_certificate_without_dns_san_is_refused(lab):
    status, body = post(lab, lab["no_san"], {"component_id": NODE_A, "pem": pem_of(lab["no_san"])})
    assert status == 403
    assert "no DNS SAN" in body["error"]
    assert lab["registered"] == []


@pytest.mark.parametrize("component_id", ["../etc/passwd", "NODE A", "", "x;rm -rf /"])
def test_bad_component_id_is_rejected(lab, component_id):
    status, body = post(lab, lab["a"], {"component_id": component_id, "pem": pem_of(lab["a"])})
    assert status == 400
    assert lab["registered"] == []


def test_body_without_certificate_is_rejected(lab):
    status, body = post(lab, lab["a"], {"component_id": NODE_A, "pem": "not a certificate"})
    assert status == 400
    assert "no CERTIFICATE block" in body["error"]


def test_unknown_path_is_404(lab):
    status, _ = post(lab, lab["a"], {"component_id": NODE_A, "pem": pem_of(lab["a"])}, path="/other")
    assert status == 404


TLS_REFUSED = (ssl.SSLError, OSError, http.client.HTTPException)


def test_client_without_certificate_cannot_connect(lab):
    with pytest.raises(TLS_REFUSED):
        post(lab, None, {"component_id": NODE_A, "pem": pem_of(lab["a"])})
    assert lab["registered"] == []


def test_client_from_another_ca_cannot_connect(lab):
    with pytest.raises(TLS_REFUSED):
        post(lab, lab["rogue"], {"component_id": NODE_A, "pem": pem_of(lab["rogue"])})
    assert lab["registered"] == []


def test_server_keeps_serving_after_refused_handshakes(lab):
    for client in (None, lab["rogue"]):
        with pytest.raises(TLS_REFUSED):
            post(lab, client, {"component_id": NODE_A, "pem": pem_of(lab["a"])})
    status, _ = post(lab, lab["a"], {"component_id": NODE_A, "pem": pem_of(lab["a"])})
    assert status == 200
