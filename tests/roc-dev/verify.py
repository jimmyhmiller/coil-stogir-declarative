#!/usr/bin/env python3
"""Untimed output checks for the two http-simple executables on loopback."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
import threading


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        self.server.calls.append(self.path)
        if self.path not in self.server.data:
            return self.send_error(404)
        mime, raw = self.server.data[self.path]
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def check(server, path, hello, foo, html):
    server.data = {
        "/utf8test": ("text/plain; charset=utf-8", hello.encode()),
        "/": ("application/json", json.dumps({"foo": foo}, ensure_ascii=False).encode()),
        "/html": ("text/html; charset=utf-8", html.encode()),
    }
    server.calls = []
    result = subprocess.run([path], capture_output=True, timeout=15)
    expected = (f"I received '{hello}' from the server.\n"
                f'The json I received was: {{ foo: "{foo}" }}\n'
                f"Response body:\n{html}\n").encode()
    if (result.returncode or result.stdout != expected or result.stderr
            or server.calls != list(server.data)):
        raise RuntimeError(f"{path} returned {result.returncode} after {server.calls}, "
                           f"stdout={result.stdout[:500]!r}, stderr={result.stderr[:1000]!r}")
    print(path.name, "passed GET, JSON and HTML output")


def run(paths):
    with HTTPServer(("127.0.0.1", 9000), Fixture) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for path in paths:
                check(server, path, "Hello utf8", "Hello Json!",
                      "<html>\n<body>Basic CLI HTTP test</body>\n</html>")
                check(server, path, "A longer UTF-8 reply — こんにちは 🌍", "café / 雪 " * 32,
                      "<html>åßç</html>")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Provide one or both http-simple binary paths")
    run([Path(arg).resolve() for arg in sys.argv[1:]])
