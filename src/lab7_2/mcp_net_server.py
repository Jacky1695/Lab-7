"""Lab 7.2 – MCP server cung cấp công cụ mạng: ping_host, dns_lookup, check_port (theo mục 7.3.5).

An toàn (PL.3.7 – Lab 7.2, Bước 2 và 5):
- Chỉ cho phép địa chỉ trong ALLOWED_NETS (dải mạng phòng thực hành, đọc từ biến môi trường),
  kiểm tra bằng mô-đun ipaddress.
- Tên máy phải đúng cú pháp hostname, nên chuỗi chứa ; && | ` $ ... bị từ chối.
- subprocess.run([...]) với danh sách đối số tách rời, KHÔNG dùng shell=True.
- Mọi ca bị từ chối đều được ghi log (stderr) kèm thời điểm.

Chạy:
    python src/lab7_2/mcp_net_server.py                                       # kênh stdio
    python src/lab7_2/mcp_net_server.py --transport streamable-http --port 9002
"""
from __future__ import annotations

import argparse
import ipaddress
import logging
import os
import platform
import re
import socket
import subprocess

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

log = logging.getLogger("mcp_net")

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
IPAddr = ipaddress.IPv4Address | ipaddress.IPv6Address

DEFAULT_ALLOWED_NETS = "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)
MAX_PING_COUNT = 4


class ValidationError(ValueError):
    """Tham số bị từ chối vì lý do an toàn."""


def parse_allowed_nets(spec: str) -> list[IPNetwork]:
    nets: list[IPNetwork] = []
    for part in spec.split(","):
        part = part.strip()
        if part:
            nets.append(ipaddress.ip_network(part, strict=False))
    if not nets:
        raise ValueError("ALLOWED_NETS rỗng")
    return nets


load_dotenv()
ALLOWED_NETS: list[IPNetwork] = parse_allowed_nets(os.getenv("ALLOWED_NETS", DEFAULT_ALLOWED_NETS))


def is_allowed(ip: IPAddr, nets: list[IPNetwork] | None = None) -> bool:
    return any(ip.version == n.version and ip in n for n in (nets or ALLOWED_NETS))


def validate_hostname(name: str) -> str:
    if not HOSTNAME_RE.fullmatch(name):
        log.warning("TỪ CHỐI tên máy không hợp lệ / có ký tự chèn lệnh: %r", name)
        raise ValidationError(f"Tên máy không hợp lệ hoặc chứa ký tự cấm: {name!r}")
    return name


def allowed_ip(host: str, nets: list[IPNetwork] | None = None) -> str:
    """Trả về IP (chuỗi) nếu host thuộc dải cho phép; ngược lại ném ValidationError."""
    try:
        ip: IPAddr = ipaddress.ip_address(host)
    except ValueError:
        validate_hostname(host)
        try:
            ip = ipaddress.ip_address(socket.gethostbyname(host))
        except (socket.gaierror, UnicodeError) as exc:
            raise ValidationError(f"Không phân giải được {host!r}: {exc}") from exc
    if not is_allowed(ip, nets):
        log.warning("TỪ CHỐI địa chỉ ngoài dải cho phép: %s (host=%r)", ip, host)
        raise ValidationError(f"{host} ({ip}) nằm ngoài dải mạng được phép")
    return str(ip)


def ping_host_impl(host: str, count: int = 2) -> str:
    ip = allowed_ip(host)
    count = max(1, min(count, MAX_PING_COUNT))
    flag = "-n" if platform.system() == "Windows" else "-c"
    try:
        r = subprocess.run(["ping", flag, str(count), ip],  # không dùng shell=True
                           capture_output=True, text=True, timeout=10, check=False)
    except FileNotFoundError as exc:
        raise RuntimeError("Không tìm thấy lệnh ping trên máy") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ping {ip} quá thời gian chờ") from exc
    status = "Success" if r.returncode == 0 else "Failed"
    return f"{ip}: {status}\n{r.stdout.strip()[-500:]}"


def dns_lookup_impl(name: str) -> list[str]:
    validate_hostname(name)
    try:
        infos = socket.getaddrinfo(name, None)
    except (socket.gaierror, UnicodeError) as exc:
        raise RuntimeError(f"Không phân giải được {name!r}: {exc}") from exc
    return sorted({ai[4][0] for ai in infos})


def check_port_impl(host: str, port: int, timeout: float = 2.0) -> str:
    ip = allowed_ip(host)
    if not 1 <= port <= 65535:
        raise ValidationError("port phải trong khoảng 1..65535")
    family = socket.AF_INET6 if ipaddress.ip_address(ip).version == 6 else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return "open" if s.connect_ex((ip, port)) == 0 else "closed/filtered"


mcp = MCPServer("uth-net-tools")


@mcp.tool()
def ping_host(host: str, count: int = 2) -> str:
    """Kiểm tra một máy trong mạng nội bộ có phản hồi ping không (tối đa 4 gói)."""
    try:
        return ping_host_impl(host, count)
    except (ValidationError, RuntimeError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def dns_lookup(name: str) -> list[str]:
    """Phân giải tên miền thành danh sách địa chỉ IP."""
    try:
        return dns_lookup_impl(name)
    except (ValidationError, RuntimeError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def check_port(host: str, port: int) -> str:
    """Kiểm tra một cổng TCP trên máy nội bộ có đang mở không."""
    try:
        return check_port_impl(host, port)
    except (ValidationError, RuntimeError) as exc:
        raise ToolError(str(exc)) from exc


def main() -> None:
    # force=True: SDK có thể đã gắn handler cho root logger; ghi đè để log có thời điểm
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", force=True)
    p = argparse.ArgumentParser(description="MCP server công cụ mạng (Lab 7.2)")
    p.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    p.add_argument("--host", default=os.getenv("MCP_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.getenv("MCP_PORT", "9002")))
    a = p.parse_args()
    log.info("ALLOWED_NETS = %s", ", ".join(map(str, ALLOWED_NETS)))
    if a.transport == "streamable-http":
        mcp.run(transport="streamable-http", host=a.host, port=a.port)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
