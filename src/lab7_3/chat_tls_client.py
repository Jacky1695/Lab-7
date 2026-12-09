"""Lab 7.3 – Chat client TLS: chỉ tin cậy CA nội bộ và kiểm tra tên máy chủ.

KHÔNG có tùy chọn tắt kiểm tra chứng chỉ hay tắt kiểm tra tên máy chủ.

Chạy:
    python src/lab7_3/chat_tls_client.py --host localhost --ca certs/ca.crt
    python src/lab7_3/chat_tls_client.py --host 127.0.0.1 --server-name sai.example.com --ca certs/ca.crt  # thấy lỗi
    python src/lab7_3/chat_tls_client.py --plain --host localhost --port 9000                          # trước TLS
Gõ lệnh theo giao thức: NICK an / MSG xin chào / PM binh chào / LIST / JOIN mang / QUIT
"""
from __future__ import annotations

import argparse
import asyncio
import os
import ssl
import sys


def build_client_context(cafile: str | None = None) -> ssl.SSLContext:
    """cafile=None: dùng kho CA của hệ điều hành (khi đã cài CA nội bộ lên máy client)."""
    ctx = ssl.create_default_context(cafile=cafile)  # CERT_REQUIRED + check_hostname=True
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


async def open_chat(host: str, port: int, ctx: ssl.SSLContext | None, server_name: str | None = None,
                    timeout: float = 10.0) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    return await asyncio.wait_for(
        asyncio.open_connection(host, port, ssl=ctx, server_hostname=(server_name or host) if ctx else None),
        timeout=timeout)


async def _print_incoming(reader: asyncio.StreamReader) -> None:
    while line := await reader.readline():
        print(line.decode("utf-8", errors="replace").rstrip("\n"), flush=True)
    print("[server đóng kết nối]", flush=True)


async def amain(a: argparse.Namespace) -> None:
    ctx = None if a.plain else build_client_context(a.ca)
    try:
        reader, writer = await open_chat(a.host, a.port, ctx, a.server_name)
    except ssl.SSLCertVerificationError as exc:
        raise SystemExit(f"Xác thực chứng chỉ THẤT BẠI: {exc.verify_message}")
    except (OSError, ssl.SSLError, asyncio.TimeoutError) as exc:
        raise SystemExit(f"Không kết nối được {a.host}:{a.port}: {exc!r}")
    tls = writer.get_extra_info("ssl_object")
    print(f"Đã kết nối {a.host}:{a.port} – {tls.version() + ' ' + tls.cipher()[0] if tls else 'KHÔNG MÃ HÓA'}")
    printer = asyncio.create_task(_print_incoming(reader))
    loop = asyncio.get_running_loop()
    try:
        while not printer.done():
            line = await loop.run_in_executor(None, sys.stdin.readline)
            if not line:                      # hết stdin
                writer.write(b"QUIT\n")
                await writer.drain()
                break
            writer.write(line.lstrip("﻿").encode("utf-8"))
            await writer.drain()
            if line.strip().upper() == "QUIT":
                break
        await asyncio.wait_for(printer, timeout=3)
    except (ConnectionError, ssl.SSLError, OSError) as exc:
        print(f"Mất kết nối: {exc}")
    except asyncio.TimeoutError:
        printer.cancel()
    finally:
        writer.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Chat client TLS (Lab 7.3)")
    p.add_argument("--host", default=os.getenv("CHAT_HOST", "localhost"))
    p.add_argument("--port", type=int, default=int(os.getenv("CHAT_PORT", "9443")))
    p.add_argument("--ca", default="certs/ca.crt", help="CA nội bộ; đặt '' để dùng kho CA của hệ điều hành")
    p.add_argument("--server-name", default=None, help="Tên dùng để kiểm tra chứng chỉ (mặc định = --host)")
    p.add_argument("--plain", action="store_true", help="KHÔNG mã hóa – chỉ để so sánh trên Wireshark")
    a = p.parse_args()
    a.ca = a.ca or None
    try:
        asyncio.run(amain(a))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
