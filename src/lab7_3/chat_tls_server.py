"""Chat server bọc TLS (>= TLS 1.2, ưu tiên TLS 1.3) cho Lab 7.3.

Chạy:
    python src/lab7_3/chat_tls_server.py --cert certs/server.crt --key certs/server.key --port 8443
"""
from __future__ import annotations

import argparse
import logging
import socket
import ssl
import threading

log = logging.getLogger("chat_tls_server")


def build_server_context(certfile: str, keyfile: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3  # client hỗ trợ 1.3 sẽ đàm phán 1.3
    ctx.load_cert_chain(certfile=certfile, keyfile=keyfile)
    return ctx


class ChatServer:
    def __init__(self, host: str, port: int, ctx: ssl.SSLContext) -> None:
        self.ctx = ctx
        self.clients: set[ssl.SSLSocket] = set()
        self.lock = threading.Lock()
        self.sock = socket.create_server((host, port))
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()

    def broadcast(self, data: bytes, sender: ssl.SSLSocket | None) -> None:
        with self.lock:
            targets = [c for c in self.clients if c is not sender]
        for c in targets:
            try:
                c.sendall(data)
            except OSError as exc:
                log.warning("Gửi tới client lỗi: %s", exc)

    def handle(self, raw: socket.socket, addr: tuple[str, int]) -> None:
        try:
            conn = self.ctx.wrap_socket(raw, server_side=True)
        except (ssl.SSLError, OSError) as exc:
            log.warning("Bắt tay TLS với %s thất bại: %s", addr, exc)
            raw.close()
            return
        log.info("%s kết nối: %s, cipher=%s", addr, conn.version(), conn.cipher()[0] if conn.cipher() else "?")
        with self.lock:
            self.clients.add(conn)
        try:
            conn.sendall(f"[server] Chào {addr[0]}:{addr[1]} ({conn.version()})\n".encode())
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                msg = f"[{addr[0]}:{addr[1]}] ".encode() + data
                log.info("Nhận: %r", data[:100])
                self.broadcast(msg, conn)
                conn.sendall(b"[echo] " + data)
        except (ssl.SSLError, OSError) as exc:
            log.info("%s ngắt kết nối: %s", addr, exc)
        finally:
            with self.lock:
                self.clients.discard(conn)
            conn.close()

    def serve_forever(self) -> None:
        while not self._stop.is_set():
            try:
                raw, addr = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self.handle, args=(raw, addr), daemon=True).start()

    def shutdown(self) -> None:
        self._stop.set()
        self.sock.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8443)
    p.add_argument("--cert", default="certs/server.crt")
    p.add_argument("--key", default="certs/server.key")
    a = p.parse_args()
    try:
        ctx = build_server_context(a.cert, a.key)
    except (FileNotFoundError, ssl.SSLError) as exc:
        raise SystemExit(f"Không nạp được chứng chỉ: {exc}. Chạy gen_certs.ps1 trước.")
    server = ChatServer(a.host, a.port, ctx)
    log.info("TLS chat server lắng nghe %s:%d", a.host, server.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Dừng server")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
