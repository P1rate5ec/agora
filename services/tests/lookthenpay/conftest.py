import pytest

from agora.modules.escrow import compliance, providers
from agora.modules.lookthenpay import checker


@pytest.fixture(autouse=True)
def _ltp_world(monkeypatch, tmp_path):
    providers.set_providers()
    compliance.set_config()
    checker.set_backends()
    monkeypatch.setenv("AGORA_FLAG_LOOKTHENPAY", "1")
    monkeypatch.setenv("AGORA_LTP_HELD_DIR", str(tmp_path / "held"))
    yield
    providers.set_providers()
    checker.set_backends()
