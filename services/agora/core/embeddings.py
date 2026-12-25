"""Text embeddings behind one interface, so the model can change without touching callers.

The default `HashingEmbedder` is deterministic and offline: good for tests and small servers, but it only matches
shared words. Set AGORA_EMBEDDING_MODEL to run a self-hosted model (see `embeddings_local.py`); any other
model is swapped in with `set_embedder`. Changing the model or the word rules changes every stored vector: keep
`signature()` next to a stored vector and re-embed when it differs (matching/fingerprint.py does).

Words (`tokenize`), for every script:
- plain ASCII text: runs of a-z, 0-9, "-" and "+" of two characters or more, minus a few English stop words;
- other alphabets keep their letters and vowel signs. Accents fold away in Latin and Greek ("génétique" and
  "genetique" are one word), a Greek letter next to Latin ones is spelled out ("β-catenin" is "beta-catenin"), and
  light rules take common endings off Cyrillic and Devanagari words and the article off Arabic ones;
- scripts written without spaces (Chinese, Japanese, Thai, Lao, Khmer, Burmese), and Korean, give pairs of
  neighbouring characters. Such a pair is evidence for matching, not a word to show to a person (`is_word`).
Words of different languages never match each other here: that needs a multilingual model.
"""
from __future__ import annotations

import hashlib
import itertools
import math
import re
import unicodedata
from collections.abc import Iterator
from typing import Protocol

from .config import get_settings

WORD_RULES = 2  # raise when the same text gives other words than before (1: a-z and 0-9 only)

_STOP = frozenset(
    ["a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "i", "in", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was", "we", "with", "our", "my", "using", "use", "used", "study", "studies", "research", "work", "working"]
)


def _listed(*words: str) -> frozenset[str]:
    return frozenset(" ".join(words).split())


# Function words of scripts that no ASCII text contains, as they look after folding.
_STOP_OTHER = _listed(
    # Cyrillic (Russian, Ukrainian)
    "и в во на не с со к по из за от до о об у а но для что как это при или же бы ли то та те их его ее мы я он она они "
    "мой мои моя наш наши который которые которых также изучаю изучает исследую исследование исследования исследований "
    "работа работаю работы использую с помощью та і й у з що як це від про або для ми я",
    # Arabic
    "في من على إلى الي عن مع هذا هذه التي الذي و أو ان أن كان ما لا بين كما ذلك أنا نحن دراسة بحث أبحاث أدرس أعمل",
    # Devanagari (Hindi)
    "का के की को में से है हैं और या पर यह वह ने भी एक कि जो तथा हूँ हूं मैं हम करता करती करते लिए साथ द्वारा अध्ययन शोध कार्य काम",
    # Greek
    "και το τα του της των τη την τον στο στη στην στα με για απο που ο η οι σε ως είναι μια ένα")
# Function words of languages that share the Latin alphabet with English. Only `content_words` uses them, and only
# in a stretch of text that is clearly in that language, so English text is never touched.
_STOP_LATIN = (
    _listed("le la les de des du un une et en dans sur pour par avec au aux est sont que qui je nous mon ma mes nos ses son sa leur ce",
            "cette ces ou ne pas plus entre chez etudie travaille recherche recherches etude etudes"),  # French
    _listed("el la los las de del un una y en con por para que se su sus es son como al lo mi mis nuestra nuestro entre sobre o",
            "estudio estudia trabajo investigacion investigo"),  # Spanish
    _listed("o os as de da do das dos um uma e em no na nos nas com por para que se ao sobre entre meu minha estudo pesquisa trabalho"),  # Portuguese
    _listed("il lo la gli le di del della dei delle un una e in con per che si su da al alla nel nella mi mio mia studio ricerca"),  # Italian
    _listed("der die das den dem des ein eine einer eines und in im mit von zu zur zum auf fur ist sind wir ich bei aus an als auch",
            "nicht uber mein meine unsere forschung untersuche arbeite"),  # German
    _listed("de het een en van in op met voor zijn is dat die aan bij wij ik onderzoek naar te uit"),  # Dutch
)
_STRETCH = 60  # words looked at together when deciding whether a stretch is in one of those languages

# ---- scripts ---------------------------------------------------------------------------------------------------
_MARKS = "".join(chr(c) for c in range(0x0300, 0x1F000) if unicodedata.category(chr(c)) in ("Mn", "Mc"))
_RUN = re.compile(rf"[^\W_](?:[^\W_]|[{_MARKS}\-+])*")
_HAN = "々〇㐀-䶿一-鿿豈-\ufaff\U00020000-\U000323af"
_HIRAGANA, _KATAKANA = "ぁ-ゖ", "ァ-ヺー"
_SOUTHEAST = "\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff"  # Thai, Lao, Burmese, Khmer
_HANGUL = "가-힣"
_PAIRED = re.compile(rf"[{_HAN}{_KATAKANA}{_HIRAGANA}]+|[{_SOUTHEAST}]+|[{_HANGUL}]+")
# Hiragana is mostly grammar (particles, verb endings): it ends a stretch, apart from a few research words.
_JAPANESE = re.compile(rf"がん|たんぱく|[{_HAN}{_KATAKANA}]+")
# Grammar and "I study" words: they end a stretch too, so they give no pairs of their own.
_BREAK = re.compile("[的了们]|我们|研究|使用|利用|进行|通过|基于|専門|"
                    "연구|합니다|입니다|습니다|하는|하고|에서|으로|대한|위한|통해|있는|"
                    "การ|ความ|ศึกษา|วิจัย|และ|ของ|ที่|ใน")
_ONE_HAN, _EAST = re.compile(f"[{_HAN}]"), re.compile(f"[{_HAN}{_KATAKANA}{_HIRAGANA}]")
_SYLLABLE = re.compile(rf"[^{_MARKS}][{_MARKS}]*")
_INVISIBLE = re.compile("[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060\ufe00-\ufe0f\ufeff]")
_GREEK = re.compile("[\u0370-\u03ff\u1f00-\u1fff]")
_LATIN_OR_DIGIT = re.compile("[a-z0-9]")
_GREEK_NAMES = {c: unicodedata.name(c).removeprefix("GREEK SMALL LETTER ").lower() for c in "αβγδεζηθικμνξοπρστυφχψω"} | {
    "λ": "lambda"}  # Unicode spells its name "lamda"

# ---- folding ---------------------------------------------------------------------------------------------------
# Letters that carry no separable accent, and Arabic letters commonly written in more than one way.
_LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i", "ё": "е",
                          "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ک": "ك", "ة": "ه", "ـ": None})
_ARABIC_SIGNS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_ARABIC_ARTICLE = re.compile("^(?:وال|بال|كال|فال|ال|لل)(?=.{3})")
_ARABIC_ENDING = re.compile("(?<=.{3})(?:ات|ون|ين|يه|ه)$")
_CYRILLIC_ENDING = re.compile(
    "(?<=.{3})(?:иями|ями|ами|ого|его|ому|ему|ыми|ими|иях|иям|ией|ием|ии|ия|ию|ие|ов|ев|ей|ой|ый|ий|ая|яя|ое|ее|ые|ых|их|"
    "ам|ям|ах|ях|ом|ем|ую|юю|ым|им|ою|ею|а|я|о|е|ы|и|у|ю|ь|й|і|ї|є)$")
_DEVANAGARI_ENDING = re.compile("(?<=.{2})(?:ियों|ियां|ाओं|ाएं|ों|ें|ां|ीं|ा|ी|े|ो|ि|ु|ू|ं)$")


class Embedder(Protocol):
    dim: int
    # Optional attributes. `similarity_floor: float`: the cosine of two unrelated texts (0 when absent).
    # `signature: str`: names everything the vectors depend on (`signature()` makes one up when absent).

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _bare(word: str) -> str:
    """The word without accents, on the letters where an accent is a spelling variant (Latin, Greek)."""
    out: list[str] = []
    keep = True
    for ch in unicodedata.normalize("NFD", word):
        if unicodedata.category(ch) in ("Mn", "Mc"):
            if keep:
                out.append(ch)
        else:
            keep = not (ch < "\u0250" or "\u0370" <= ch < "\u0400")
            out.append(ch)
    return unicodedata.normalize("NFC", "".join(out))


def _fold(word: str) -> str:
    """One spelling for the variants of a (lower-case, NFKC) word that is not plain ASCII."""
    if word >= "\u0590" and word[0].isdecimal():
        word = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in word)
    word = _ARABIC_SIGNS.sub("", _bare(word.casefold())).translate(_LETTERS)
    first = word[:1]
    if "\u0400" <= first < "\u0530":
        word = _CYRILLIC_ENDING.sub("", word.replace("\u0301", ""))
    elif "\u0600" <= first < "\u0700":
        word = _ARABIC_ENDING.sub("", _ARABIC_ARTICLE.sub("", word))
    elif "\u0900" <= first < "\u0980":
        word = _DEVANAGARI_ENDING.sub("", word.replace("ँ", "ं").replace("\u093c", ""))
    return word


def _spell_out(word: str) -> Iterator[str]:
    """"β-catenin" -> "beta-catenin" and "catenin", so it meets both ways of writing it in ASCII."""
    yield "".join(_GREEK_NAMES.get(c, c) for c in word)
    if "-" in word:
        yield from (part for part in word.split("-") if part and not _GREEK.search(part))


def _pairs(stretch: str) -> Iterator[tuple[str, str]]:
    """Neighbouring characters (with their vowel signs) of a stretch without spaces, two by two."""
    if len(stretch) == 1 and _ONE_HAN.match(stretch):
        yield stretch, stretch  # one character on its own between spaces or Latin text is a word
    pieces = _JAPANESE.findall(stretch) if _EAST.match(stretch) else [stretch]
    for piece in (p for s in pieces for p in _BREAK.split(s)):
        for a, b in itertools.pairwise(_SYLLABLE.findall(piece)):
            yield a + b, a + b


def _words(text: str) -> Iterator[tuple[str, str]]:
    """(word as matched, word as written in lower case), in order."""
    if text.isascii():
        text = text.lower()
    else:
        text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text)).lower().replace("\u2010", "-")
    for run in _RUN.findall(text):
        if run.isascii():
            if run not in _STOP and len(run) > 1:
                yield run, run
            continue
        at = 0
        for m in [*_PAIRED.finditer(run), None]:
            part = run[at:m.start()] if m else run[at:]
            if at or m:  # a hyphen that only joined the two scripts belongs to neither
                part = part.strip("-").lstrip("+")
            yield from _spaced(part)
            if m is None:
                break
            yield from _pairs(m.group())
            at = m.end()


def _spaced(part: str) -> Iterator[tuple[str, str]]:
    if not part:
        return
    word = part if part.isascii() else _fold(part)
    if _GREEK.search(word) and (len(word) == 1 or _LATIN_OR_DIGIT.search(word)):
        forms = list(_spell_out(word))
    else:
        forms = [word]
    for w in forms:
        if len(w) > 1 and w not in _STOP and w not in _STOP_FOLDED:
            yield w, part


_STOP_FOLDED = frozenset(_fold(w) for w in _STOP_OTHER)


def tokenize(text: str) -> list[str]:
    return [w for w, _ in _words(text)]


def surfaces(text: str) -> dict[str, str]:
    """Word as matched -> as the text spells it ("genetique" -> "génétique"), for showing a matched word."""
    return {w: s for w, s in _words(text)}


def is_word(token: str) -> bool:
    """False for the character pairs of scripts without spaces: never name one to a person as a shared word."""
    return _PAIRED.search(token) is None


def content_words(text: str) -> list[str]:
    """`tokenize` without the function words ("de", "les", "und") of a stretch written in another language than
    English. Used for vectors and keywords; short labels and questions are compared with `tokenize`."""
    toks = tokenize(text)
    out: list[str] = []
    for i in range(0, len(toks), _STRETCH):
        part = toks[i:i + _STRETCH]
        best = max(_STOP_LATIN, key=lambda stop: sum(t in stop for t in part))
        hits = [t for t in part if t in best]
        if len(set(hits)) >= 4 and len(hits) >= 0.2 * len(part):
            part = [t for t in part if t not in best]
        out += part
    return out


class HashingEmbedder:
    """Feature hashing over words and word pairs, L2-normalised. Similar wording gives similar vectors."""

    similarity_floor = 0.0  # unrelated texts share no words: cosine about 0

    def __init__(self, dim: int = 256):
        self.dim = dim

    def words(self, text: str) -> list[str]:
        return content_words(text)

    def _bucket(self, feature: str) -> tuple[int, float]:
        h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "big")
        return h % self.dim, 1.0 if (h >> 63) & 1 else -1.0

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            toks = self.words(text)
            feats = toks + [f"{a}_{b}" for a, b in itertools.pairwise(toks)]
            for f in feats:
                i, sign = self._bucket(f)
                vec[i] += sign
            norm = math.sqrt(sum(x * x for x in vec))
            out.append([x / norm for x in vec] if norm else vec)
        return out


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        settings = get_settings()
        if settings.embedding_model:
            from .embeddings_local import FastEmbedEmbedder

            _embedder = FastEmbedEmbedder(settings.embedding_model, settings.embedding_dim,
                                          cache_dir=settings.embedding_cache_dir or None)
        else:
            _embedder = HashingEmbedder(settings.embedding_dim)
    return _embedder


def set_embedder(embedder: Embedder) -> None:
    global _embedder
    _embedder = embedder


def signature() -> str:
    """What the vectors of the active embedder depend on. Vectors with different signatures must not be compared."""
    e = get_embedder()
    if (own := getattr(e, "signature", None)) is not None:
        return str(own)
    if (model := getattr(e, "model_name", None)) is not None:
        return f"{model}:{e.dim}"
    return f"{type(e).__name__}:{e.dim}:words{WORD_RULES}"


def embed_one(text: str) -> list[float]:
    """The text's vector; all zeros (cosine 0 with everything) when the text holds no word, whatever the model: a
    model gives every empty text the same vector, which would make two empty texts a perfect match."""
    e = get_embedder()
    return e.embed([text])[0] if any(True for _ in _words(text)) else [0.0] * e.dim
