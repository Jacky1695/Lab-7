"""Lab 7.3 – Chat server nhiều client (giao thức Lab 5.1 / Bảng 5.2) được bọc TLS.

Giao thức văn bản UTF-8, mỗi lệnh một dòng kết thúc bằng \\n:
    NICK <tên>              -> OK | ERR <lý do>
    MSG <nội dung>          -> mọi người trong cùng phòng nhận: FROM <tên>: <nội dung>
    PM <tên> <nội dung>     -> người nhận: PM <người gửi>: <nội dung>; người gửi: OK | ERR
    LIST                    -> USERS <tên1>,<tên2>,...
    JOIN <phòng>            -> OK JOIN <phòng>; người trong phòng mới nhận: JOINED <tên> <phòng>
    QUIT                    -> server đóng phiên; mọi người nhận: LEFT <tên>
Server gửi trước một dòng chào: WELCOME <phiên bản TLS hoặc PLAIN>.

TLS: tối thiểu TLS 1.2, tối đa TLS 1.3 (client hỗ trợ 1.3 sẽ đàm phán 1.3).
--plain chỉ dùng để bắt gói Wireshark "trước khi bật TLS" (Lab 7.3, Bước 4).

Chạy:
    python src/lab7_3/chat_tls_server.py --cert certs/server.crt --key certs/server.key
    python src/lab7_3/chat_tls_server.py --plain --port 9000
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import ssl
from dataclasses import dataclass, field

log = logging.getLogger("chat_server")

QUEUE_SIZE = 100          # hàng đợi gửi mỗi phiên (Lab 5.1, Bước 2)
MAX_CLIENTS = 100
MAX_LINE = 4096
DEFAULT_ROOM = "lobby"


def build_server_context(certfile: str, keyfile: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(certfile=certfile, keyfile=keyfile)
    return ctx


@dataclass(eq=False)
class Session:
    addr: str
    writer: asyncio.StreamWriter
    queue: asyncio.Queue[str | None] = field(default_factory=lambda: asyncio.Queue(maxsize=QUEUE_SIZE))
    nick: str | None = None
    room: str = DEFAULT_ROOM
    closed: bool = False


class ChatServer:
    def __init__(self, ssl_ctx: ssl.SSLContext | None, idle_timeout: float = 300.0,
                 queue_size: int = QUEUE_SIZE) -> None:
        self.ssl_ctx = ssl_ctx
        self.idle_timeout = idle_timeout
        self.queue_size = queue_size
        self.sessions: dict[str, Session] = {}       # nick -> phiên (asyncio chạy một luồng nên dùng dict)
        self.limit = asyncio.Semaphore(MAX_CLIENTS)
        self.server: asyncio.Server | None = None

    async def start(self, host: str, port: int) -> int:
        self.server = await asyncio.start_server(self._on_connect, host, port, ssl=self.ssl_ctx,
                                                 ssl_handshake_timeout=10 if self.ssl_ctx else None,
                                                 limit=MAX_LINE)
        return self.server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self.server:
            self.server.close()
            for s in list(self.sessions.values()):
                self._send(s, "BYE server đang tắt")
                self._close(s)
            await self.server.wait_closed()

    # ---------- gửi ----------
    def _send(self, s: Session, line: str) -> None:
        if s.closed:
            return
        try:
            s.queue.put_nowait(line)
        except asyncio.QueueFull:
            log.warning("%s (%s) quá chậm – hàng đợi đầy %d thông điệp, ngắt kết nối", s.nick, s.addr, self.queue_size)
            self._close(s)
            self._remove(s)

    def _broadcast(self, line: str, room: str | None = None, exclude: Session | None = None) -> None:
        for s in list(self.sessions.values()):
            if s is not exclude and (room is None or s.room == room):
                self._send(s, line)

    def _close(self, s: Session) -> None:
        """Đánh dấu phiên đóng; tác vụ ghi gửi nốt các dòng đang chờ rồi đóng socket."""
        if not s.closed:
            s.closed = True
            try:
                s.queue.put_nowait(None)     # báo tác vụ ghi kết thúc
            except asyncio.QueueFull:        # client quá chậm: bỏ các thông điệp còn chờ
                while not s.queue.empty():
                    s.queue.get_nowait()
                s.queue.put_nowait(None)

    def _remove(self, s: Session) -> None:
        if s.nick and self.sessions.get(s.nick) is s:
            del self.sessions[s.nick]
            log.info("%s rời phòng chat (%s)", s.nick, s.addr)
            self._broadcast(f"LEFT {s.nick}")

    async def _writer_task(self, s: Session) -> None:
        try:
            while (line := await s.queue.get()) is not None:
                s.writer.write((line + "\n").encode("utf-8"))
                await s.writer.drain()
        except (ConnectionError, ssl.SSLError, OSError) as exc:
            log.info("Ghi tới %s lỗi: %s", s.addr, exc)
        finally:
            s.writer.close()

    # ---------- nhận ----------
    async def _on_connect(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        addr = f"{peer[0]}:{peer[1]}" if peer else "?"
        if self.limit.locked():
            log.warning("Từ chối %s: quá %d kết nối", addr, MAX_CLIENTS)
            writer.close()
            return
        async with self.limit:
            tls = writer.get_extra_info("ssl_object")
            proto = f"{tls.version()} {tls.cipher()[0]}" if tls else "PLAIN"
            log.info("Kết nối mới %s (%s)", addr, proto)
            s = Session(addr, writer, asyncio.Queue(maxsize=self.queue_size))
            wtask = asyncio.create_task(self._writer_task(s))
            self._send(s, f"WELCOME {tls.version() if tls else 'PLAIN'}")
            try:
                await self._read_loop(s, reader)
            except asyncio.TimeoutError:
                log.info("%s im lặng quá %.0fs – đóng kết nối", addr, self.idle_timeout)
                self._send(s, "ERR hết thời gian chờ")
            except (ConnectionError, ssl.SSLError, OSError) as exc:
                log.info("%s ngắt đột ngột: %s", addr, exc)
            finally:
                self._remove(s)
                self._close(s)
                await wtask
                log.info("Đóng phiên %s (%s)", addr, s.nick)

    async def _read_loop(self, s: Session, reader: asyncio.StreamReader) -> None:
        while not s.closed:
            try:
                raw = await asyncio.wait_for(reader.readline(), timeout=self.idle_timeout)
            except ValueError:  # dòng dài hơn MAX_LINE
                self._send(s, f"ERR dòng dài quá {MAX_LINE} byte")
                return
            if not raw:
                return  # client đóng kết nối
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n").lstrip("﻿")
            if line and not self._handle(s, line):
                return

    def _handle(self, s: Session, line: str) -> bool:
        """Xử lý một lệnh; trả False khi phiên kết thúc."""
        parts = line.split(" ", 2)
        cmd = parts[0].upper()
        if cmd == "QUIT":
            self._send(s, "BYE")
            return False
        if cmd == "NICK":
            name = parts[1].strip() if len(parts) > 1 else ""
            if not name or len(name) > 32 or any(c in name for c in " ,:"):
                self._send(s, "ERR tên không hợp lệ")
            elif s.nick is not None:
                self._send(s, "ERR đã đăng ký tên")
            elif name in self.sessions:
                self._send(s, "ERR tên đã tồn tại")
            else:
                s.nick = name
                self.sessions[name] = s
                log.info("%s đăng ký tên %s", s.addr, name)
                self._send(s, "OK")
            return True
        if s.nick is None:
            self._send(s, "ERR cần NICK trước")
            return True
        if cmd == "MSG" and len(parts) > 1:
            text = line[4:]
            log.info("MSG %s@%s: %r", s.nick, s.room, text[:100])
            self._broadcast(f"FROM {s.nick}: {text}", room=s.room)
        elif cmd == "PM" and len(parts) == 3:
            target = self.sessions.get(parts[1])
            if target is None:
                self._send(s, f"ERR không có người dùng {parts[1]}")
            else:
                self._send(target, f"PM {s.nick}: {parts[2]}")
                self._send(s, "OK")
        elif cmd == "LIST":
            self._send(s, "USERS " + ",".join(sorted(self.sessions)))
        elif cmd == "JOIN" and len(parts) > 1 and parts[1].strip():
            s.room = parts[1].strip()[:32]
            self._send(s, f"OK JOIN {s.room}")
            self._broadcast(f"JOINED {s.nick} {s.room}", room=s.room, exclude=s)
        else:
            self._send(s, "ERR lệnh không hợp lệ")
        return True


async def amain(a: argparse.Namespace) -> None:
    ctx = None
    if not a.plain:
        try:
            ctx = build_server_context(a.cert, a.key)
        except (FileNotFoundError, ssl.SSLError) as exc:
            raise SystemExit(f"Không nạp được chứng chỉ ({exc}). Chạy src/lab7_3/gen_certs.ps1 trước.")
    server = ChatServer(ctx, idle_timeout=a.idle_timeout)
    port = await server.start(a.host, a.port)
    log.info("Chat server %s lắng nghe %s:%d", "PLAIN (không mã hóa!)" if a.plain else "TLS", a.host, port)
    try:
        await asyncio.Event().wait()
    finally:
        await server.stop()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Chat server TLS (Lab 7.3)")
    p.add_argument("--host", default=os.getenv("CHAT_HOST", "0.0.0.0"))
    p.add_argument("--port", type=int, default=int(os.getenv("CHAT_PORT", "9443")))
    p.add_argument("--cert", default="certs/server.crt")
    p.add_argument("--key", default="certs/server.key")
    p.add_argument("--idle-timeout", type=float, default=300.0)
    p.add_argument("--plain", action="store_true", help="KHÔNG mã hóa – chỉ để so sánh trên Wireshark")
    try:
        asyncio.run(amain(p.parse_args()))
    except KeyboardInterrupt:
        log.info("Dừng server")


if __name__ == "__main__":
    main()
