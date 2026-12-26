"""Stand-in for the owner's phone and a watch service: inbox.py <folder> keeps messages (POST) and pings (GET) in files."""
import http.server
import sys
import time
from pathlib import Path

folder = Path(sys.argv[1])


class Inbox(http.server.BaseHTTPRequestHandler):
    def keep(self, name: str, text: str) -> None:
        with (folder / name).open("a") as f:
            f.write(text + "\n")
        self.send_response(200)
        self.end_headers()

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        self.keep("messages", f"== {self.headers.get('Title')}\n{body.strip()}")

    def do_GET(self) -> None:
        self.keep("pings", str(int(time.time())))

    def log_message(self, *args: object) -> None:
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", 9911), Inbox).serve_forever()
