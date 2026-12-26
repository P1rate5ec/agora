"""The content filter and muted words in every script, with ordinary writing next to each trick so that matching more
never means refusing more normal text."""
from __future__ import annotations

import time
import unicodedata

import pytest

from agora.modules.moderation import filter as content_filter
from agora.modules.moderation import textfold
from agora.modules.moderation.filter import check_text
from agora.modules.moderation.safety import text_is_muted


@pytest.fixture
def extra_words(tmp_path, monkeypatch):
    def use(*words: str) -> None:
        f = tmp_path / "words.txt"
        f.write_text("\n".join(words), encoding="utf-8")
        monkeypatch.setenv("AGORA_MODERATION_WORDLIST", str(f))
        content_filter.reload_wordlist()

    yield use
    monkeypatch.delenv("AGORA_MODERATION_WORDLIST", raising=False)
    content_filter.reload_wordlist()


def reasons(text: str) -> list[str]:
    return check_text(text)[1]


@pytest.mark.parametrize("text", [
    "just kill yourself", "KILL  YOURSELF!", "kill-yourself", "kill_yourself",
    "k\u0456ll y\u043eurself",  # Cyrillic i and o
    "\u043aill yourself",  # Cyrillic ka
    "kill\u200b your\u00adself",  # invisible characters inside the words
    "\uff4b\uff49\uff4c\uff4c yourself",  # full-width
    "\U0001d424\U0001d422\U0001d425\U0001d425 yourself",  # mathematical bold
    "k\u00ecll yours\u00e9lf", unicodedata.normalize("NFD", "k\u00ecll yours\u00e9lf"),
    "k1ll y0urself", "ki11 yourself",
])
def test_a_listed_phrase_is_found_however_it_is_spelled(text):
    assert "wordlist:kill yourself" in reasons(text)


@pytest.mark.parametrize("text", [
    "The skill yourself-paced course helps.",  # inside another word
    "We should let it go. Die Katze schl\u00e4ft.",  # two sentences
    "Dr. K. Y. S. Lee and k.y.s. are initials.",
    "k\u00fds a kys\u00fd kysel\u00fd",  # accents count for a single word
    "\u041a\u0443\u0441\u043e\u043a \u0441\u044b\u0440\u0430, \u043a\u0443\u0441 \u0445\u043b\u0435\u0431\u0430.",
    "\u0391\u03c5\u03c4\u03cc \u03b5\u03af\u03bd\u03b1\u03b9 \u03ad\u03bd\u03b1 \u03ba\u03b5\u03af\u03bc\u03b5\u03bd\u03bf \u03b3\u03b9\u03b1 \u03c4\u03b7 \u03c6\u03c5\u03c3\u03b9\u03ba\u03ae.",
    "\u0627\u0644\u0633\u0644\u0627\u0645 \u0639\u0644\u064a\u0643\u0645\u060c \u0623\u0628\u062d\u062b \u0639\u0646 \u0634\u0631\u064a\u0643 \u0641\u064a \u0627\u0644\u0628\u062d\u062b.",
    "\u6211\u5728\u7814\u7a76\u91cf\u5b50\u8ba1\u7b97\uff0c\u6b22\u8fce\u8ba8\u8bba\u3002", "\u54c8" * 40, "5" * 9,
    "\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35\u0e04\u0e23\u0e31\u0e1a \u0e1c\u0e21\u0e2a\u0e19\u0e43\u0e08\u0e1f\u0e34\u0e2a\u0e34\u0e01\u0e2a\u0e4c",
    "\u0928\u092e\u0938\u094d\u0924\u0947, \u092e\u0948\u0902 \u092d\u094c\u0924\u093f\u0915\u0940 \u092a\u0922\u093c\u0924\u093e \u0939\u0942\u0901\u0964",
    "The \u03b2-blocker lowered \u03b1SMA by 10\u207b\u00b2\u00b3 at 5 \u03bcM (\u00bd dose).",
    "Le signal est signal\u00e9 par \u00c9lodie, \u00e9crivez \u00e0 elodie@example.org",
    "\u5fae\u4fe1\u516c\u4f17\u53f7\u7684\u7814\u7a76\uff0c\u8bf7\u8054\u7cfb li@example.org",
    "\u042f \u043e\u0442\u043f\u0440\u0430\u0432\u0438\u043b \u0442\u0435\u043b\u0435\u0433\u0440\u0430\u043c\u043c\u0443 1912 \u0433\u043e\u0434\u0430, \u043f\u0438\u0448\u0438\u0442\u0435 ivan@example.org",
    "Thanks @Andr\u00e9a, write to me at lab@example.org",
])
def test_ordinary_writing_passes(text):
    assert reasons(text) == []


def test_a_word_in_lookalike_letters_is_read_as_latin_only_where_that_is_the_only_reading(extra_words):
    extra_words("cop")
    cyrillic = "\u0441\u043e\u0440"  # a real Russian word ("litter") that looks like "cop"
    assert reasons(f"you {cyrillic}") == ["wordlist:cop"]
    assert reasons(f"\u0423\u0431\u0435\u0440\u0438\u0442\u0435 {cyrillic} \u0441\u043e \u0441\u0442\u043e\u043b\u0430") == []


def test_entries_in_other_scripts_match_as_words(extra_words):
    extra_words("\u53bb\u6b7b", "\u0443\u0431\u0435\u0439 \u0441\u0435\u0431\u044f", "\u0915\u0932", "va te pendre", "\ubc14\ubcf4")
    assert reasons("\u4f60\u53bb\u6b7b\u5427") == ["wordlist:\u53bb\u6b7b"]
    assert reasons("\u0423\u0411\u0415\u0419 \u0421\u0415\u0411\u042f") == ["wordlist:\u0443\u0431\u0435\u0439 \u0441\u0435\u0431\u044f"]
    assert reasons("V\u00e0 te p\u00e9ndre !") == ["wordlist:va te pendre"]
    assert reasons("\ubc14\ubcf4\uc57c") == ["wordlist:\ubc14\ubcf4"]
    assert reasons("\u0915\u0932\u093e") == []  # "art" is not "yesterday": the vowel sign belongs to the word


def test_repetition_and_links_in_scripts_without_spaces():
    phrase = "\u4e70\u4e70\u4e70\u5feb\u6765\u8d2d\u7269"
    assert reasons(phrase * 12) == ["spam:repeated_text"]
    assert reasons(phrase * 3) == []
    assert reasons("\u770b https://a.example/x\u3002 \u518d\u770b https://a.example/x") == ["spam:repeated_links"]


def test_moving_a_member_to_a_messenger_in_other_scripts():
    assert reasons("\u041f\u0438\u0448\u0438 \u0432 \u0442\u0435\u043b\u0435\u0433\u0440\u0430\u043c, ivan@example.org") == ["contact_harvesting"]
    assert reasons("\u52a0\u6211\u5fae\u4fe1 li@example.org") == ["contact_harvesting"]
    assert reasons("add me on t\u0435legram ann@example.org") == ["contact_harvesting"]
    assert reasons("\u042f \u0447\u0438\u0442\u0430\u044e \u0442\u0435\u043b\u0435\u0433\u0440\u0430\u043c") == []  # the name alone is fine


def test_muted_words_in_every_script():
    composed, split = "r\u00e9sum\u00e9", unicodedata.normalize("NFD", "R\u00c9SUM\u00c9")
    assert text_is_muted([composed], f"my {split} is here") and not text_is_muted(["resume"], f"my {composed}")
    assert text_is_muted(["\u732b"], "\u6628\u65e5\u732b\u304c\u6765\u305f") and text_is_muted(["stra\u00dfe"], "STRASSE")
    assert not text_is_muted(["\u30a2\u30a4"], "\u30a2\u30a4\u30b9\u3092\u98df\u3079\u308b")  # part of another katakana word
    assert not text_is_muted(["art"], "party") and text_is_muted(["\U0001f642"], "hi\U0001f642")
    assert not text_is_muted(["", " "], "anything") and not text_is_muted([], "x")
    # A muted word is the member's own list: no look-alike reading there, so nothing unexpected disappears.
    assert not text_is_muted(["cop"], "\u0441\u043e\u0440")


def test_muted_word_is_stored_visibly(db, make_user):
    from agora.modules.moderation import safety

    u = make_user()
    row = safety.add_muted_word(db, u.id, "  Spoi\u200bler   Alert ")
    assert row.phrase == "spoiler alert"


def test_long_hostile_texts_stay_fast():
    for text in ("a\u0301" * 10000, "\u54c8\u54c9" * 10000, "k1ll " * 4000, "\u0441\u043e\u0440 " * 5000, "\u200b" * 20000, "." * 20000):
        started = time.perf_counter()
        check_text(text)
        assert time.perf_counter() - started < 3


def test_the_letter_tables_are_well_formed():
    assert all(len(k) == 1 and v.isascii() and v.isalpha() for k, v in textfold._LOOKALIKE.items())
