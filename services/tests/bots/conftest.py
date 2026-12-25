import pytest

from agora.modules.bots import webhook
from agora.modules.bots.builtin import papers
from tests.bots.helpers import make_world


@pytest.fixture(autouse=True)
def _clean_paper_cache():
    papers.reset_cache()


@pytest.fixture
def w(db, make_user, chat):
    return make_world(db, make_user)


@pytest.fixture
def server():
    """The bot developer's server."""
    fake = webhook.FakeWebhookClient(reply={"reply": "hi"})
    webhook.set_webhook_client(fake)
    yield fake
    webhook.set_webhook_client(None)
