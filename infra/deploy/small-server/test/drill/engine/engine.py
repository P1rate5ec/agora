"""Stand-in for the chat engine (port 80) and the feed engine (3000, live updates 4000): just enough for the health checks."""
import http.server
import threading


class Engine(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b'{"result":"success"}' if self.path.endswith("/server_settings") else b"OK" if self.path == "/health" else b""
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *args: object) -> None:
        pass


for port in (80, 3000, 4000):
    threading.Thread(target=http.server.ThreadingHTTPServer(("", port), Engine).serve_forever).start()
