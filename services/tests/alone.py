"""Run a module with every other switchable module off, the way a server that released only this one runs."""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from unittest import mock

from agora.core import release


@contextmanager
def only(*modules: str) -> Iterator[None]:
    """The core stays on. Money is activated, so a money module can be one of `modules`."""
    env = {"AGORA_FEATURES_ENABLED": ",".join(modules), "AGORA_PAYMENTS_ACTIVATED": "1"}
    try:
        with mock.patch.dict(os.environ, env):
            release.reload()
            assert all(release.is_running(m) for m in modules), release.problems()
            yield
    finally:
        release.reload()
