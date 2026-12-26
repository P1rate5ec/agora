"""Real fine-tuning proof. Skipped unless AGORA_LIVE_TRAINING=1 and torch/peft/transformers are installed.

Builds a 2-layer GPT-2 with random weights and a character vocabulary locally (no downloads), runs LoRA and full
fine-tunes for a few CPU steps, checks the loss fell, an evaluation ran, and artifacts are in the store. Then the same
through the real runner process and the whole API journey, and with a "pretrained" model saved to a local folder.
"""
import hashlib
import json
import os
import time

import pytest

from agora.modules.ftlabs import basemodels, training
from agora.modules.ftlabs.datasets import DataProblem, DatasetStore
from agora.modules.ftlabs.storage import LocalArtifactStore

pytestmark = pytest.mark.skipif(os.environ.get("AGORA_LIVE_TRAINING") != "1", reason="set AGORA_LIVE_TRAINING=1")
pytest.importorskip("torch")
pytest.importorskip("peft")
pytest.importorskip("transformers")

TEXT = ("the protein folds into a stable helix. the enzyme binds its substrate. " * 12).split(". ")
TRAIN, HELD = [t + "." for t in TEXT[:-4]], [t + "." for t in TEXT[-4:]]
FILE = "\n".join(TRAIN + HELD).encode()


def raw(method: str, **kw):
    return {"method": method, "base_model": "tiny-gpt2", "params_b": 0.0001, "train_tokens_m": 0.001, "learning_rate": 5e-3,
            "batch_size": 4, "max_seq_len": 64, "max_steps": 25, "lora_rank": 8, "lora_alpha": 16, "seed": 1, **kw}


def spec(method: str, **kw):
    return training.validate_spec(raw(method, **kw))


@pytest.fixture
def store(tmp_path):
    return LocalArtifactStore(tmp_path / "artifacts")


def _run(store, s, **kw):
    from agora.modules.ftlabs.training_runner import run_job

    return run_job(s, TRAIN, HELD, store, "models/e/j", **kw)


def test_lora_trains_evaluates_and_stores(store):
    m = _run(store, spec("lora"))["metrics"]
    assert m["steps"] == 25 and m["train_loss_last"] < m["train_loss_first"]
    assert m["eval_loss_after"] < m["eval_loss_before"] and m["improved"]
    assert m["trainable_params"] < m["total_params"] * 0.5  # only adapters train
    files = training.collect_files(store, "e", "j")
    assert {"adapter_model.safetensors", "adapter_config.json", "metrics.json", "tokenizer.json", "spec.json"} <= set(files)
    assert json.loads(store.get("models/e/j/metrics.json"))["steps"] == 25
    assert files["adapter_model.safetensors"]["sha256"] == store.sha256("models/e/j/adapter_model.safetensors")


def test_full_finetune_writes_weights(store):
    res = _run(store, spec("full", learning_rate=2e-3, max_steps=20))
    assert res["metrics"]["trainable_params"] == res["metrics"]["total_params"] and res["metrics"]["improved"]
    assert res["weights_file"] == "model.safetensors" and "models/e/j/model.safetensors" in store.list("models/e/j")


def test_problems_have_codes(store):
    from agora.modules.ftlabs.training_runner import run_job

    with pytest.raises(DataProblem) as err:
        _run(store, spec("qlora"))
    assert err.value.code == "method_unsupported"
    with pytest.raises(DataProblem) as err:
        run_job(spec("lora"), [], [], store, "models/e/j")
    assert err.value.code == "data_empty"


def _local_model(folder):
    """A tiny "pretrained" model with a real tokenizer, saved like a downloaded one."""
    from tokenizers import Tokenizer, models, pre_tokenizers
    from transformers import LlamaConfig, LlamaForCausalLM, PreTrainedTokenizerFast

    words = sorted({w for t in TRAIN for w in t.replace(".", " .").split()})
    tok = Tokenizer(models.WordLevel({w: i for i, w in enumerate(["<unk>", "</s>", *words])}, unk_token="<unk>"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    PreTrainedTokenizerFast(tokenizer_object=tok, unk_token="<unk>", eos_token="</s>").save_pretrained(str(folder))
    LlamaForCausalLM(LlamaConfig(vocab_size=len(words) + 2, hidden_size=32, intermediate_size=64, num_hidden_layers=2,
                                 num_attention_heads=2, max_position_embeddings=64, bos_token_id=1, eos_token_id=1)
                     ).save_pretrained(str(folder), safe_serialization=True)


@pytest.mark.parametrize("method", ["lora", "full"])
def test_local_pretrained_folder(store, tmp_path, method):
    folder = tmp_path / "small-llama"
    _local_model(folder)
    res = _run(store, spec(method, base_model="small-llama", max_seq_len=32), base_path=str(folder))
    assert res["metrics"]["improved"] and not res["metrics"]["test_only"]
    for key in store.list("models/e/j"):
        if key.endswith(".json"):
            assert str(tmp_path) not in store.get(key).decode(), key  # no server folder in the files the group gets
    (folder / "model.safetensors").rename(folder / "pytorch_model.bin")
    with pytest.raises(DataProblem):
        _run(store, spec(method, base_model="small-llama"), base_path=str(folder))


def test_journey_with_the_real_process(w, tmp_path, monkeypatch):
    """Upload, train in the runner process, accept and hand over a model made from a local base model folder."""
    from agora.modules.ftlabs.training_torch import TorchTrainingBackend

    folder = tmp_path / "small-llama"
    _local_model(folder)
    listed = tmp_path / "models.json"
    listed.write_text(json.dumps([{"key": "small-llama", "label": "Small Llama", "path": str(folder), "licence": "apache-2.0"}]))
    monkeypatch.setenv(basemodels.ENV, str(listed))
    training.set_backend(TorchTrainingBackend(LocalArtifactStore(tmp_path / "art"), DatasetStore(tmp_path / "data")))
    w.request(base_model="small-llama", training_location="agora_managed")
    p = w.plan(plan_spec=raw("lora", max_seq_len=32))
    assert p["base_model_info"]["licence"] == "apache-2.0"
    w.ok(w.agree())
    w.src = w.source()
    w.ok(w.client.post(f"/v1/ftlabs/engagements/{w.eid}/sources/{w.src['id']}/file", headers=w.member_h,
                       files={"file": ("a.txt", FILE, "text/plain")}))
    w.train()
    w.work()
    deadline = time.time() + 300
    while w.detail()["jobs"][0]["status"] == "running" and time.time() < deadline:
        time.sleep(1)
        w.work()
    w.job = w.detail()["jobs"][0]
    assert w.job["status"] == "succeeded", (w.job, *[p.read_text() for p in (tmp_path / "art").glob("runs/*/log.txt")])
    assert w.job["result"]["metrics"]["improved"] and str(tmp_path) not in json.dumps(w.detail())
    name = w.job["result"]["weights_file"]
    data = w.get(f"/engagements/{w.eid}/jobs/{w.job['id']}/files/{name}").content
    assert hashlib.sha256(data).hexdigest() == w.job["result"]["weights_sha256"]
    w.ok(w.accept())
    assert w.ok(w.post(f"/engagements/{w.eid}/handover"))["weights_sha256"] == w.job["result"]["weights_sha256"]


def test_cancel_stops_the_real_process(w, tmp_path):
    from agora.modules.ftlabs.training_torch import TorchTrainingBackend

    training.set_backend(TorchTrainingBackend(LocalArtifactStore(tmp_path / "art"), DatasetStore(tmp_path / "data")))
    w.request(base_model="tiny-gpt2", training_location="agora_managed")
    w.plan(plan_spec=raw("lora", max_steps=1_000_000))
    w.ok(w.agree())
    w.src = w.source()
    w.ok(w.client.post(f"/v1/ftlabs/engagements/{w.eid}/sources/{w.src['id']}/file", headers=w.member_h,
                       files={"file": ("a.txt", FILE, "text/plain")}))
    job = w.train()
    w.work()
    time.sleep(8)
    w.ok(w.post(f"/engagements/{w.eid}/jobs/{job['id']}/cancel"))
    for _ in range(120):
        w.work()
        if w.detail()["jobs"][0]["status"] == "cancelled":
            break
        time.sleep(1)
    assert w.detail()["jobs"][0]["status"] == "cancelled"
