"""Chat client TLS cho Lab 7.3: chỉ tin cậy CA nội bộ và kiểm tra hostname.

Chạy:
    python src/lab7_3/chat_tls_client.py --ca certs/ca.crt --host localhost --port 8443
"""
from __future__ import annotations

import argparse
import socket
import ssl
import sys
import threading


def build_client_context(cafile: str) -> ssl.SSLContext:
    # PROTOCOL_TLS_CLIENT mặc định: verify_mode=CERT_REQUIRED, check_hostname=True
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cafile=cafile)  # CHỈ tin CA nội bộ, không nạp CA hệ thống
    return ctx


def connect(host: str, port: int, ctx: ssl.SSLContext, server_hostname: str | None = None,
            timeout: float = 5.0) -> ssl.SSLSocket:
    raw = socket.create_connection((host, port), timeout=timeout)
    try:
        return ctx.wrap_socket(raw, server_hostname=server_hostname or host)
    except (ssl.SSLError, OSError):
        raw.close()
        raise


def _reader(conn: ssl.SSLSocket) -> None:
    try:
        while True:
            data = conn.recv(4096)
            if not data:
                print("\n[server đóng kết nối]")
                break
            sys.stdout.write(data.decode("utf-8", errors="replace"))
            sys.stdout.flush()
    except (ssl.SSLError, OSError) as exc:
        print(f"\n[lỗi đọc: {exc}]")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=8443)
    p.add_argument("--ca", default="certs/ca.crt")
    p.add_argument("--server-name", default=None, help="Ghi đè SNI/hostname để thử lỗi sai hostname")
    a = p.parse_args()
    try:
        ctx = build_client_context(a.ca)
        conn = connect(a.host, a.port, ctx, a.server_name)
    except ssl.SSLCertVerificationError as exc:
        raise SystemExit(f"Xác thực chứng chỉ THẤT BẠI: {exc.verify_message}")
    except (FileNotFoundError, ssl.SSLError, OSError) as exc:
        raise SystemExit(f"Không kết nối được: {exc}")
    print(f"Đã kết nối {conn.version()} cipher={conn.cipher()[0]}; gõ tin nhắn, Ctrl+C để thoát")
    # Đọc lời chào đồng bộ TRƯỚC khi tạo thread: lần đọc này xử lý luôn các bản tin TLS 1.3
    # sau bắt tay (NewSessionTicket). Nếu để thread đọc chạy song song với sendall lúc này,
    # OpenSSL bị đọc/ghi đồng thời trên cùng đối tượng SSL và tin nhắn đầu có thể bị mất.
    try:
        sys.stdout.write(conn.recv(4096).decode("utf-8", errors="replace"))
    except (ssl.SSLError, OSError) as exc:
        conn.close()
        raise SystemExit(f"Không nhận được lời chào từ server: {exc}")
    conn.settimeout(None)
    reader = threading.Thread(target=_reader, args=(conn,), daemon=True)
    reader.start()
    try:
        for line in sys.stdin:
            conn.sendall(line.encode("utf-8"))
        reader.join(timeout=1.0)  # stdin hết (vd. pipe): chờ nhận nốt phản hồi
    except KeyboardInterrupt:
        pass
    except (ssl.SSLError, OSError) as exc:
        print(f"Lỗi gửi: {exc}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
