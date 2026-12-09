"""Test TLS: tạo CA + cert server tạm bằng cryptography (không cần openssl)."""
import datetime as dt
import ipaddress
import ssl
import threading
from pathlib import Path
from typing import Iterator

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from chat_tls_client import build_client_context, connect
from chat_tls_server import ChatServer, build_server_context


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _write_key(path: Path, key: rsa.RSAPrivateKey) -> None:
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))


def make_certs(d: Path) -> tuple[Path, Path, Path, Path]:
    now = dt.datetime.now(dt.timezone.utc)
    ca_key = _key()
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Internal CA")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - dt.timedelta(minutes=1)).not_valid_after(now + dt.timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    srv_key = _key()
    srv = (x509.CertificateBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
           .issuer_name(ca_name).public_key(srv_key.public_key()).serial_number(x509.random_serial_number())
           .not_valid_before(now - dt.timedelta(minutes=1)).not_valid_after(now + dt.timedelta(days=1))
           .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                       x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
           .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
           .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
           .sign(ca_key, hashes.SHA256()))
    paths = (d / "ca.crt", d / "server.crt", d / "server.key", d / "other_ca.crt")
    paths[0].write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    paths[1].write_bytes(srv.public_bytes(serialization.Encoding.PEM))
    _write_key(paths[2], srv_key)
    # Một CA khác không ký cert server -> client tin CA này sẽ phải từ chối
    o_key = _key()
    o_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Other CA")])
    other = (x509.CertificateBuilder().subject_name(o_name).issuer_name(o_name)
             .public_key(o_key.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(now - dt.timedelta(minutes=1)).not_valid_after(now + dt.timedelta(days=1))
             .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
             .sign(o_key, hashes.SHA256()))
    paths[3].write_bytes(other.public_bytes(serialization.Encoding.PEM))
    return paths


@pytest.fixture(scope="module")
def tls_env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[ChatServer, Path, Path]]:
    ca, crt, key, other = make_certs(tmp_path_factory.mktemp("certs"))
    server = ChatServer("127.0.0.1", 0, build_server_context(str(crt), str(key)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, ca, other
    server.shutdown()


def test_handshake_ok_localhost(tls_env) -> None:
    server, ca, _ = tls_env
    with connect("127.0.0.1", server.port, build_client_context(str(ca)), "localhost") as conn:
        assert conn.version() == "TLSv1.3"
        assert b"[server]" in conn.recv(4096)
        conn.sendall(b"hello\n")
        assert conn.recv(4096) == b"[echo] hello\n"


def test_handshake_ok_ip_san(tls_env) -> None:
    server, ca, _ = tls_env
    with connect("127.0.0.1", server.port, build_client_context(str(ca))) as conn:
        assert conn.version() in ("TLSv1.2", "TLSv1.3")


def test_tls12_still_allowed(tls_env) -> None:
    server, ca, _ = tls_env
    ctx = build_client_context(str(ca))
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    with connect("127.0.0.1", server.port, ctx, "localhost") as conn:
        assert conn.version() == "TLSv1.2"


def test_wrong_hostname_rejected(tls_env) -> None:
    server, ca, _ = tls_env
    with pytest.raises(ssl.SSLCertVerificationError, match="Hostname mismatch|doesn't match"):
        connect("127.0.0.1", server.port, build_client_context(str(ca)), "evil.example.com")


def test_untrusted_ca_rejected(tls_env) -> None:
    server, _, other = tls_env
    with pytest.raises(ssl.SSLCertVerificationError):
        connect("127.0.0.1", server.port, build_client_context(str(other)), "localhost")


def test_tls11_rejected(tls_env) -> None:
    server, ca, _ = tls_env
    ctx = build_client_context(str(ca))
    ctx.minimum_version = ssl.TLSVersion.MINIMUM_SUPPORTED
    ctx.maximum_version = ssl.TLSVersion.TLSv1_1
    with pytest.raises((ssl.SSLError, OSError)):
        connect("127.0.0.1", server.port, ctx, "localhost")
