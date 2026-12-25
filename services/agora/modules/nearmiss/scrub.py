"""Remove identifying things from a near-miss before anyone outside the team can see it.

Conservative on purpose: over-redact rather than leak. It cannot recognise every name or every secret, so the member
sees exactly what will be shared, can hide more words, and has to confirm that text (service.preview)."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_TLDS = (r"com|org|net|edu|gov|mil|int|io|ai|co|dev|app|internal|local|lan|corp|intra|cloud|info|biz|xyz|me|tech|science|"
         r"uk|us|de|ca|fr|jp|cn|au|ch|nl|se|no|fi|dk|es|it|be|at|in|br|kr|sg|hk|nz|za|il|ie|pl|pt|ru|eu")
_SECRET_WORD = r"(?:password|passwd|pwd|passphrase|secret|token|api[_ -]?key|access[_ -]?key|private[_ -]?key|credentials?|cookie)"
_P = re.IGNORECASE
_DIR = r"[^\\/:*?\"'<>|\r\n]{1,60}"

# (kind, pattern, replacement), applied in this order: the most specific first. A pattern that opens with a long run starts
# only where the run starts (the look-behind); trying it again from every character took seconds on hostile text.
_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("key", re.compile(r"-----BEGIN [A-Z0-9 ]*KEY-----.*?(?:-----END [A-Z0-9 ]*KEY-----|\Z)", re.DOTALL), "[key]"),
    ("url", re.compile(r"\b[a-z][a-z0-9+.-]{1,20}://[^\s\"'<>]+|\b(?:mailto|jdbc):[^\s\"'<>]+|\bwww\.[^\s\"'<>]+", _P),
     "[url]"),
    ("email", re.compile(r"(?<![\w.+%-])[\w.+%-]+\s?@\s?[\w-]+(?:\.[\w-]+)+"), "[email]"),
    ("email", re.compile(r"(?<![\w@/])[\w.+%-]+@[A-Za-z][\w-]+"), "[email]"),  # kofi@corp: a host without a dot
    ("email", re.compile(r"(?<![\w.+-])[\w.+-]+\s*[\[(]\s*at\s*[\])]\s*[\w-]+(?:\s*(?:\.|[\[(]\s*dot\s*[\])])\s*[\w-]+)+", _P),
     "[email]"),
    ("email", re.compile(rf"(?<![\w.+-])[\w.+-]+ at [\w-]+(?: dot [\w-]+)* dot (?:{_TLDS})\b", _P), "[email]"),
    ("key", re.compile(r"\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]*"), "[key]"),
    ("key", re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|proj|ant)?[-_]?[A-Za-z0-9_-]{8,}|\b(?:xox[abprs]|ghp|gho|ghu|ghs|"
                       r"github_pat|glpat|hf|npm)[-_][A-Za-z0-9_-]{8,}|\b(?:AKIA|ASIA)[A-Z0-9]{12,}|\bAIza[\w-]{20,}|"
                       r"\bSG\.[\w-]{10,}\.[\w-]{10,}|\bya29\.[\w-]{10,}"), "[key]"),
    ("key", re.compile(r"\b(bearer|basic)\s+(?!\[)[A-Za-z0-9._~+/=-]{8,}", _P), r"\1 [key]"),
    ("key", re.compile(rf"(?<![A-Za-z0-9_-])([A-Za-z0-9_-]*{_SECRET_WORD}[A-Za-z0-9_-]*[\"']?\s*(?:[:=]|=>)\s*[\"']?)(?!\[)[^\s\"',;]{{3,}}",
                       _P), r"\1[key]"),
    ("key", re.compile(rf"\b({_SECRET_WORD}\s+(?:is|was|of)\s+[\"']?)(?!\[)(?=[^\s\"']*[\d!@#$%^&*_-])[^\s\"',;]{{4,}}",
                       _P), r"\1[key]"),
    ("id", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", _P), "[id]"),
    ("id", re.compile(r"\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b"), "[id]"),  # ORCID
    ("id", re.compile(r"\b10\.\d{4,9}/[^\s\"'<>]+"), "[id]"),  # DOI: points at one paper
    ("id", re.compile(r"\b(?:arxiv:\s*)?\d{4}\.\d{4,5}(?:v\d+)?\b", _P), "[id]"),
    ("id", re.compile(r"\b[0-9a-f]{16,}\b", _P), "[id]"),
    ("id", re.compile(r"\b[A-Za-z]{1,8}[_-](?=[A-Za-z]*\d)[A-Za-z0-9]{8,}\b"), "[id]"),
    ("ip", re.compile(r"\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", _P), "[ip]"),
    ("ip", re.compile(r"(?<![\w:])(?:[0-9a-f]{1,4}:){2,7}(?::?[0-9a-f]{1,4}){1,6}(?![\w:])|(?<![\w:])(?:[0-9a-f]{1,4}:)*:"
                      r":(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4})*)?(?![\w:])", _P), "[ip]"),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b"), "[ip]"),
    # folder names may hold spaces; a file name with spaces is recognised by its ending
    ("path", re.compile(rf"(?:(?<!\w)[A-Za-z]:[\\/]|\\\\[\w.$-]+\\)(?:{_DIR}[\\/]+)*(?:{_DIR}\.[A-Za-z0-9]{{1,5}}\b|[^\s\"'<>|\\/]*)"),
     "[path]"),
    ("path", re.compile(rf"(?<![\w\]/.])(?:~|/(?:home|Users|Volumes|mnt|media))/(?:{_DIR}/+)+[^\s\"'<>|/]*"), "[path]"),
    ("path", re.compile(r"(?<![\w\]/.])(?:~|\.{1,2})?/(?:[\w.@+-]+/)+[\w.@+-]*|(?<![\w\]/.])~/[\w.@+-]+|"
                        r"(?<![\w\]/.])/(?:home|Users|etc|var|srv|opt|tmp|mnt|data|root|usr|private)\b[\w./@+-]*"), "[path]"),
    ("path", re.compile(r"(?<![\w\]/.])(?:[\w.@+-]+/){2,}[\w.@+-]+|(?<![\w\]/.])[\w.@+-]+/[\w@+-]+\.[A-Za-z0-9]{1,6}\b"),
     "[path]"),
    ("domain", re.compile(rf"(?<![a-z0-9]\.)(?<![a-z0-9-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:{_TLDS})\b(?![\w.-]*\()", _P), "[domain]"),
    ("handle", re.compile(r"(?<![\w.\]])@[A-Za-z][\w.-]{1,38}"), "[handle]"),
    ("key", re.compile(r"(?<![\w\[])(?=[A-Za-z0-9+/_=-]*\d)(?=[A-Za-z0-9+/_=-]*[A-Za-z])[A-Za-z0-9+/_=-]{20,}"), "[key]"),
    ("key", re.compile(r"(?<![\w\[])[A-Za-z0-9+/_=-]{40,}"), "[key]"),
    ("phone", re.compile(r"(?<![\w.])\+?\(?\d[\d\s().-]{6,}\d(?![\w])"), "[number]"),
    ("number", re.compile(r"(?<![\w.])\d{7,}(?![\w])"), "[number]"),
    ("name", re.compile(r"\b(?:Dr|Prof|Professor|Mr|Mrs|Ms|Mx)\.?\s+[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+)?"), "[name]"),
]

_COMMON = frozenset(["The", "This", "That", "These", "Those", "When", "Then", "After", "Before", "Because", "While", "Agent", "Assistant", "User", "Model", "Tool", "Python", "JavaScript", "TypeScript", "SQL", "Git", "GitHub", "Linux", "Windows", "Mac", "Docker", "It", "He", "She", "They", "We", "You", "I", "A", "An", "And", "Or", "But", "If", "So", "In", "On", "At", "To", "For", "Of", "With", "From", "As", "Is", "Was", "Are", "Were", "Be", "Not", "No", "Yes", "It's", "Do", "Did", "Does", "Never", "Always", "Please", "Should", "Must", "Can", "Could", "Would", "Will", "May", "Error", "Warning", "Test", "Prompt", "Answer", "Data", "File", "Code", "Run", "Also", "Only", "Instead", "Summarise", "Summarize", "Delete", "Send"])


# Everyday words that often open a sentence. Skipped only there: in the middle of one, a capital is worth a second look.
_OPENERS = frozenset(["about", "above", "accept", "access", "account", "add", "adding", "additionally", "again", "against", "agents", "all", "allow", "almost", "already", "although", "among", "analyse", "analyze", "another", "any", "anyone", "anything", "append", "apparently", "apply", "archive", "around", "ask", "asked", "asking", "assume", "at", "automatically", "avoid", "back", "based", "both", "bring", "build", "but", "by", "call", "called", "calling", "cancel", "change", "changed", "changes", "check", "checking", "choose", "clean", "clear", "click", "close", "collect", "combine", "compare", "complete", "compute", "confirm", "connect", "consider", "continue", "convert", "copy", "correct", "count", "create", "created", "creating", "current", "currently", "cut", "dataset", "date", "day", "debug", "default", "deleted", "deleting", "deploy", "describe", "despite", "details", "directory", "document", "download", "draft", "drop", "dropped", "during", "each", "earlier", "edit", "either", "email", "empty", "end", "ensure", "entire", "even", "eventually", "every", "everyone", "everything", "example", "except", "execute", "expected", "explain", "export", "extract", "failed", "fetch", "few", "files", "filter", "finally", "find", "finish", "first", "fix", "follow", "following", "force", "format", "found", "generate", "get", "give", "given", "go", "good", "group", "had", "half", "has", "have", "having", "here", "hidden", "how", "however", "human", "ignore", "immediately", "import", "in", "include", "incorrect", "increase", "initial", "input", "insert", "install", "into", "its", "just", "keep", "kept", "last", "later", "leave", "less", "let", "like", "limit", "list", "load", "local", "log", "logs", "look", "looking", "made", "main", "maintain", "make", "making", "many", "mark", "match", "maybe", "means", "merge", "message", "messages", "might", "missing", "modify", "more", "most", "move", "much", "multiple", "my", "name", "near", "need", "needs", "new", "next", "nobody", "none", "normally", "note", "nothing", "notice", "now", "number", "occasionally", "off", "often", "old", "once", "one", "open", "opened", "or", "original", "other", "others", "otherwise", "our", "output", "over", "overwrite", "part", "paste", "per", "perhaps", "permission", "pick", "plan", "plot", "post", "prepare", "press", "previous", "print", "prior", "probably", "proceed", "process", "produce", "provide", "publish", "pull", "push", "put", "query", "quickly", "quote", "raise", "ran", "rather", "raw", "read", "reading", "really", "recent", "record", "records", "reduce", "refuse", "regardless", "release", "remember", "remove", "removed", "rename", "repeat", "replace", "reply", "report", "request", "rerun", "reset", "respond", "restart", "restore", "result", "results", "return", "review", "rewrite", "rows", "running", "same", "samples", "save", "saw", "say", "script", "search", "second", "see", "select", "sending", "sent", "set", "several", "share", "show", "similarly", "simply", "since", "skip", "some", "someone", "something", "sometimes", "soon", "sort", "split", "start", "started", "still", "stop", "store", "submit", "such", "suddenly", "suppose", "sync", "system", "table", "take", "tell", "temporary", "tests", "than", "that's", "their", "them", "there", "therefore", "they're", "third", "though", "three", "through", "throughout", "thus", "time", "tools", "translate", "trim", "try", "trying", "turn", "two", "type", "under", "undo", "unexpectedly", "unless", "unlike", "until", "up", "update", "updated", "upload", "use", "used", "users", "using", "usually", "values", "verify", "version", "very", "via", "view", "wait", "want", "watch", "what", "what's", "whatever", "where", "whereas", "wherever", "whether", "which", "whichever", "who", "whoever", "whole", "whose", "why", "within", "without", "work", "working", "write", "writing", "wrong", "wrote", "yet", "your"])
_SENTENCE = re.compile(r"(?:\A|[.!?:;\n]|\n\s*[-*\u2022])[\s\"'(]*\Z")


def clean(text: str) -> str:
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


# scripts written without spaces between words, or that glue particles to a name
_UNSPACED = r"\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"


def name_forms(full: str) -> list[str]:
    """A person's name and the ways it is usually cut or joined: "Yan Li" -> Yan Li, Yan, Li."""
    parts = [p for p in re.split(r"[\s().,\u00b7\u30fb]+", clean(full)) if p]
    forms = [full, *(p for p in parts if len(p) > 1)]
    if len(parts) > 1 and all(re.fullmatch(rf"[{_UNSPACED}]+", p) for p in parts):
        forms += ["".join(parts), "".join(reversed(parts))]
    return forms


def _name_pattern(name: str) -> re.Pattern[str] | None:
    """How to find a name. Whole words in spaced scripts ("_" and digits are not letters: li_data); anywhere in the
    others. A two-letter name must be capitalised as written, or every "an" and "li" would go."""
    if len(name) < 2:
        return re.compile(re.escape(name)) if re.fullmatch(rf"[{_UNSPACED}]", name) else None
    body = r"\s+".join(re.escape(w) for w in name.split())
    if re.search(rf"[{_UNSPACED}]", name):
        return re.compile(body, _P)
    if len(name) == 2 and name.isascii():
        body = f"(?:{re.escape(name[0].upper() + name[1])}|{re.escape(name.upper())})"
        return re.compile(rf"(?<!\[)(?<![^\W\d_]){body}(?![^\W\d_])(?!\])")
    return re.compile(rf"(?<!\[)(?<![^\W\d_]){body}(?![^\W\d_])(?!\])", _P)


def scrub(text: str, names: Iterable[str] = ()) -> tuple[str, dict[str, int]]:
    """(safe text, {kind: how many were removed}). `names` are words the caller knows identify the team."""
    text = clean(text)
    counts: dict[str, int] = {}
    for kind, pat, repl in _PATTERNS:
        text, n = pat.subn(repl, text)
        if n:
            counts[kind] = counts.get(kind, 0) + n
    for name in sorted({clean(n).strip() for n in names}, key=lambda n: (-len(n), n)):
        pat = _name_pattern(name)
        if pat is None:
            continue
        text, n = pat.subn("[name]", text)
        if n:
            counts["name"] = counts.get("name", 0) + n
    return text, counts


def look_again(text: str) -> list[str]:
    """Words the scrubber kept that may still identify someone, for the member to check: capitalised words that are not
    everyday ones, names of files, and longer numbers. A word that opens a sentence is left out only when it is a
    known everyday word, or stands elsewhere in the text in small letters: a name can open a sentence too."""
    text = re.sub(r"\[\w+\]", " ", text)
    small = {w for w in re.findall(r"\b[^\W\d_][\w'-]+\b", text) if w.islower()}
    found = []
    for m in re.finditer(r"\b[^\W\d_][\w-]+\b", text):
        w = m.group()
        everyday = w[1:].islower() and (w.lower() in _OPENERS or w.lower() in small)
        if w[0].isupper() and not (everyday and _SENTENCE.search(text[max(0, m.start() - 12):m.start()])):
            found.append(w)
    found += re.findall(r"\b[\w-]+\.[a-z]{2,5}\b|\b\d{5,}\b", text)
    return list(dict.fromkeys(w for w in found if w not in _COMMON))[:20]
