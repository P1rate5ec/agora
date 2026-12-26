"""Stand-in for Cloudflare and its tunnel: TLS on 443, plain HTTP to the loopback port, the visitor in CF-Connecting-IP."""
import http.client
import http.server
import ssl

HOP = ("connection", "transfer-encoding", "content-length", "cf-connecting-ip")


class Tunnel(http.server.BaseHTTPRequestHandler):
    def forward(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(size) if size else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP} | {"CF-Connecting-IP": "198.51.100.7"}
        server = http.client.HTTPConnection("127.0.0.1", 8480, timeout=30)
        server.request(self.command, self.path, body, headers)
        answer = server.getresponse()
        data = answer.read()
        self.send_response(answer.status)
        for k, v in answer.getheaders():
            if k.lower() not in HOP:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_HEAD = forward

    def log_message(self, *args: object) -> None:
        pass


tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
tls.load_cert_chain("/srv/tunnel/cert.pem", "/srv/tunnel/key.pem")
listener = http.server.ThreadingHTTPServer(("127.0.0.1", 443), Tunnel)
listener.socket = tls.wrap_socket(listener.socket, server_side=True)
listener.serve_forever()
