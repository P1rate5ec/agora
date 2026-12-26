"""The sealed room, on Neutral Ground (`neutralground.api.sealed_job`, used only through that function).

Every question is one sealed run: a fresh ground with no network gets the owner's program (read only, /in/a) and
the tester's question (read only, /in/b), runs `python /in/a/main.py <question file> <answer file>`, hands back one
answer file and is destroyed. The tester never receives the program; the owner never receives the questions.

Three states, told as they are:
- "real": a real provider is configured and running.
- "practice": Neutral Ground's stand-in (dev and tests). Nothing is sealed, nothing counts for the badge.
- "unavailable": no provider in production, or the Neutral Ground module is off. Sessions are refused."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.config import get_settings, selected_fakes

from .common import log

TIMEOUT_S = 60
MAX_ANSWER_BYTES = 200_000
UNAVAILABLE = "No sealed room is set up on this server yet, so nobody can test here. Nothing was run."

BROKEN = "The sealed room could not run your question. It was not counted. Try again later."


@dataclass(frozen=True)
class Answer:
    status: str  # answered | no_answer | practice
    text: str
    real: bool


class SealedRoom(Protocol):
    def ask(self, db: Session, files: dict[str, bytes], question: str) -> Answer: ...


def state() -> str:
    if not release.is_running("neutralground"):
        return "unavailable"
    s = get_settings()
    if "neutralground" in selected_fakes(s):
        return "unavailable" if s.is_production else "practice"
    return "real"


def require_room() -> str:
    st = state()
    if st == "unavailable":
        raise HTTPException(status_code=503, detail=UNAVAILABLE)
    return st


class NeutralGroundRoom:
    def ask(self, db: Session, files: dict[str, bytes], question: str) -> Answer:
        require_room()
        from agora.modules.neutralground import api as ground

        try:
            res = ground.sealed_job({"a": files, "b": {"question.txt": question.encode()}},
                                    ["python", "/in/a/main.py", "/in/b/question.txt", "/out/answer.txt"],
                                    purpose="outsidetesters", timeout_s=TIMEOUT_S, output_files=["answer.txt"], db=db)
        except HTTPException:
            raise
        except Exception as exc:
            log.error("sealed room failed (%s)", type(exc).__name__)
            raise HTTPException(status_code=503, detail=BROKEN) from exc
        real = res.get("provider") != "fake"
        if real and get_settings().is_production and not res.get("destroyed"):
            raise HTTPException(status_code=503, detail="The sealed room did not close cleanly. Try again later.")
        raw = (res.get("outputs") or {}).get("answer.txt")
        if raw is None:
            return Answer("no_answer" if real else "practice", "", real)
        return Answer("answered" if real else "practice", raw[:MAX_ANSWER_BYTES].decode("utf-8", "replace").replace("\x00", ""), real)


_room: list[SealedRoom] = [NeutralGroundRoom()]


def get_room() -> SealedRoom:
    return _room[0]


def set_room(r: SealedRoom | None) -> None:
    _room[0] = r or NeutralGroundRoom()
