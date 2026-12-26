"""What Outside Ear tells people about itself (GET /resources and every request and conversation)."""
from __future__ import annotations

import os
from typing import Any

from .timing import CLOSED_GRACE, CONVERSATION_DAYS, OFFER_LIFE, SEARCH_LIFE

FRAMING = ("This is personal advice from a fellow researcher, not legal, medical, HR or union counsel. "
           "Advisers are volunteers with no detectable ties to the people you named, but they are not professionals "
           "and cannot act for you. Avoid names and details that would identify anyone.")
CRISIS_DEFAULT = ("If you are in danger or thinking about harming yourself, contact your local emergency services now. "
                  "A fellow researcher here cannot act for you in an emergency.")
TOPICS = ["Authorship and credit", "Conflict with a supervisor", "Bullying or harassment", "Data or research misconduct",
          "Changing or leaving a lab", "Contract, visa or funding", "Workload and wellbeing", "Career decisions",
          "Something else"]
CHECKED = ["You and the adviser were never in the same Agora group",
           "You are not connected on Agora and no connect request is open between you",
           "You have no shared publication in the works you both imported",
           "Your sign-up email addresses are not from the same institution",
           "The same four checks for every person you name who is on Agora, and for people you have blocked",
           "Names, institution web addresses and email addresses you type in"]
NOT_CHECKED = ["Friendships, shared conferences, committees or grants",
               "Past jobs that neither person recorded on Agora",
               "Colleagues who signed up with a personal email address",
               "Publications nobody imported"]


def crisis_text() -> str:
    """The safety text shown with every request and conversation. The default names no phone number (Agora does not
    invent crisis lines). The operator supplies reviewed, region-specific resources in `AGORA_OUTSIDEEAR_CRISIS_TEXT`
    (plain text, up to 2000 characters); it is shown after the default sentence, never instead of it."""
    extra = os.environ.get("AGORA_OUTSIDEEAR_CRISIS_TEXT", "").strip()[:2000]
    return f"{CRISIS_DEFAULT} {extra}" if extra else CRISIS_DEFAULT


def resources() -> dict[str, Any]:
    from .service import MAX_OFFERS, OFFERS_PER_ROUND

    return {"framing": FRAMING, "crisis": crisis_text(), "topics": TOPICS, "checked": CHECKED, "not_checked": NOT_CHECKED,
            "readers_at_once": OFFERS_PER_ROUND, "readers_max": MAX_OFFERS, "offer_days": OFFER_LIFE.days,
            "search_days": SEARCH_LIFE.days, "conversation_days": CONVERSATION_DAYS, "erased_after_days": CLOSED_GRACE.days}
