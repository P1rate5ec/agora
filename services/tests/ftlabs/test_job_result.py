"""What a finished run stores: measured files and whitelisted numbers, and practice runs say that they are practice."""
import hashlib

from agora.modules.ftlabs.storage import PracticeStore, practice_weights


def test_practice_result_is_complete_and_labelled(w):
    j = w.trained()
    r = j["result"]
    assert j["practice"] and r["metrics"]["practice"] is True and r["metrics"]["improved"]
    assert [f["name"] for f in r["files"]] == ["adapter_model.safetensors"] and r["files"][0]["sha256"] == r["weights_sha256"]
    assert set(r) == {"metrics", "weights_sha256", "weights_file", "files"}


def test_practice_file_is_valid_safetensors_and_says_what_it_is():
    import json
    import struct

    raw = practice_weights("job")
    n = struct.unpack("<Q", raw[:8])[0]
    head = json.loads(raw[8:8 + n])
    assert head["__metadata__"]["practice"] == "true" and len(raw) == 8 + n + head["practice"]["data_offsets"][1]
    key = "models/e/job/adapter_model.safetensors"
    assert PracticeStore().sha256(key) == hashlib.sha256(raw).hexdigest()


def test_two_runs_differ(w):
    first = w.trained()["result"]["weights_sha256"]
    w.train()
    w.work()
    w.finish()
    assert w.detail()["jobs"][-1]["result"]["weights_sha256"] != first
