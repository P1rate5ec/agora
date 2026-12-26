"""The HTML version of Agora's e-mail (agora/mailhtml.py) and what the relay's answers mean (agora/smtp.py)."""
from email.message import EmailMessage

import pytest

from agora import mailhtml, smtp

SITE = ("https://agora.test",)


def _html(text):
    return mailhtml.render(text, "S", sites=SITE)


def test_button_link_list_heading_and_footer():
    out = _html("Hello,\n\nFeed\n----\n- New like\n  detail\n  https://agora.test/home/post/1\n\nOpen Agora: https://agora.test/n\n"
                "Later: https://agora.test/l\n\n-- \nAgora\nStop: https://agora.test/u?token=a.b\n")
    assert out.count('class="btn-a"') == 1 and ">Open Agora</a>" in out and ">Later</a>" in out
    assert '<h2' in out and ">Feed</h2>" in out and "----" not in out
    assert 'href="https://agora.test/home/post/1"' in out and ">New like</a>" in out
    assert 'href="https://agora.test/u?token=a.b"' in out
    assert ">3 reports wait</a>" in _html("- 3 reports wait: https://agora.test/moderation")


def test_nothing_of_others_becomes_a_link_or_markup():
    out = _html("<script>x</script> see https://evil.example/a\nClick: https://evil.example/b\n- https://agora.test.evil.example/x\n"
                'https://agora.test/"onclick="x')
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert "evil" in out and 'href="https://evil' not in out and 'href="https://agora.test.evil' not in out
    assert 'onclick="x' not in out


def test_loads_nothing_and_has_both_looks():
    out = _html("Hi")
    for bad in ("<img", "<script", "src=", "@import", "url("):
        assert bad not in out
    assert "prefers-color-scheme:dark" in out and 'name="color-scheme" content="light dark"' in out


def test_text_part_is_first_and_unchanged():
    msg = EmailMessage()
    msg["Subject"] = "S"
    mailhtml.add_html(msg, "Hello,\n\nBody é\n")
    parts = list(msg.iter_parts())
    assert [p.get_content_type() for p in parts] == ["text/plain", "text/html"]
    assert parts[0].get_content() == "Hello,\n\nBody é\n"


@pytest.mark.parametrize("reply, gone", [(b"5.1.1 no such user", True), (b"5.7.1 relaying denied", False),
                                         (b"mailbox unavailable", False), (b"5.2.1 disabled", True)])
def test_only_a_missing_mailbox_counts_as_one(reply, gone):
    exc = smtp._refusal(550, "recipient", reply)
    assert smtp.no_such_mailbox(exc) is gone and "user" not in str(exc)


def test_sender_identity_needs_name_and_address(monkeypatch):
    for k in ("AGORA_MAIL_SENDER_NAME", "AGORA_MAIL_SENDER_ADDRESS", "AGORA_WAITLIST_SENDER_NAME", "AGORA_WAITLIST_SENDER_ADDRESS"):
        monkeypatch.delenv(k, raising=False)
    assert smtp.sender_identity() == ""
    monkeypatch.setenv("AGORA_MAIL_SENDER_NAME", "Example Inc.")
    assert smtp.sender_identity() == ""
    monkeypatch.setenv("AGORA_MAIL_SENDER_ADDRESS", "1 Main St,\n Town")
    assert smtp.sender_identity() == "Example Inc., 1 Main St, Town"
