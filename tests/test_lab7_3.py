"""Lab 7.3 – kiểm thử chat Lab 5.1 chạy trên TLS.

Chứng chỉ thử được tạo tạm bằng thư viện cryptography (CA nội bộ + server có SAN),
để test chạy được cả trên máy không có openssl.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import ipaddress
import ssl
from pathlib import Path
from typing import Any, Awaitable, Callable

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from chat_tls_client import build_client_context, open_chat
from chat_tls_server import ChatServer, build_server_context

NOW = dt.datetime.now(dt.timezone.utc)


def _ca(cn: str) -> tuple[x509.Certificate, rsa.RSAPrivateKey]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(NOW - dt.timedelta(minutes=1)).not_valid_after(NOW + dt.timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    return cert, key


def _pem(c: x509.Certificate) -> bytes:
    return c.public_bytes(serialization.Encoding.PEM)


@pytest.fixture(scope="module")
def certs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    d: Path = tmp_path_factory.mktemp("certs")
    ca, ca_key = _ca("Test Internal CA")
    srv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    srv = (x509.CertificateBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
           .issuer_name(ca.subject).public_key(srv_key.public_key()).serial_number(x509.random_serial_number())
           .not_valid_before(NOW - dt.timedelta(minutes=1)).not_valid_after(NOW + dt.timedelta(days=1))
           .add_extension(x509.SubjectAlternativeName(
               [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
           .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
           .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
           .sign(ca_key, hashes.SHA256()))
    other, _ = _ca("CA khác")
    (d / "ca.crt").write_bytes(_pem(ca))
    (d / "other_ca.crt").write_bytes(_pem(other))
    (d / "server.crt").write_bytes(_pem(srv))
    (d / "server.key").write_bytes(srv_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return {k: str(d / f"{k}.crt") for k in ("ca", "other_ca", "server")} | {"key": str(d / "server.key")}


def run_with_server(certs: dict[str, str], body: Callable[[int], Awaitable[Any]], plain: bool = False,
                    **server_kw: Any) -> Any:
    async def go() -> Any:
        ctx = None if plain else build_server_context(certs["server"], certs["key"])
        server = ChatServer(ctx, **server_kw)
        port = await server.start("127.0.0.1", 0)
        try:
            return await asyncio.wait_for(body(port), timeout=15)
        finally:
            await server.stop()
    return asyncio.run(go())


class Peer:
    def __init__(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        self.r, self.w = r, w

    async def send(self, line: str) -> None:
        self.w.write((line + "\n").encode("utf-8"))
        await self.w.drain()

    async def recv(self) -> str:
        return (await asyncio.wait_for(self.r.readline(), 5)).decode("utf-8").rstrip("\n")


async def connect(port: int, ca: str | None, name: str = "localhost", nick: str | None = None) -> Peer:
    ctx = build_client_context(ca) if ca else None
    p = Peer(*await open_chat("127.0.0.1", port, ctx, name if ctx else None))
    assert (await p.recv()).startswith("WELCOME")
    if nick:
        await p.send(f"NICK {nick}")
        assert await p.recv() == "OK"
    return p


# ---------- TLS ----------
def test_bat_tay_tls13_dung_ten(certs: dict[str, str]) -> None:
    async def body(port: int) -> str:
        r, w = await open_chat("127.0.0.1", port, build_client_context(certs["ca"]), "localhost")
        version = w.get_extra_info("ssl_object").version()
        assert (await r.readline()).decode() == "WELCOME TLSv1.3\n"
        w.close()
        return version
    assert run_with_server(certs, body) == "TLSv1.3"


def test_tls12_van_duoc_chap_nhan(certs: dict[str, str]) -> None:
    async def body(port: int) -> str:
        ctx = build_client_context(certs["ca"])
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        _, w = await open_chat("127.0.0.1", port, ctx, "localhost")
        v = w.get_extra_info("ssl_object").version()
        w.close()
        return v
    assert run_with_server(certs, body) == "TLSv1.2"


def test_sai_ten_may_chu_bi_tu_choi(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        with pytest.raises(ssl.SSLCertVerificationError, match="Hostname mismatch"):
            await open_chat("127.0.0.1", port, build_client_context(certs["ca"]), "sai.example.com")
    run_with_server(certs, body)


def test_ca_khong_tin_cay_bi_tu_choi(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        with pytest.raises(ssl.SSLCertVerificationError, match="unable to get local issuer"):
            await open_chat("127.0.0.1", port, build_client_context(certs["other_ca"]), "localhost")
    run_with_server(certs, body)


def test_client_khong_tat_kiem_tra_chung_chi(certs: dict[str, str]) -> None:
    ctx = build_client_context(certs["ca"])
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2


def _attacker_certs(d: Path) -> tuple[str, str]:
    """Kẻ tấn công tự tạo chứng chỉ tự ký mang tên 'localhost' – không do CA nội bộ ký."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(NOW - dt.timedelta(minutes=1)).not_valid_after(NOW + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
            .sign(key, hashes.SHA256()))
    (d / "evil.crt").write_bytes(_pem(cert))
    (d / "evil.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(d / "evil.crt"), str(d / "evil.key")


def test_goi_y_ai_tat_kiem_tra_bi_server_gia_lua(certs: dict[str, str], tmp_path: Path) -> None:
    """Lab 7.3 Bước 5: minh họa vì sao gợi ý 'Cách 2' của AI không được chấp nhận.

    Server giả (MITM) dùng chứng chỉ tự ký của kẻ tấn công. Client theo gợi ý AI
    (check_hostname=False, CERT_NONE) vẫn kết nối và gửi tin nhắn cho kẻ tấn công;
    client của nhóm (chỉ tin CA nội bộ) từ chối ngay ở bước bắt tay.
    """
    evil_crt, evil_key = _attacker_certs(tmp_path)

    async def go() -> None:
        evil = ChatServer(build_server_context(evil_crt, evil_key))
        port = await evil.start("127.0.0.1", 0)
        try:
            ai_ctx = ssl.create_default_context()          # đúng nguyên văn "Cách 2" của AI
            ai_ctx.check_hostname = False
            ai_ctx.verify_mode = ssl.CERT_NONE
            r, w = await open_chat("127.0.0.1", port, ai_ctx, "localhost")
            assert (await r.readline()).decode() == "WELCOME TLSv1.3\n"   # bị lừa: vẫn TLS 1.3, vẫn "mã hóa"
            w.write("NICK an\nMSG Mat khau phong lab la 123456\n".encode())
            await w.drain()
            assert (await r.readline()).decode() == "OK\n"
            assert "123456" in (await r.readline()).decode()               # kẻ tấn công nhận được mật khẩu
            w.close()

            with pytest.raises(ssl.SSLCertVerificationError, match="self-signed certificate"):
                await open_chat("127.0.0.1", port, build_client_context(certs["ca"]), "localhost")
        finally:
            await evil.stop()
    asyncio.run(go())


# ---------- Giao thức Lab 5.1 trên TLS ----------
def test_nick_msg_pm_list_quit(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        a = await connect(port, certs["ca"], nick="an")
        b = await connect(port, certs["ca"], nick="bình")
        c = await connect(port, certs["ca"])
        await c.send("NICK an")
        assert await c.recv() == "ERR tên đã tồn tại"
        await c.send("MSG chưa có tên")
        assert await c.recv() == "ERR cần NICK trước"
        await c.send("NICK chi")
        assert await c.recv() == "OK"

        await a.send("MSG xin chào cả nhóm – tiếng Việt có dấu")
        for p in (a, b, c):
            assert await p.recv() == "FROM an: xin chào cả nhóm – tiếng Việt có dấu"

        await a.send("PM bình chỉ mình bạn đọc")
        assert await b.recv() == "PM an: chỉ mình bạn đọc"
        assert await a.recv() == "OK"
        await a.send("PM khong_co ai")
        assert (await a.recv()).startswith("ERR")

        await b.send("LIST")
        assert await b.recv() == "USERS an,bình,chi"

        await c.send("QUIT")
        assert await c.recv() == "BYE"
        assert await a.recv() == "LEFT chi"
        assert await b.recv() == "LEFT chi"
    run_with_server(certs, body)


def test_join_phong(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        a = await connect(port, certs["ca"], nick="an")
        b = await connect(port, certs["ca"], nick="binh")
        c = await connect(port, certs["ca"], nick="chi")
        await a.send("JOIN mang")
        assert await a.recv() == "OK JOIN mang"
        await b.send("JOIN mang")
        assert await b.recv() == "OK JOIN mang"
        assert await a.recv() == "JOINED binh mang"
        await a.send("MSG trong phòng")
        assert await a.recv() == "FROM an: trong phòng"
        assert await b.recv() == "FROM an: trong phòng"
        await c.send("MSG ở lobby")            # c không ở phòng "mang" nên a, b không nhận
        assert await c.recv() == "FROM chi: ở lobby"
        await b.send("LIST")
        assert await b.recv() == "USERS an,binh,chi"
    run_with_server(certs, body)


def test_client_ngat_dot_ngot_thong_bao_left(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        a = await connect(port, certs["ca"], nick="an")
        b = await connect(port, certs["ca"], nick="binh")
        b.w.transport.abort()                 # tắt đột ngột, không gửi QUIT
        assert await a.recv() == "LEFT binh"
    run_with_server(certs, body)


def test_client_cham_bi_ngat(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        fast = await connect(port, None, nick="nhanh")
        slow = await connect(port, None, nick="cham")
        slow.w.transport.pause_reading()      # không đọc gì -> hàng đợi phía server đầy dần
        big = "x" * 2000
        left = None
        for _ in range(2000):
            await fast.send(f"MSG {big}")
            line = await fast.recv()
            if line.startswith("LEFT"):
                left = line
                break
        assert left == "LEFT cham"
        await fast.send("LIST")
        while (line := await fast.recv()).startswith("FROM"):
            pass
        assert line == "USERS nhanh"           # người gửi nhanh không bị ảnh hưởng
    run_with_server(certs, body, plain=True, queue_size=10)


def test_plain_de_so_sanh_wireshark(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        r, w = await open_chat("127.0.0.1", port, None)
        assert w.get_extra_info("ssl_object") is None
        assert (await r.readline()).decode() == "WELCOME PLAIN\n"
        w.close()
    run_with_server(certs, body, plain=True)


def test_het_thoi_gian_cho(certs: dict[str, str]) -> None:
    async def body(port: int) -> None:
        a = await connect(port, certs["ca"])
        assert await a.recv() == "ERR hết thời gian chờ"
    run_with_server(certs, body, idle_timeout=0.5)
