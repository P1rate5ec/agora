import pytest

from agora.modules.ftlabs import training
from tests.ftlabs.helpers import make_world


@pytest.fixture(autouse=True)
def _fresh_backend():
    training.set_backend(None)
    yield
    training.set_backend(None)


@pytest.fixture
def w(db, make_user, client):
    return make_world(db, make_user, client)
