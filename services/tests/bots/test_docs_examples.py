"""The two example bots in docs/bots.md are real programs: they are run here and given requests signed by Agora's code."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agora.modules.bots import webhook

HERE = Path(__file__).parent / "examples"
DOC = Path(__file__).resolve().parents[3] / "docs" / "bots.md"
SECRET, OLD = "a-secret", "the-old-secret"
RUN = {"bot_server.py": [sys.executable], "bot_server.mjs": [shutil.which("node") or ""]}


@pytest.fixture(params=sorted(RUN))
def port(request):
    if not RUN[request.param][0]:
        pytest.skip("node is not installed")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    p = subprocess.Popen([*RUN[request.param], str(HERE / request.param), str(free)],
                         env={**os.environ, "AGORA_BOT_SECRET": SECRET}, stderr=subprocess.DEVNULL)
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", free), 0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield free
    p.terminate()
    p.wait(10)


def _post(port, secrets, did, *, command=None, age=0, tamper=False):
    body = json.dumps({"delivery_id": did, "command": command, "message": {
        "text": "what is a prior?", "sender": {"id": "usr_1", "display_name": "Zoë"}}}).encode()
    headers = webhook.headers_for(secrets, did, 1, body, now=time.time() - age)
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("POST", "/hook", body + b" " if tamper else body, {**headers, "Content-Type": "application/json"})
    r = c.getresponse()
    return r.status, json.loads(r.read())


def test_example_bot(port):
    assert _post(port, [SECRET], "d1") == (200, {"reply": "Zoë, you wrote: what is a prior?"})
    assert _post(port, [SECRET], "d1") == (200, {})  # a repeated delivery is answered once
    assert _post(port, [SECRET], "d2", command="help") == (200, {"reply": "Ask me anything, or type /help."})
    assert _post(port, ["the-next-secret", SECRET], "d3")[0] == 200  # during a rotation
    assert _post(port, [OLD], "d4")[0] == 401
    assert _post(port, [SECRET], "d5", tamper=True)[0] == 401
    assert _post(port, [SECRET], "d6", age=600)[0] == 401


@pytest.mark.parametrize("name", sorted(RUN))
def test_the_guide_shows_exactly_the_tested_code(name):
    assert (HERE / name).read_text().strip() in DOC.read_text()
