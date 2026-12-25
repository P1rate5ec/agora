"""The word rules behind matching: unchanged on ASCII text, and every script keeps its words."""
from __future__ import annotations

import random
import re
import string

import pytest

from agora.core import embeddings
from agora.core.db import cosine
from agora.core.embeddings import HashingEmbedder, content_words, embed_one, is_word, surfaces, tokenize

ENGLISH = [
    "Biophysicist imaging polymer dynamics in living cells with light-sheet microscopy; CO2, p53, C++ and x-ray data.",
    "We don't use RNA-seq- here_there: 3.5 mM NaCl, beta-catenin/TCF4, IL-2+ T cells & 10-fold (n=24).",
    "The study of van der Waals forces in the Rio de la Plata, a la carte, per se and vice versa.",
]


def _ascii_rules(text: str) -> list[str]:
    """How words were cut before other scripts were covered: the reference for ASCII text."""
    return [t for t in re.findall(r"[a-z0-9][a-z0-9\-\+]*", text.lower()) if t not in embeddings._STOP and len(t) > 1]


@pytest.mark.parametrize("text", ENGLISH)
def test_english_gives_the_same_words_and_vectors_as_before(text):
    assert tokenize(text) == _ascii_rules(text) == content_words(text)


def test_any_ascii_text_gives_the_same_words_as_before():
    rng = random.Random(5)
    for _ in range(3000):
        text = "".join(rng.choice(string.printable) for _ in range(rng.randint(0, 60)))
        assert tokenize(text) == _ascii_rules(text)


@pytest.mark.parametrize(("one", "other"), [
    ("génétique", "genetique"),
    ("génétique", "ge\u0301ne\u0301tique"),  # accents typed as characters of their own
    ("Straße", "STRASSE"),
    ("Øresund", "oresund"),
    ("CO₂", "CO2"),
    ("β-catenin", "beta-catenin"),
    ("λ phage", "lambda phage"),
    ("light‑sheet", "light-sheet"),  # non-breaking hyphen
    ("ｐ５３", "p53"),
    ("генетика", "ГЕНЕТИКИ"),
    ("ёж", "еж"),
    ("الجينوم", "جينوم"),
    ("كِتَاب", "كتاب"),
    ("कोशिका", "कोशिकाओं"),
    ("२०२६", "2026"),
])
def test_ways_of_writing_one_word_meet(one, other):
    assert set(tokenize(one)) & set(tokenize(other)) == set(tokenize(other)) != set()


def test_accents_and_vowel_signs_do_not_cut_words():
    assert tokenize("génétique naïve") == ["genetique", "naive"]
    assert tokenize("जीनोम") == ["जीनोम"]
    assert tokenize("p53 IL-2 TNF-α NF-κB ΔF508") == ["p53", "il-2", "tnf-alpha", "tnf", "nf-kappab", "nf", "deltaf508"]
    assert "catenin" in tokenize("β-catenin")  # as before


def test_scripts_without_spaces_give_character_pairs():
    assert tokenize("遗传学") == ["遗传", "传学"]
    assert tokenize("p53蛋白") == ["p53", "蛋白"]
    assert tokenize("乳がん細胞の遺伝子") == ["がん", "細胞", "遺伝", "伝子"]
    assert tokenize("유전자를") == ["유전", "전자", "자를"]
    assert tokenize("癌") == ["癌"]
    # Thai, Lao and Khmer: a vowel or tone sign stays with its letter
    for text in ("พันธุกรรม", "ພັນທຸກໍາ", "សេនេទិច"):
        assert tokenize(text) and all(len(embeddings._SYLLABLE.findall(t)) == 2 for t in tokenize(text))
    assert not is_word("遗传") and not is_word("유전") and is_word("genetique") and is_word("генетик")


def test_a_matched_word_is_shown_as_it_was_written():
    assert surfaces("Génétique et CO₂ : β-catenin")["genetique"] == "génétique"
    assert surfaces("β-catenin")["beta-catenin"] == "β-catenin"
    assert surfaces("Генетика")["генетик"] == "генетика"


def test_function_words_of_other_latin_languages_are_left_out_of_vectors_only():
    text = "Je travaille sur la génétique des plantes et les sols de la forêt"
    assert content_words(text) == ["genetique", "plantes", "sols", "foret"]
    assert "la" in tokenize(text)


@pytest.mark.parametrize("text", ["", "   ", "!!! ...", "🙂🙂", "the of and", "\u200b\u0301"])
def test_text_without_words_is_like_nothing_whatever_the_model(text):
    class Model:  # a model gives a vector for any text, also for an empty one
        dim = 4

        def embed(self, texts):
            return [[1.0, 0.0, 0.0, 0.0] for _ in texts]

    before = embeddings._embedder
    try:
        for e in (HashingEmbedder(4), Model()):
            embeddings.set_embedder(e)
            assert embed_one(text) == [0.0] * 4
            assert cosine(embed_one(text), embed_one(text)) == 0.0
    finally:
        embeddings._embedder = before


def test_signature_names_the_model_and_the_word_rules(monkeypatch):
    monkeypatch.setattr(embeddings, "_embedder", HashingEmbedder(8))
    first = embeddings.signature()
    monkeypatch.setattr(embeddings, "_embedder", HashingEmbedder(16))
    assert embeddings.signature() != first
    monkeypatch.setattr(embeddings, "WORD_RULES", embeddings.WORD_RULES + 1)
    monkeypatch.setattr(embeddings, "_embedder", HashingEmbedder(8))
    assert embeddings.signature() != first
