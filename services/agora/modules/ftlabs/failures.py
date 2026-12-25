"""Why a training run did not finish, in plain words. Only these codes and texts reach members; the technical detail
stays in the server log of the training host."""
from __future__ import annotations

TEXT: dict[str, str] = {
    "software_missing": "The training computer is missing its training software. The lab team has to set it up.",
    "storage_missing": "The training computer's storage is not set up. The lab team has to set it up.",
    "data_missing": "A data file was not found on the training computer. Add the file to its data source, then try again.",
    "data_changed": "A data file no longer matches the fingerprint it was registered with, so it was not used.",
    "data_not_text": "A data file is not plain text (UTF-8, one example per line).",
    "data_empty": "The data files hold too few examples to train on.",
    "data_withdrawn": "Permission for a data source was withdrawn, so training stopped.",
    "data_unconfirmed": "Someone has to confirm the permission for a data source again before it can be used.",
    "base_model_missing": "The agreed starting model is not installed on the training computer.",
    "method_unsupported": "The training computer cannot run this training method.",
    "out_of_memory": "The training computer ran out of memory. Try a smaller batch, shorter examples or the light method.",
    "bad_numbers": "Training became unstable. Try a lower learning rate.",
    "weights_mismatch": "The finished model did not match its fingerprint, so it was not kept.",
    "timeout": "Training took longer than its time limit and was stopped.",
    "lost": "The training computer stopped responding several times.",
    "unknown": "Training stopped because of an unexpected problem. The lab team can see it in the training log.",
}
RETRY_CODES = frozenset({"lost"})  # tried again by itself; everything else needs a person first


def text(code: str) -> str:
    return TEXT.get(code, TEXT["unknown"]) if code else ""
