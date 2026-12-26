"""Favor Loops as the only switched-on hidden feature: a confirmed favour is not reported as a failed thank-you."""
from __future__ import annotations

from types import SimpleNamespace

from agora.core import release
from agora.modules.favorloops import loops


def test_without_assists_there_is_no_error_to_show(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "favorloops")
    release.reload()
    try:
        leg = SimpleNamespace(giver_id=make_user("Ann").id, receiver_id=make_user("Bob").id, loop_id="l1",
                              note="You fixed the unit error in my script, so I could finish.", assist_id=None, assist_error="old")
        loops._record_assist(db, leg)
        assert leg.assist_id is None and leg.assist_error is None
    finally:
        monkeypatch.undo()
        release.reload()
