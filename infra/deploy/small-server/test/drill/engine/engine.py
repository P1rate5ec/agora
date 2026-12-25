import http.server, threading, os
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = b'{"result":"success"}' if "server_settings" in self.path else b"OK" if self.path == "/health" else b""
        self.send_response(200 if b else 404); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    do_POST = do_GET
    def log_message(self, *a): pass
if os.environ.get("SETTING_EXTERNAL_HOST"):
    open("/data/chat-secret", "a").close()
for p in (80, 3000, 4000):
    threading.Thread(target=http.server.ThreadingHTTPServer(("", p), H).serve_forever).start()
