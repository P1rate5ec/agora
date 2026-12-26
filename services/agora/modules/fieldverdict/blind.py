"""Keep match-ups blind: a model that introduces itself ("As Claude, made by ...") would give itself away.

Names are hidden only in sentences where the answer talks about itself, so "Claude Shannon" or "alpha helix" in an
ordinary sentence stays readable. Style can still hint at a model; no filter can remove that (see README)."""
from __future__ import annotations

import re
from collections.abc import Iterable

HIDDEN = "[name hidden]"
KNOWN = ("Claude", "Anthropic", "ChatGPT", "GPT", "OpenAI", "Gemini", "Bard", "Google DeepMind", "DeepMind", "Google",
         "Llama", "Meta AI", "Mistral", "Mistral AI", "Mixtral", "DeepSeek", "Qwen", "Alibaba Cloud", "Alibaba", "Grok",
         "xAI", "Cohere", "Command R", "Copilot", "Microsoft", "Kimi", "Moonshot AI", "Gemma", "Nemotron", "NVIDIA",
         "Zhipu", "Baidu", "Doubao", "Perplexity", "Amazon Nova")
_SELF = re.compile(r"\b(?:I am|I['\u2019]m|I was|call me|my (?:name|maker|developers?|creators?|training)|as an? (?:AI|language model|"
                   r"assistant)|language model|AI assistant|AI model|chatbot|trained by|developed by|created by|made by|"
                   r"built by|powered by|knowledge cutoff)\b", re.IGNORECASE)
_SENTENCE = re.compile(r"[^\n]*?(?:[.!?](?=\s|$)|\n|$)")


def _pattern(names: Iterable[str]) -> re.Pattern[str]:
    parts = sorted({n.strip() for n in (*names, *KNOWN) if len(n.strip()) > 1}, key=len, reverse=True)
    body = "|".join(re.escape(p) for p in parts)
    # with a trailing version: "GPT-4o", "Claude 3.5 Sonnet", "Llama-3-70B"
    return re.compile(rf"(?<!\w)(?:{body})(?:[\s-]?v?\d[\w.-]*(?:\s(?:Opus|Sonnet|Haiku|Pro|Flash|Turbo|Mini|Ultra|Large))?|"
                      rf"\s(?:Opus|Sonnet|Haiku|Pro|Flash|Ultra))?(?!\w)", re.IGNORECASE)


def hide_names(text: str, names: Iterable[str] = ()) -> str:
    """`names`: the labels, makers and technical names of the models taking part."""
    pat = _pattern(names)

    def one(sentence: str) -> str:
        bare = pat.sub("", sentence)
        signature = bare != sentence and not re.search(r"\w{2,}", bare)  # a line that is nothing but a name
        opening = re.match(r"\s*as\s+$", sentence[: m.start()], re.IGNORECASE) if (m := pat.search(sentence)) else None
        return pat.sub(HIDDEN, sentence) if signature or opening or _SELF.search(sentence) else sentence

    return "".join(one(m.group(0)) for m in _SENTENCE.finditer(text))
