"""The look of every e-mail Agora sends: turns the plain text of a message into its HTML version.

The plain text stays the message (it is what is tested, queued and shown by text-only programs); this only dresses it,
so the two parts can never say different things. The senders (notifications, support, waitlist) call `add_html`.

The few conventions of our texts:
    Label: https://...        alone on a line, to our own site: a button (the first one) or a link
    Heading / -------         a line with a line of dashes under it: a small heading
    - Something               a list item; indented lines under it are its detail, an indented address its link
    -- (dash dash space)      the footer starts

Everything is escaped, and only addresses of Agora itself become links: a message never links to a place somebody else
chose. No images, scripts, fonts or trackers are loaded. Colours are the Agora Dusk tokens (infra/branding/tokens.json),
light by default and dark where the mail program asks for it."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from email.message import EmailMessage
from html import escape

FONT = "'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
LIGHT = {"bg": "#faf7fd", "surface": "#ffffff", "border": "#ddd2ee", "text": "#1f1730", "muted": "#5f5475",
         "primary": "#6b3fc6", "onPrimary": "#ffffff"}
DARK = {"bg": "#15111e", "surface": "#1d1729", "border": "#3d3352", "text": "#ebe4f7", "muted": "#bdb2d6",
        "primary": "#bb9af7", "onPrimary": "#1a1326"}
FOOTER = "\n-- \n"
_URL = re.compile(r"https?://[^\s<>\"']+")
_LABELLED = re.compile(r"^(?P<label>[^\n]{1,160}?)\s?: (?P<url>https?://\S+)$")
_DASHES = re.compile(r"^-{3,}$")


def _own_sites() -> tuple[str, ...]:
    from agora.core.config import get_settings
    from agora.core.meetings import web_url

    return tuple(dict.fromkeys(u.rstrip("/") for u in (web_url(), get_settings().public_base_url) if u))


@dataclass
class _Page:
    sites: tuple[str, ...]
    out: list[str] = field(default_factory=list)
    button_done: bool = False

    def own(self, url: str) -> bool:
        return any(url == s or url.startswith((s + "/", s + "?", s + "#")) for s in self.sites)

    def inline(self, text: str) -> str:
        """Escaped text in which our own addresses are links."""
        parts, last = [], 0
        for m in _URL.finditer(text):
            url = m.group().rstrip(".,;:!?)")
            if self.own(url):
                parts += [escape(text[last:m.start()]), self.link(url, url)]
                last = m.start() + len(url)
        return "".join([*parts, escape(text[last:])])

    def link(self, url: str, label: str, css: str = "") -> str:
        return (f'<a class="a" href="{escape(url, quote=True)}" style="color:{LIGHT["primary"]};text-decoration:underline;'
                f'word-break:break-word;{css}">{escape(label)}</a>')

    def button(self, url: str, label: str) -> str:
        return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 20px"><tr>'
                f'<td class="btn" bgcolor="{LIGHT["primary"]}" style="border-radius:10px;background:{LIGHT["primary"]}">'
                f'<a class="btn-a" href="{escape(url, quote=True)}" style="display:inline-block;padding:12px 22px;'
                f'font:600 15px/20px {FONT};color:{LIGHT["onPrimary"]};text-decoration:none">{escape(label)}</a>'
                f'</td></tr></table>')

    # ---- blocks ----

    def item(self, first: str, more: list[str]) -> None:
        url = next((m for m in more if _URL.fullmatch(m) and self.own(m)), None)
        named = _LABELLED.match(first)
        if named and url is None and self.own(named["url"]):  # "- 3 reports wait: https://..."
            first, url = named["label"], named["url"]
        title = self.link(url, first, "font-weight:600;") if url else f"<span>{self.inline(first)}</span>"
        detail = "".join(f'<div class="m" style="color:{LIGHT["muted"]};font-size:13px;line-height:20px">{self.inline(m)}</div>'
                         for m in more if m != url)
        self.out.append(f'<div class="li" style="padding:10px 0;border-top:1px solid {LIGHT["border"]};'
                        f'word-break:break-word">{title}{detail}</div>')

    def paragraph(self, lines: list[str]) -> None:
        if lines:
            self.out.append(f'<p style="margin:0 0 16px;word-break:break-word">{"<br>".join(map(self.inline, lines))}</p>')

    def heading(self, text: str) -> None:
        self.out.append(f'<h2 class="m" style="margin:20px 0 6px;font:600 13px/20px {FONT};color:{LIGHT["muted"]}">'
                        f'{escape(text)}</h2>')

    def action(self, label: str, url: str) -> None:
        if not self.button_done:
            self.button_done = True
            self.out.append(self.button(url, label))
        else:
            self.out.append(f'<p style="margin:0 0 16px">{self.link(url, label)}</p>')

    def body(self, text: str) -> None:
        lines = text.strip("\n").split("\n")
        waiting: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i].rstrip()
            following = lines[i + 1].rstrip() if i + 1 < len(lines) else ""
            named = _LABELLED.match(line)
            if line and _DASHES.match(following):
                self.paragraph(waiting)
                waiting = []
                self.heading(line)
                i += 1
            elif line.startswith("- "):
                self.paragraph(waiting)
                waiting, more = [], []
                while i + 1 < len(lines) and lines[i + 1].startswith("  ") and lines[i + 1].strip():
                    i += 1
                    more.append(lines[i].strip())
                self.item(line[2:].strip(), more)
            elif named and self.own(named["url"]):
                self.paragraph(waiting)
                waiting = []
                self.action(named["label"], named["url"])
            elif not line:
                self.paragraph(waiting)
                waiting = []
            else:
                waiting.append(line)
            i += 1
        self.paragraph(waiting)

    def footer(self, text: str) -> str:
        rows = []
        for line in (x.strip() for x in text.strip("\n").split("\n")):
            named = _LABELLED.match(line)
            if named and self.own(named["url"]):
                rows.append(self.link(named["url"], named["label"], f'color:{LIGHT["muted"]};'))
            elif line:
                rows.append(self.inline(line))
        return "".join(f'<p style="margin:0 0 8px">{r}</p>' for r in rows)


def _css() -> str:
    dark = {".bg": f"background:{DARK['bg']}", ".card": f"background:{DARK['surface']};border-color:{DARK['border']}",
            ".t": f"color:{DARK['text']}", ".m": f"color:{DARK['muted']}", ".a": f"color:{DARK['primary']}",
            ".li": f"border-color:{DARK['border']}", ".btn": f"background:{DARK['primary']}",
            ".btn-a": f"color:{DARK['onPrimary']}", ".brand": f"color:{DARK['primary']}", ".f .a": f"color:{DARK['muted']}"}

    def rules(before: str) -> str:
        return "".join(f"{before}{sel}{{{';'.join(d + ' !important' for d in decl.split(';'))}}}" for sel, decl in dark.items())

    # The second set is for Outlook on phones and the web, which marks its dark mode with an attribute instead.
    return (":root{color-scheme:light dark;supported-color-schemes:light dark}"
            f"@media (prefers-color-scheme:dark){{{rules('')}}}{rules('[data-ogsc] ')}"
            "@media (max-width:600px){.card{padding:24px 20px !important}}")


def render(text: str, subject: str = "", lang: str = "en", sites: tuple[str, ...] | None = None) -> str:
    """The HTML version of a plain-text message."""
    body, _, foot = text.replace("\r\n", "\n").partition(FOOTER)
    page = _Page(sites if sites is not None else _own_sites())
    page.body(body)
    foot_html = page.footer(foot)
    c = LIGHT
    return (
        f'<!doctype html><html lang="{escape(lang, quote=True)}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">'
        f"<title>{escape(subject)}</title><style>{_css()}</style></head>"
        f'<body class="bg" style="margin:0;padding:0;background:{c["bg"]};-webkit-text-size-adjust:100%">'
        f'<table role="presentation" class="bg" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{c["bg"]}" '
        f'style="background:{c["bg"]}"><tr><td align="center" style="padding:28px 12px">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px">'
        f'<tr><td class="brand" style="padding:0 4px 14px;font:700 20px/28px {FONT};color:{c["primary"]}">Agora</td></tr>'
        f'<tr><td class="card t" bgcolor="{c["surface"]}" style="padding:28px 28px 14px;background:{c["surface"]};'
        f'border:1px solid {c["border"]};border-radius:14px;font:400 15px/24px {FONT};color:{c["text"]}">'
        f'{"".join(page.out)}</td></tr>'
        f'<tr><td class="f m" style="padding:18px 4px 0;font:400 12px/18px {FONT};color:{c["muted"]}">{foot_html}</td></tr>'
        "</table></td></tr></table></body></html>")


def page(title: str, text: str, lang: str = "en", form: str = "", link: tuple[str, str] | None = None) -> str:
    """A small stand-alone page in the look of the mails (the unsubscribe question). `form` is our own markup."""
    body = "".join(f'<p style="margin:0 0 16px">{escape(p)}</p>' for p in text.split("\n\n"))
    under = f'<p style="margin:18px 4px;font:400 13px/20px {FONT}"><a class="a" style="color:{LIGHT["primary"]}" ' \
            f'href="{escape(link[0], quote=True)}">{escape(link[1])}</a></p>' if link else ""
    c = LIGHT
    return (f'<!doctype html><html lang="{escape(lang, quote=True)}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark">'
            f"<title>{escape(title)} - Agora</title><style>button{{border:0;border-radius:10px;padding:12px 22px;cursor:pointer;"
            f'font:600 15px/20px {FONT};background:{c["primary"]};color:{c["onPrimary"]}}}{_css()}</style></head>'
            f'<body class="bg" style="margin:0;padding:48px 16px;background:{c["bg"]}"><main style="max-width:480px;margin:0 auto">'
            f'<div class="brand" style="padding:0 4px 14px;font:700 20px/28px {FONT};color:{c["primary"]}">Agora</div>'
            f'<div class="card t" style="padding:28px;background:{c["surface"]};border:1px solid {c["border"]};border-radius:14px;'
            f'font:400 15px/24px {FONT};color:{c["text"]}"><h1 style="margin:0 0 12px;font:600 18px/26px {FONT}">{escape(title)}</h1>'
            f"{body}{form}</div>{under}</main></body></html>")


def add_html(msg: EmailMessage, text: str, lang: str = "en") -> EmailMessage:
    """`text` as the plain part and its HTML version as the alternative."""
    msg.set_content(text)
    msg.add_alternative(render(text, str(msg["Subject"] or ""), lang), subtype="html")
    return msg
