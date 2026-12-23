"""Whole documents fit: a paper, an encrypted vault entry and an encrypted grant document are far longer than the
bound for ordinary free text. They stay bounded by `fieldlimits.BLOB` and by the request size limit."""
from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from agora import fieldlimits
from agora.modules.grantshelf.router import DocIn
from agora.modules.publishing.router import ManuscriptIn, VersionIn
from agora.modules.vault.router import EntryIn


@pytest.mark.parametrize("model,field", [(ManuscriptIn, "content"), (VersionIn, "content"), (EntryIn, "ciphertext"),
                                         (DocIn, "ciphertext")], ids=lambda x: getattr(x, "__name__", x))
def test_a_whole_document_fits(model: type[BaseModel], field: str):
    def refused(n: int) -> bool:
        try:
            model.model_validate({field: "x" * n})
        except ValidationError as exc:
            return any(e["loc"] == (field,) for e in exc.errors())
        return False

    assert not refused(200_000)
    assert refused(fieldlimits.BLOB + 1)
