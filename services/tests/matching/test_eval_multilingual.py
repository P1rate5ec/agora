"""Related against unrelated short profiles in nine languages (evaluation/multilingual.py; invented profiles)."""
import pytest

from agora.core import embeddings
from agora.modules.matching.evaluation import multilingual
from agora.modules.matching.evaluation.multilingual_data import PROFILES


@pytest.fixture(autouse=True)
def _word_embedder(monkeypatch):
    monkeypatch.setattr(embeddings, "_embedder", embeddings.HashingEmbedder(256))


@pytest.mark.parametrize("language", PROFILES)
def test_related_people_stand_out_in_every_language(language):
    now = multilingual.score_language(PROFILES[language], multilingual.embed_now)
    before = multilingual.score_language(PROFILES[language], multilingual.embed_ascii)
    assert now["auc"] >= 0.95 and now["first"] >= 0.9
    assert now["unrelated"] < 0.1 and now["unrelated_max"] < 0.35  # unrelated people never look like a match
    assert now["auc"] >= before["auc"]


def test_the_cli_prints_a_table(capsys):
    from agora.modules.matching.evaluation.__main__ import main

    assert main(["multilingual"]) == 0
    out = capsys.readouterr().out
    assert all(f"| {language} | now |" in out for language in PROFILES)
