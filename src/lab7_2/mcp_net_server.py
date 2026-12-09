"""MCP Server công cụ mạng cho Lab 7.2: ping_host, dns_lookup, check_port.

Bảo mật:
- Chỉ cho phép đích thuộc dải nội bộ (private/loopback) kiểm tra bằng module ipaddress.
- Hostname được kiểm tra bằng regex chặt (chặn ; && | ` $ ...).
- subprocess chạy với danh sách tham số, KHÔNG dùng shell=True.

Chạy:
    python src/lab7_2/mcp_net_server.py                      # stdio (MCP Inspector)
    python src/lab7_2/mcp_net_server.py --transport streamable-http --port 8002
"""
from __future__ import annotations

import argparse
import ipaddress
import logging
import platform
import re
import socket
import subprocess

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

log = logging.getLogger("mcp_net")

HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


class ValidationError(ValueError):
    """Đầu vào bị từ chối vì lý do bảo mật."""


def is_internal(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (ip.is_private or ip.is_loopback) and not ip.is_unspecified and not ip.is_multicast


def validate_hostname(name: str) -> str:
    name = name.strip()
    if not HOSTNAME_RE.fullmatch(name):
        log.warning("BLOCKED hostname không hợp lệ: %r", name)
        raise ValidationError(f"Hostname không hợp lệ hoặc chứa ký tự cấm: {name!r}")
    return name


def resolve_internal_target(target: str) -> str:
    """Trả về IP nội bộ hợp lệ hoặc ném ValidationError."""
    target = target.strip()
    try:
        ip = ipaddress.ip_address(target)
    except ValueError:
        host = validate_hostname(target)
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror as exc:
            raise ValidationError(f"Không phân giải được {host}: {exc}") from exc
        ips = {ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos}
        external = [str(i) for i in ips if not is_internal(i)]
        if external:
            log.warning("BLOCKED %s phân giải ra IP ngoài dải nội bộ: %s", host, external)
            raise ValidationError(f"{host} phân giải ra IP ngoài dải nội bộ: {external}")
        ip = sorted(ips, key=lambda x: (x.version, int(x)))[0]
    if not is_internal(ip):
        log.warning("BLOCKED IP ngoài whitelist: %s", ip)
        raise ValidationError(f"IP {ip} không thuộc dải nội bộ được phép")
    return str(ip)


def ping_host_impl(target: str, count: int = 2) -> str:
    ip = resolve_internal_target(target)
    if not 1 <= count <= 5:
        raise ValidationError("count phải trong khoảng 1..5")
    flag = "-n" if platform.system() == "Windows" else "-c"
    cmd = ["ping", flag, str(count), ip]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, shell=False, check=False)
    except FileNotFoundError as exc:
        raise RuntimeError("Không tìm thấy lệnh ping") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ping {ip} quá thời gian") from exc
    status = "reachable" if proc.returncode == 0 else "unreachable"
    return f"{ip}: {status}\n{proc.stdout.strip()}"


def dns_lookup_impl(hostname: str) -> dict[str, list[str] | str]:
    host = validate_hostname(hostname)
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise RuntimeError(f"Không phân giải được {host}: {exc}") from exc
    addrs = sorted({i[4][0] for i in infos})
    return {"hostname": host, "addresses": addrs}


def check_port_impl(target: str, port: int, timeout: float = 2.0) -> dict[str, str | int | bool]:
    ip = resolve_internal_target(target)
    if not 1 <= port <= 65535:
        raise ValidationError("port phải trong khoảng 1..65535")
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            is_open = True
    except (ConnectionRefusedError, socket.timeout, TimeoutError):
        is_open = False
    except OSError as exc:
        log.info("check_port %s:%d lỗi: %s", ip, port, exc)
        is_open = False
    return {"host": ip, "port": port, "open": is_open}


mcp = MCPServer("lab7-net-tools")


@mcp.tool()
def ping_host(target: str, count: int = 2) -> str:
    """Ping một host trong mạng nội bộ (IP private/loopback)."""
    try:
        return ping_host_impl(target, count)
    except (ValidationError, RuntimeError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def dns_lookup(hostname: str) -> dict[str, list[str] | str]:
    """Phân giải tên miền thành danh sách địa chỉ IP."""
    try:
        return dns_lookup_impl(hostname)
    except (ValidationError, RuntimeError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def check_port(target: str, port: int) -> dict[str, str | int | bool]:
    """Kiểm tra cổng TCP có mở trên host nội bộ hay không."""
    try:
        return check_port_impl(target, port)
    except (ValidationError, RuntimeError) as exc:
        raise ToolError(str(exc)) from exc


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--port", type=int, default=8002)
    args = parser.parse_args()
    if args.transport == "streamable-http":
        mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
