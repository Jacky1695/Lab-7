import socket

import pytest

import mcp_net_server as m


@pytest.mark.parametrize("target", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "::1", "localhost"])
def test_internal_allowed(target: str) -> None:
    ip = m.resolve_internal_target(target)
    assert m.is_internal(m.ipaddress.ip_address(ip))


@pytest.mark.parametrize("target", ["8.8.8.8", "1.1.1.1", "0.0.0.0", "224.0.0.1"])
def test_external_ip_blocked(target: str) -> None:
    with pytest.raises(m.ValidationError):
        m.resolve_internal_target(target)


@pytest.mark.parametrize("payload", [
    "127.0.0.1; whoami",
    "127.0.0.1 && dir",
    "127.0.0.1 | calc",
    "localhost`id`",
    "$(reboot)",
    "127.0.0.1\nwhoami",
    "-n 100 127.0.0.1",
])
def test_command_injection_blocked(payload: str) -> None:
    with pytest.raises(m.ValidationError):
        m.ping_host_impl(payload)
    with pytest.raises(m.ValidationError):
        m.check_port_impl(payload, 80)
    with pytest.raises(m.ValidationError):
        m.dns_lookup_impl(payload)


def test_ping_localhost() -> None:
    out = m.ping_host_impl("127.0.0.1", 1)
    assert out.startswith("127.0.0.1: reachable")


def test_check_port_open_and_closed() -> None:
    with socket.create_server(("127.0.0.1", 0)) as srv:
        port = srv.getsockname()[1]
        assert m.check_port_impl("127.0.0.1", port)["open"] is True
    assert m.check_port_impl("127.0.0.1", port, timeout=0.5)["open"] is False


def test_check_port_range() -> None:
    with pytest.raises(m.ValidationError):
        m.check_port_impl("127.0.0.1", 70000)


def test_dns_lookup_localhost() -> None:
    res = m.dns_lookup_impl("localhost")
    assert any(a in ("127.0.0.1", "::1") for a in res["addresses"])


@pytest.mark.anyio
async def test_mcp_tools_list_and_call() -> None:
    tools = {t.name for t in await m.mcp.list_tools()}
    assert tools == {"ping_host", "dns_lookup", "check_port"}
    with pytest.raises(m.ToolError, match="ký tự cấm"):
        await m.mcp.call_tool("ping_host", {"target": "8.8.8.8; rm -rf /"})
    with pytest.raises(m.ToolError, match="không thuộc dải nội bộ"):
        await m.mcp.call_tool("check_port", {"target": "8.8.8.8", "port": 53})


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
