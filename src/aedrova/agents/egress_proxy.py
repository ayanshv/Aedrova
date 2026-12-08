"""Aedrova's own allowlist proxy for the agent's shell on Windows.

Codex's domain proxy only runs in its macOS sandbox. In its Windows sandbox, turning the network
on opens everything (seen in tests/test_windows_agent_network.py on a real Windows runner). So
on Windows the sandbox network stays off, which blocks every direct connection out, while
loopback still works. The agent's shell is pointed at this proxy on 127.0.0.1, which runs in
Aedrova outside the sandbox and connects only to allowlisted hosts on web ports. A program that
ignores the proxy settings reaches nothing.
"""

import ipaddress
import select
import socket
import socketserver
import threading

WEB_PORTS = {80, 443}
MAX_HEADER = 16 * 1024
IDLE = 300  # seconds a tunnel may sit silent before it is closed
REFUSED = (
    b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nConnection: close\r\n"
    b"X-Aedrova: blocked-by-allowlist\r\n\r\n"
    b"blocked-by-allowlist: Aedrova lets the agent reach package registries and documentation "
    b"only.\n"
)
BAD = b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n"
UNREACHABLE = b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n"


def allowed(host, domains):
    """True for a host name on the list. `*.x.org` covers subdomains of x.org only."""
    host = str(host or "").strip().lower().rstrip(".")
    if not host:
        return False
    try:
        ipaddress.ip_address(host.strip("[]"))
        return False  # addresses, never names, so the list cannot be stepped around
    except ValueError:
        pass
    for domain in domains:
        domain = domain.lower()
        if domain.startswith("*."):
            if host.endswith(domain[1:]) and host != domain[2:]:
                return True
        elif host == domain:
            return True
    return False


def proxy_environment(port):
    """What points the agent's tools at the proxy: curl, pip, npm, git, Python and Node."""
    address = f"http://127.0.0.1:{port}"
    loopback = "localhost,127.0.0.1,::1"
    env = {}
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env[name] = env[name.lower()] = address
    env["NO_PROXY"] = env["no_proxy"] = loopback
    env["npm_config_proxy"] = env["npm_config_https_proxy"] = address
    env["YARN_HTTP_PROXY"] = env["YARN_HTTPS_PROXY"] = address
    env["PIP_PROXY"] = address
    return env


def _dial(host, port):
    return socket.create_connection((host, port), timeout=20)


def _split_target(target, default_port):
    host, _, port = target.rpartition(":")
    if not host or not port.isdigit():
        return target.strip("[]"), default_port
    return host.strip("[]"), int(port)


def _pump(a, b):
    sockets = [a, b]
    while True:
        ready, _, failed = select.select(sockets, [], sockets, IDLE)
        if failed or not ready:
            return
        for source in ready:
            data = source.recv(65536)
            if not data:
                return
            (b if source is a else a).sendall(data)


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        proxy, client = self.server.proxy, self.request
        client.settimeout(30)
        head = b""
        try:
            while b"\r\n\r\n" not in head:
                chunk = client.recv(4096)
                if not chunk:
                    return
                head += chunk
                if len(head) > MAX_HEADER:
                    client.sendall(BAD)
                    return
        except OSError:
            return
        line = head.split(b"\r\n", 1)[0].decode("latin-1")
        parts = line.split()
        if len(parts) != 3:
            client.sendall(BAD)
            return
        method, target, _version = parts
        if method.upper() == "CONNECT":
            host, port = _split_target(target, 443)
            rest = b""
        else:
            from urllib.parse import urlsplit

            url = urlsplit(target)
            if url.scheme != "http" or not url.hostname:
                client.sendall(BAD)
                return
            host, port = url.hostname, url.port or 80
            path = (url.path or "/") + (("?" + url.query) if url.query else "")
            rest = head.replace(target.encode("latin-1"), path.encode("latin-1"), 1)
        if port not in WEB_PORTS or not allowed(host, proxy.domains):
            proxy.refused.append(host)
            client.sendall(REFUSED)
            return
        try:
            upstream = proxy.dial(host, port)
        except OSError:
            client.sendall(UNREACHABLE)
            return
        with upstream:
            if method.upper() == "CONNECT":
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            else:
                upstream.sendall(rest)
            client.settimeout(None)
            _pump(client, upstream)


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class EgressProxy:
    def __init__(self, domains, *, dial=_dial):
        self.domains = tuple(domains)
        self.dial = dial
        self.refused = []  # host names the agent tried and was refused, for the record
        self.server = None

    @property
    def port(self):
        return self.server.server_address[1] if self.server else None

    def start(self):
        if self.server is None:
            self.server = _Server(("127.0.0.1", 0), _Handler)
            self.server.proxy = self
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self.port

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
