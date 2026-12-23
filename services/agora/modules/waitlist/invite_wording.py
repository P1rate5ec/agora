"""The invite e-mail, English and French (same copy rules as wording.py: no age, no engine names, no promises)."""
from __future__ import annotations

SUBJECT = {"en": "Your invite to Agora", "fr": "Votre invitation à Agora"}

BODY = {
    "en": """Hello,

You joined the Agora waitlist with this address. There is a place for you now.

To join, open this link before {until}:
{invite_url}

The invite works once, for one person. You can sign up with another e-mail address or with ORCID if you prefer.
If the link does not open, go to {invite_page} and enter this code:
{code}

If you do nothing, the invite ends on that day and you stay on the waitlist.
If you do not want e-mails about Agora any more, remove this address now:
{unsubscribe_url}

Why you get this: {consent}

--
Agora: アイデアの自由市場 (the free market of ideas)
Sent by {sender_name}, {sender_address}
Questions: {contact}
""",
    "fr": """Bonjour,

Vous avez rejoint la liste d’attente d’Agora avec cette adresse. Une place est maintenant libre pour vous.

Pour vous inscrire, ouvrez ce lien avant le {until} :
{invite_url}

L’invitation fonctionne une seule fois, pour une seule personne. Vous pouvez vous inscrire avec une autre adresse ou avec ORCID si vous préférez.
Si le lien ne s’ouvre pas, allez à {invite_page} et entrez ce code :
{code}

Sans action de votre part, l’invitation prend fin ce jour-là et vous restez sur la liste d’attente.
Si vous ne voulez plus recevoir de courriels au sujet d’Agora, retirez cette adresse maintenant :
{unsubscribe_url}

Pourquoi vous recevez ce message : {consent}

--
Agora : アイデアの自由市場 (le libre marché des idées)
Envoyé par {sender_name}, {sender_address}
Questions : {contact}
""",
}

_MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre")
_MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December")


def day(d, lang: str) -> str:
    """A date in words, without depending on the server's locale."""
    if lang == "fr":
        return f"{d.day}{'er' if d.day == 1 else ''} {_MONTHS_FR[d.month - 1]} {d.year}"
    return f"{_MONTHS_EN[d.month - 1]} {d.day}, {d.year}"
