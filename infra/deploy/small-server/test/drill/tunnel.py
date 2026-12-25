"""Stand-in for Cloudflare and its tunnel: TLS on 443, plain HTTP to the loopback port, CF-Connecting-IP set."""
import http.server, ssl, http.client, sys
class H(http.server.BaseHTTPRequestHandler):
    def go(self):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n) if n else None
        h = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "cf-connecting-ip")}; h["CF-Connecting-IP"] = "198.51.100.7"
        c = http.client.HTTPConnection("127.0.0.1", 8480, timeout=30); c.request(self.command, self.path, body, h); r = c.getresponse(); d = r.read()
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("transfer-encoding", "content-length", "connection"): self.send_header(k, v)
        self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
    do_GET = do_POST = do_HEAD = go
    def log_message(self, *a): pass
s = http.server.ThreadingHTTPServer(("127.0.0.1", 443), H)
x = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); x.load_cert_chain("/srv/cf/cert.pem", "/srv/cf/key.pem"); s.socket = x.wrap_socket(s.socket, server_side=True); s.serve_forever()
