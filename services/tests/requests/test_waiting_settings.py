"""An empty or unreadable waiting-period setting means the default, never a failed connect request."""
from datetime import timedelta

import pytest

from agora.modules.requests import waiting

NAME = "AGORA_REQUESTS_DECLINE_COOLDOWN_DAYS"


@pytest.mark.parametrize("value", ["", "   ", "thirty", "30 days", "nan", "inf", "1e12"])
def test_unreadable_setting_falls_back_to_the_default(monkeypatch, value):
    monkeypatch.setenv(NAME, value)
    assert waiting._days(NAME, 30) == timedelta(days=30)


def test_readable_settings_still_count(monkeypatch):
    for value, days in (("7", 7), (" 2.5 ", 2.5), ("0", 0), ("-3", 0)):
        monkeypatch.setenv(NAME, value)
        assert waiting._days(NAME, 30) == timedelta(days=days)
    monkeypatch.delenv(NAME)
    assert waiting._days(NAME, 30) == timedelta(days=30)


def test_an_empty_setting_does_not_break_asking(db, make_user, monkeypatch):
    a, b = make_user("A"), make_user("B")
    monkeypatch.setenv(NAME, "")
    monkeypatch.setenv("AGORA_REQUESTS_WITHDRAW_COOLDOWN_DAYS", "")
    assert waiting.ask_again_on(db, a.id, b.id) is None
