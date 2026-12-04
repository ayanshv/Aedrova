"""Aedrova's own allowlist proxy, used on Windows where Codex's sandbox has no domain filter."""

import socket
import socketserver
import sys
import threading

import pytest

from aedrova.agents import network
from aedrova.agents.egress_proxy import EgressProxy, allowed, proxy_environment


class Echo(socketserver.BaseRequestHandler):
    def handle(self):
        data = self.request.recv(1024)
        if data.startswith(b"GET "):
            self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello")
        else:
            self.request.sendall(b"echo:" + data)


@pytest.fixture
def upstream():
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Echo)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture
def proxy(upstream):
    dialed = []

    def dial(host, port):
        dialed.append((host, port))
        return socket.create_connection(("127.0.0.1", upstream), timeout=5)

    egress = EgressProxy(("pypi.org", "*.pythonhosted.org"), dial=dial)
    egress.start()
    yield egress, dialed
    egress.stop()


def ask(port, request):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
        connection.sendall(request)
        reply = connection.recv(4096)
        if reply.startswith(b"HTTP/1.1 200") and b"CONNECT" in request:
            connection.sendall(b"ping")
            reply += b"|" + connection.recv(1024)
        return reply


def test_an_allowed_host_is_tunnelled(proxy):
    egress, dialed = proxy
    reply = ask(egress.port, b"CONNECT pypi.org:443 HTTP/1.1\r\nHost: pypi.org:443\r\n\r\n")
    assert reply.startswith(b"HTTP/1.1 200") and reply.endswith(b"echo:ping")
    assert dialed == [("pypi.org", 443)]


def test_any_other_host_is_refused_without_dialing(proxy):
    egress, dialed = proxy
    reply = ask(egress.port, b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
    assert reply.startswith(b"HTTP/1.1 403") and b"blocked-by-allowlist" in reply
    assert dialed == []


def test_plain_http_is_forwarded_only_for_allowed_hosts(proxy):
    egress, dialed = proxy
    reply = ask(egress.port, b"GET http://pypi.org/simple/ HTTP/1.1\r\nHost: pypi.org\r\n\r\n")
    assert reply.endswith(b"hello")
    denied = ask(egress.port, b"GET http://evil.test/ HTTP/1.1\r\nHost: evil.test\r\n\r\n")
    assert denied.startswith(b"HTTP/1.1 403")
    assert dialed == [("pypi.org", 80)]


def test_wildcards_match_subdomains_only():
    domains = ("*.pythonhosted.org", "pypi.org")
    assert allowed("files.pythonhosted.org", domains)
    assert allowed("PyPI.org.", domains)
    assert not allowed("pythonhosted.org.evil.com", domains)
    assert not allowed("evilpythonhosted.org", domains)
    assert not allowed("pypi.org.evil.com", domains)
    assert not allowed("93.184.216.34", domains)
    assert not allowed("", domains)


def test_ports_other_than_web_ports_are_refused(proxy):
    egress, dialed = proxy
    reply = ask(egress.port, b"CONNECT pypi.org:22 HTTP/1.1\r\n\r\n")
    assert reply.startswith(b"HTTP/1.1 403") and dialed == []


def test_the_shell_is_pointed_at_the_proxy_and_keeps_loopback_direct():
    env = proxy_environment(5555)
    for key in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "http_proxy",
        "https_proxy",
        "npm_config_proxy",
        "npm_config_https_proxy",
    ):
        assert env[key] == "http://127.0.0.1:5555"
    assert "127.0.0.1" in env["NO_PROXY"] and "localhost" in env["no_proxy"]


def test_windows_builds_keep_the_sandbox_offline_and_use_the_proxy(monkeypatch, tmp_path):
    from aedrova.agents import runtime

    seen = {}
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(runtime, "executable", lambda _name: sys.executable)
    monkeypatch.setattr(runtime.windows_sandbox, "shell_environment", lambda *_a: {})

    def fake_run(runner, project, prompt, *, plan, command, env):
        seen["command"] = " ".join(command)
        return "ok"

    monkeypatch.setattr("aedrova.agents.codex_approvals.run", fake_run)
    runner = runtime.LocalRunner(lambda _t: None)
    runner.permission_mode = "full"
    runner.run("codex", tmp_path, "Build", plan=False)
    assert "permissions.aedrova.network.enabled=false" in seen["command"]
    assert "network_proxy" not in seen["command"]
    assert 'HTTPS_PROXY="http://127.0.0.1:' in seen["command"]
    assert runner.egress is None  # stopped with the run


def test_the_mac_keeps_codexs_own_domain_proxy():
    text = " ".join(network.codex_network(False))
    assert "features.network_proxy=true" in text
