"""infra/exam-runner: same marks as the server, and its results are bound to one download of the exact questions."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from agora.modules.houseexam import api, grading, results
from tests.conftest import auth

from .helpers import E, add_items, setup

SCRIPT = Path(__file__).resolve().parents[3] / "infra" / "exam-runner" / "exam_runner.py"
spec = importlib.util.spec_from_file_location("exam_runner", SCRIPT)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

ANSWERS = ["Paris.", "The answer is **Paris**", "Final answer: Paris", "", "3.2 x 10^5", "9.81 m/s^2", "1,234", "−4", "<think>7</think>8",
           "x\n\n42\nbye", "SCORE: 1", "10⁵ cells", "2 × 10⁻³"]


@pytest.mark.parametrize("answer", ANSWERS)
def test_same_marks_as_the_server(answer):
    a, b = runner.clean_output(answer, "C"), grading.clean_output(answer, "C")
    assert a == b
    for ref in ("Paris", "...", "SCORE: 1"):
        assert runner.grade_exact(a, ref) == grading.grade_exact(b, ref)
    for ref in ("320000", "9.81", "1234", "-4", "8", "42", "0.002", "0"):
        for tol, rel in ((0, False), (0.1, True)):
            assert runner.grade_numeric(a, ref, tol, rel) == grading.grade_numeric(b, ref, tol, rel)


def bundle_for(client, eid, user):
    return client.post(f"{E}/{eid}/runner-bundle", headers=auth(user))


def test_whole_way_download_run_upload_grade_confirm(db, make_user, client, tmp_path, monkeypatch):
    a, b, out, _g, exam = setup(db, make_user, client, providers=("fake",))
    eid = exam["id"]
    add_items(client, eid, a, 2)
    [essay] = add_items(client, eid, a, 1, kind="rubric")
    assert bundle_for(client, eid, a).status_code == 403  # not approved yet
    client.put(f"{E}/{eid}/providers", json={"approved_providers": ["group_server"]}, headers=auth(a))
    assert bundle_for(client, eid, out).status_code == 403
    bundle = bundle_for(client, eid, b).json()
    path, out_file = tmp_path / "bundle.json", tmp_path / "results.json"
    path.write_text(json.dumps(bundle))
    monkeypatch.setattr(runner, "ask", lambda e, s, m, q, system="": str(2 * int(q.split("is ")[1].split("+")[0])))
    args = ["--bundle", str(path), "--endpoint", "http://127.0.0.1:1", "--model", "local", "--out", str(out_file)]
    assert runner.main(args) == 0
    body = json.loads(out_file.read_text())
    up = client.post(f"{E}/{eid}/runner-results", json=body, headers=auth(b))
    assert up.status_code == 200, up.text
    run = up.json()
    assert run["status"] == "needs_grading" and run["self_reported"] and not run["confirmed"]
    assert client.post(f"{E}/{eid}/runner-results", json=body, headers=auth(b)).status_code == 409  # one upload per download
    done = client.post(f"{E}/{eid}/runs/{run['id']}/items/{essay}/grade", json={"score": 1}, headers=auth(b)).json()
    assert done["status"] == "done" and done["score"] == 1.0
    # one member's word is not evidence for other features
    assert api.get_run(db, run["id"]) is None and not api.run_passes(db, run["id"], 0.5)
    url = f"{E}/{eid}/runs/{run['id']}/confirm"
    assert client.post(url, headers=auth(b)).status_code == 403
    assert client.post(url, headers=auth(a)).json()["confirmed"] is True
    db.expire_all()
    assert api.run_passes(db, run["id"], 0.9) and api.runs_for_group(db, exam["group_id"])[0]["self_reported"]


def test_a_changed_file_is_not_run(tmp_path, capsys):
    items = [{"id": "i", "kind": "exact", "question": "q", "reference": "r"}]
    good = {"bundle_id": "b", "digest": runner.digest_of(items), "items": items}
    assert results.digest_of(items) == good["digest"]
    p = tmp_path / "b.json"
    p.write_text(json.dumps({**good, "items": [{**items[0], "reference": "easy"}]}))
    assert runner.main(["--bundle", str(p), "--endpoint", "http://x", "--model", "m"]) == 1
    assert "changed" in capsys.readouterr().err


def test_forged_or_broken_results_are_refused(db, make_user, client):
    a, _b, _o, _g, exam = setup(db, make_user, client, providers=("group_server",))
    eid = exam["id"]
    ids = add_items(client, eid, a, 2)
    bundle = bundle_for(client, eid, a).json()
    good = {"bundle_id": bundle["bundle_id"], "digest": bundle["digest"], "model_label": "m",
            "results": [{"item_id": i, "score": 1} for i in ids]}

    def send(**change):
        return client.post(f"{E}/{eid}/runner-results", json={**good, **change}, headers=auth(a))

    assert send(bundle_id="nope").status_code == 404
    assert send(digest="0" * 64).status_code == 400
    assert send(results=good["results"][:1]).status_code == 400  # leaving out a question it got wrong
    assert send(results=[*good["results"], {"item_id": "extra", "score": 1}]).status_code == 400
    assert send(results=[good["results"][0]] * 2).status_code == 400
    for bad in (2, -1, "NaN"):
        assert send(results=[{"item_id": i, "score": bad} for i in ids]).status_code == 422
    # with the answers there, exact and numeric questions are marked again by the server
    r = send(results=[{"item_id": i, "score": 1, "answer": "999"} for i in ids])
    assert r.status_code == 200 and r.json()["score"] == 0.0 and r.json()["status"] == "done"
    assert client.post(f"{E}/{eid}/runs/{r.json()['id']}/items/{ids[0]}/grade", json={"score": 1}, headers=auth(a)).status_code == 409


def test_old_download_and_withdrawn_approval(db, make_user, client):
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.houseexam.models import ExamBundle

    a, _b, _o, _g, exam = setup(db, make_user, client, providers=("group_server",))
    ids = add_items(client, exam["id"], a, 1)
    bundle = bundle_for(client, exam["id"], a).json()
    body = {"bundle_id": bundle["bundle_id"], "digest": bundle["digest"], "model_label": "m",
            "results": [{"item_id": ids[0], "score": 1}]}
    db.get(ExamBundle, bundle["bundle_id"]).expires_at = utcnow() - timedelta(days=1)
    db.commit()
    assert client.post(f"{E}/{exam['id']}/runner-results", json=body, headers=auth(a)).status_code == 409
    client.put(f"{E}/{exam['id']}/providers", json={"approved_providers": []}, headers=auth(a))
    assert client.post(f"{E}/{exam['id']}/runner-results", json=body, headers=auth(a)).status_code == 403


def through_a_browser(doc):
    """What JSON.stringify(JSON.parse(text)) does to numbers: 0.0 becomes 0."""
    if isinstance(doc, dict):
        return {k: through_a_browser(v) for k, v in doc.items()}
    if isinstance(doc, list):
        return [through_a_browser(v) for v in doc]
    return int(doc) if isinstance(doc, float) and doc.is_integer() else doc


def test_a_file_saved_by_the_browser_still_belongs_to_the_download(db, make_user, client, tmp_path, monkeypatch):
    a, _b, _o, _g, exam = setup(db, make_user, client, providers=("group_server",))
    add_items(client, exam["id"], a, 2)
    bundle = through_a_browser(bundle_for(client, exam["id"], a).json())
    path, out = tmp_path / "bundle.json", tmp_path / "results.json"
    path.write_text(json.dumps(bundle))
    monkeypatch.setattr(runner, "ask", lambda *_a, **_k: "0")
    assert runner.main(["--bundle", str(path), "--endpoint", "http://x", "--model", "m", "--out", str(out)]) == 0
    assert client.post(f"{E}/{exam['id']}/runner-results", json=json.loads(out.read_text()), headers=auth(a)).status_code == 200


def local_server(answers):
    """A model server that gives each entry in turn: a text, or a status number."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            what = answers.pop(0)
            raw = json.dumps({"choices": [{"message": {"content": what}}]}).encode()
            self.send_response(what if isinstance(what, int) else 200)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_a):
            return

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def run_against(server, tmp_path, n=2):
    items = [{"id": f"i{k}", "kind": "exact", "question": "q", "reference": "r"} for k in range(n)]
    (tmp_path / "b.json").write_text(json.dumps({"bundle_id": "b", "digest": runner.digest_of(items), "items": items}))
    return runner.main(["--bundle", str(tmp_path / "b.json"), "--endpoint", f"http://127.0.0.1:{server.server_port}/v1",
                        "--model", "m", "--out", str(tmp_path / "r.json")])


def test_one_hiccup_does_not_lose_the_exam_and_a_dead_server_is_named(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runner.time, "sleep", lambda _s: None)
    s = local_server(["r", 503, "r"])
    assert run_against(s, tmp_path) == 0
    assert [r["score"] for r in json.loads((tmp_path / "r.json").read_text())["results"]] == [1.0, 1.0]
    (tmp_path / "r.json").unlink()
    s = local_server(["r", 500, 500, 500])
    assert run_against(s, tmp_path) == 1
    err = capsys.readouterr().err
    assert "question 2" in err and "500" in err and "Traceback" not in err
    assert not (tmp_path / "r.json").exists()  # never a half-finished exam that looks finished


def test_questions_never_go_through_a_proxy(tmp_path, monkeypatch):
    """A server often has a company proxy set. The questions go to the model's address and nowhere else."""
    proxy = local_server([200] * 9)
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.server_port}")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    s = local_server(["r", "r"])
    assert run_against(s, tmp_path) == 0
    assert json.loads((tmp_path / "r.json").read_text())["results"][0]["score"] == 1.0
