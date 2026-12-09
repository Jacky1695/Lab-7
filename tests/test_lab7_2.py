"""Lab 7.2 – kiểm thử danh sách dải mạng cho phép và từ chối tham số chèn lệnh (Bước 5)."""
import socket

import pytest

import mcp_net_server as m


@pytest.mark.parametrize("host", ["127.0.0.1", "10.1.2.3", "192.168.1.1", "172.16.0.1", "localhost"])
def test_dia_chi_trong_dai_duoc_phep(host: str) -> None:
    assert m.allowed_ip(host)


@pytest.mark.parametrize("host", ["8.8.8.8", "1.1.1.1", "0.0.0.0", "224.0.0.1", "::1"])
def test_dia_chi_ngoai_dai_bi_tu_choi(host: str) -> None:
    with pytest.raises(m.ValidationError):
        m.allowed_ip(host)


def test_allowed_nets_cau_hinh_duoc() -> None:
    lab_only = m.parse_allowed_nets("10.10.0.0/16")
    assert m.allowed_ip("10.10.5.5", lab_only) == "10.10.5.5"
    with pytest.raises(m.ValidationError):
        m.allowed_ip("10.20.0.1", lab_only)   # vẫn là IP private nhưng ngoài dải phòng thực hành


@pytest.mark.parametrize("payload", [
    "127.0.0.1; whoami",
    "127.0.0.1 && dir",
    "127.0.0.1 | calc",
    "localhost`id`",
    "$(reboot)",
    "127.0.0.1\nwhoami",
    "-n 100 127.0.0.1",
])
def test_chen_lenh_bi_tu_choi(payload: str) -> None:
    with pytest.raises(m.ValidationError):
        m.ping_host_impl(payload)
    with pytest.raises(m.ValidationError):
        m.check_port_impl(payload, 80)
    with pytest.raises(m.ValidationError):
        m.dns_lookup_impl(payload)


def test_ca_tu_choi_duoc_ghi_log(caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(m.ValidationError):
        m.allowed_ip("8.8.8.8")
    with pytest.raises(m.ValidationError):
        m.allowed_ip("127.0.0.1; whoami")
    assert sum("TỪ CHỐI" in r.message for r in caplog.records) == 2


def test_ping_localhost() -> None:
    assert m.ping_host_impl("127.0.0.1", 1).startswith("127.0.0.1: Success")


def test_ping_gioi_han_so_goi() -> None:
    out = m.ping_host_impl("127.0.0.1", 100)   # bị kẹp về MAX_PING_COUNT, không ping 100 gói
    assert out.startswith("127.0.0.1: Success")


def test_check_port_mo_va_dong() -> None:
    with socket.create_server(("127.0.0.1", 0)) as srv:
        port = srv.getsockname()[1]
        assert m.check_port_impl("127.0.0.1", port) == "open"
    assert m.check_port_impl("127.0.0.1", port, timeout=0.5) == "closed/filtered"


def test_dns_lookup_localhost() -> None:
    assert "127.0.0.1" in m.dns_lookup_impl("localhost")


@pytest.mark.anyio
async def test_mcp_tools_list_va_tools_call() -> None:
    tools = {t.name: t for t in await m.mcp.list_tools()}
    assert set(tools) == {"ping_host", "dns_lookup", "check_port"}
    assert tools["ping_host"].description and "host" in tools["ping_host"].input_schema["properties"]
    with pytest.raises(m.ToolError, match="ký tự cấm"):
        await m.mcp.call_tool("ping_host", {"host": "8.8.8.8; rm -rf /"})
    with pytest.raises(m.ToolError, match="ngoài dải"):
        await m.mcp.call_tool("check_port", {"host": "8.8.8.8", "port": 53})


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
