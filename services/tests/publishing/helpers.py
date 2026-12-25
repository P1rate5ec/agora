"""Small HTTP helpers for the publishing tests."""
from __future__ import annotations

from typing import Any

from tests.conftest import auth

V = "/v1/publishing"


class Api:
    """`Api(client, user).post("/manuscripts", 201, title=...)`: calls as that member and checks the status."""

    def __init__(self, client: Any, user: Any, roles: str = ""):
        self.client, self.user = client, user
        self.h = auth(user, roles) if roles else auth(user)

    def _call(self, method: str, path: str, want: int, body: dict[str, Any] | None) -> Any:
        r = self.client.request(method, V + path, headers=self.h, json=body)
        assert r.status_code == want, (method, path, r.status_code, r.text[:400])
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r

    def get(self, path: str, want: int = 200) -> Any:
        return self._call("GET", path, want, None)

    def post(self, path: str, want: int = 200, **body: Any) -> Any:
        if path.endswith("/authors/confirm") and "approval" not in body:  # agree to what the page shows now
            body["approval"] = seen(self.client, path.split("/")[2], self.h)
        return self._call("POST", path, want, body)

    def put(self, path: str, want: int = 204, **body: Any) -> Any:
        return self._call("PUT", path, want, body)

    def patch(self, path: str, want: int = 200, **body: Any) -> Any:
        return self._call("PATCH", path, want, body)

    def delete(self, path: str, want: int = 204) -> Any:
        return self._call("DELETE", path, want, None)


def invite_and_accept(author: Api, reviewer: Api, mid: str, anonymous: bool = False) -> str:
    inv = author.post(f"/manuscripts/{mid}/invitations", 201, reviewer_id=reviewer.user.id)
    reviewer.post(f"/invitations/{inv['id']}/respond", accept=True, anonymous=anonymous)
    return inv["id"]


def reviewed(author: Api, reviewer: Api, mid: str, anonymous: bool = False) -> dict[str, Any]:
    iid = invite_and_accept(author, reviewer, mid, anonymous)
    rv = reviewer.post(f"/invitations/{iid}/review", 201, recommendation="minor", summary="Sound work.")
    author.post(f"/manuscripts/{mid}/close-round")
    return rv


def notes(db: Any, user_id: str) -> list[Any]:
    from agora.modules.notifications.models import NotificationItem

    db.expire_all()
    return [n for n in db.query(NotificationItem).filter_by(user_id=user_id).all() if n.kind.startswith("publishing.")]


def seen(client: Any, mid: str, headers: dict[str, str]) -> str:
    """The approval code on the manuscript page as this person sees it now."""
    r = client.get(f"{V}/manuscripts/{mid}", headers=headers)
    return r.json()["approval"] if r.status_code == 200 else "not-visible"


def confirm(client: Any, mid: str, headers: dict[str, str], body: dict[str, Any] | None = None) -> Any:
    """An author reads the page and agrees to exactly that."""
    return client.post(f"{V}/manuscripts/{mid}/authors/confirm", headers=headers,
                       json={"approval": seen(client, mid, headers), **(body or {})})
