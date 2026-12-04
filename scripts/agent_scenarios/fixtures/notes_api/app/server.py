import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.auth import user_for
from app.store import Store

STORE = Store()


class Handler(BaseHTTPRequestHandler):
    def _user(self):
        user = user_for(self.headers.get("Authorization"))
        if user is None:
            self._send(401, {"error": "unauthorized"})
        return user

    def _send(self, code, data, content_type="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True})
        user = self._user()
        if user is None:
            return
        if self.path == "/notes":
            return self._send(200, [vars(n) for n in STORE.list(user)])
        self._send(404, {"error": "not found"})

    def do_POST(self):
        user = self._user()
        if user is None:
            return
        if self.path == "/notes":
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
            note = STORE.add(user, data.get("title", ""), data.get("body", ""))
            return self._send(201, vars(note))
        self._send(404, {"error": "not found"})


def serve(port=8000):
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    serve()
