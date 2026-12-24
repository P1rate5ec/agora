"""The network ranker (the default; AGORA_MATCHING_RANKER=classic turns it off): shared co-authors bring their own
candidates and are weighted by rarity; overlapping peer goals fit; every hard rule of the classic path still holds."""
from __future__ import annotations

import pytest

from agora.modules.matching import api, network, service
from agora.modules.matching.fingerprint import get_fingerprint
from tests.matching.fixtures import BIOLOGIST, ECONOMIST, PHYSICIST, STRING_THEORIST
from tests.moderation.teen_helpers import chosen_group


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(network.MODE_ENV, "network")


def _work(title: str, *keys: str, unverified: bool = False) -> dict:
    return {"title": title, "abstract": "", "doi": f"10.1/{title}", "topics": [], "coauthor_keys": list(keys),
            "unverified": unverified}


_N = [0]


def _member(db, make_user, world, name: str, profile: dict, works: list[dict] | None = None, **kw):
    """Every member gets a sign-in ORCID iD unless the test passes one (or None): the network ranker is used only
    between members with a known author identity (audit P2-4, test_network_failsafe.py)."""
    _N[0] += 1
    kw.setdefault("orcid", f"0000-0003-{_N[0] // 10000:04d}-{_N[0] % 10000:04d}")
    u = make_user(name, **kw)
    world.profiles[u.id] = dict(profile)
    world.works[u.id] = works or []
    return u


def _refresh(db, *users) -> None:
    for u in users:
        api.refresh_fingerprint(db, u.id)
    db.commit()


def _ids(db, user, limit: int = 10) -> list[str]:
    return [c["user_id"] for c in service.suggestions(db, user.id, limit=limit)]


def test_on_by_default_and_classic_cards_have_no_shelf(db, make_user, world, monkeypatch):
    monkeypatch.delenv(network.MODE_ENV, raising=False)
    assert network.enabled()
    monkeypatch.setenv(network.MODE_ENV, "classic")
    a = _member(db, make_user, world, "Ana", PHYSICIST)
    b = _member(db, make_user, world, "Ben", BIOLOGIST)
    _refresh(db, a, b)
    assert not network.enabled()
    cards = service.suggestions(db, a.id)
    assert [c["user_id"] for c in cards] == [b.id] and "shelf" not in cards[0]


def test_shared_co_author_brings_in_someone_the_vector_pool_never_reaches(db, make_user, world, on, monkeypatch):
    """Classic only scores the nearest `limit*5+10` vectors. With a pool of one, the economist (different wording,
    two shared co-authors) is never looked at; the network shelf finds them."""
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", "ana", "x1", "x2")])
    twin = _member(db, make_user, world, "Twin", PHYSICIST)
    eco = _member(db, make_user, world, "Eco", ECONOMIST, [_work("p2", "eco", "x1", "x2")])
    _refresh(db, a, twin, eco)
    cards = service.suggestions(db, a.id, limit=2)
    assert [(c["user_id"], c["shelf"]) for c in cards] == [(eco.id, "periphery_contact"), (twin.id, "same_shelf")]
    monkeypatch.setenv(network.MODE_ENV, "classic")
    monkeypatch.setattr(service, "POOL_FACTOR", 0)
    monkeypatch.setattr(service, "MAX_POOL", 1)
    assert _ids(db, a, limit=1) == [twin.id]  # classic: the economist never enters the scored pool


def test_rare_shared_co_author_outweighs_a_common_one(db, make_user, world, on):
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", "ana", "rare", "famous")])
    rare = _member(db, make_user, world, "Rare", ECONOMIST, [_work("p2", "r", "rare")])
    common = [_member(db, make_user, world, f"C{i}", ECONOMIST, [_work(f"c{i}", f"c{i}", "famous")]) for i in range(4)]
    _refresh(db, a, rare, *common)
    scores, degree, _ = network.network_candidates(db, get_fingerprint(db, a.id), {a.id})
    assert degree == {"rare": 2, "famous": 5}
    assert scores[rare.id] > scores[common[0].id]
    assert _ids(db, a)[0] == rare.id


def test_unverified_works_never_create_network_links(db, make_user, world, on):
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", "ana", "x1")])
    claim = _member(db, make_user, world, "Claim", ECONOMIST, [_work("p2", "c", "x1", unverified=True)])
    _refresh(db, a, claim)
    assert get_fingerprint(db, claim.id).coauthors == []
    cards = service.suggestions(db, a.id)
    assert [(c["user_id"], c["shelf"]) for c in cards] == [(claim.id, "same_shelf")]


def test_co_authors_come_from_every_verified_work_not_only_the_newest_thirty(db, make_user, world, on, monkeypatch):
    works = [_work(f"new{i}", "ana") for i in range(31)] + [_work("old", "ana", "old-friend")]
    a = _member(db, make_user, world, "Ana", PHYSICIST, works)
    _refresh(db, a)
    assert "old-friend" in get_fingerprint(db, a.id).coauthors
    monkeypatch.setenv(network.MODE_ENV, "classic")
    _refresh(db, a)
    assert "old-friend" not in get_fingerprint(db, a.id).coauthors  # classic mode is unchanged


def test_peer_goals_fit_each_other_and_mentor_direction_is_kept(db, make_user, world, on):
    assert network.goals_compatible(["collaborator"], ["co-author"])
    assert network.goals_compatible(["study group"], ["collaborator"])
    assert network.goals_compatible(["mentor"], ["mentee"])
    assert not network.goals_compatible(["mentor"], ["mentor"])
    assert not network.goals_compatible(["mentor"], ["collaborator"])
    assert network.goals_compatible([], ["mentor"])
    a = _member(db, make_user, world, "Ana", PHYSICIST | {"goals": ["collaborator"]})
    b = _member(db, make_user, world, "Ben", BIOLOGIST | {"goals": ["co-author"]})
    _refresh(db, a, b)
    assert _ids(db, a) == [b.id]


def test_hard_rules_hold_on_both_shelves(db, make_user, world, on):
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", "ana", "x1")])
    blocked = _member(db, make_user, world, "Blocked", ECONOMIST, [_work("p2", "b", "x1")])
    blocker = _member(db, make_user, world, "Blocker", ECONOMIST, [_work("p3", "k", "x1")])
    connected = _member(db, make_user, world, "Conn", BIOLOGIST, [_work("p4", "c", "x1")])
    pending = _member(db, make_user, world, "Pend", BIOLOGIST, [_work("p5", "p", "x1")])
    other_lang = _member(db, make_user, world, "Lang", STRING_THEORIST | {"languages": ["ja"]}, [_work("p6", "l", "x1")])
    skipped = _member(db, make_user, world, "Skip", BIOLOGIST, [_work("p7", "s", "x1")])
    ok = _member(db, make_user, world, "Ok", ECONOMIST, [_work("p8", "o", "x1")])
    world.block(a.id, blocked.id)
    world.block(blocker.id, a.id)
    world.connect(a.id, connected.id)
    world.pending.add((pending.id, a.id))
    _refresh(db, a, blocked, blocker, connected, pending, other_lang, skipped, ok)
    service.skip(db, a.id, skipped.id)
    db.commit()
    assert _ids(db, a) == [ok.id]


def test_adult_and_younger_member_need_a_shared_group_even_with_shared_co_authors(db, make_user, world, on, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    adult = _member(db, make_user, world, "Adult", PHYSICIST, [_work("p1", "a", "x1")])
    kid = _member(db, make_user, world, "Kid", BIOLOGIST, [_work("p2", "k", "x1")], age_checked=True,
                  adult_confirmed=False)
    _refresh(db, adult, kid)
    assert _ids(db, adult) == [] and _ids(db, kid) == []
    chosen_group(db, make_user, adult, kid)
    assert _ids(db, adult) == [kid.id]


def test_card_names_nothing_the_viewer_may_not_see(db, make_user, world, on):
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", "ana", "x1")])
    b = _member(db, make_user, world, "Ben", BIOLOGIST, [_work("p2", "ben", "x1")])
    world.visible[b.id] = {}  # the viewer may see nothing of Ben
    _refresh(db, a, b)
    card = service.suggestions(db, a.id)[0]
    assert card["shelf"] == "same_shelf"  # "picked for shared co-authors" is a fact about Ben's record: not named
    assert card["why"] == "Similar research profile" and card["shared_methods"] == [] and card["fields"] == []


def test_member_with_co_authors_but_no_text_still_gets_network_suggestions(db, make_user, world, on):
    a = _member(db, make_user, world, "Ana", {}, [_work("", "ana", "x1")])
    b = _member(db, make_user, world, "Ben", BIOLOGIST, [_work("p2", "ben", "x1")])
    _refresh(db, a, b)
    assert _ids(db, a) == [b.id]


def test_interleave_shares_places_spreads_shelves_and_never_repeats():
    net, text = [f"n{i}" for i in range(10)], ["n0", *[f"t{i}" for i in range(10)]]
    picks = network.interleave(net, text, 10, share=0.6)
    assert len(picks) == 10 and len({u for u, _ in picks}) == 10
    assert sum(s == "periphery_contact" for _, s in picks) == 6
    assert [s for _, s in picks[:3]] == ["periphery_contact", "same_shelf", "periphery_contact"]
    assert network.interleave(["n0"], ["t0", "t1"], 5) == [("n0", "periphery_contact"), ("t0", "same_shelf"),
                                                            ("t1", "same_shelf")]
    assert network.interleave([], [], 5) == []
    assert [s for _, s in network.interleave(net, text, 4, share=1.0)] == ["periphery_contact"] * 4


A_ID, B_ID = "0000-0001-0000-000a", "0000-0001-0000-000b"


def test_people_the_viewer_already_publishes_with_are_set_aside(db, make_user, world, on):
    """Ben co-wrote a paper with Ana (and so shares every co-author on it): he would top the network shelf. He is
    recognised from Ana's sign-in ORCID iD and only fills a place nobody else can take."""
    joint = _work("joint", A_ID, f"https://orcid.org/{B_ID.upper()}", "x1", "x2")
    a = _member(db, make_user, world, "Ana", PHYSICIST, [joint], orcid=A_ID)
    ben = _member(db, make_user, world, "Ben", BIOLOGIST, [joint], orcid=B_ID)
    new = _member(db, make_user, world, "New", ECONOMIST, [_work("p3", "new", "x1")])
    twin = _member(db, make_user, world, "Twin", PHYSICIST)
    _refresh(db, a, ben, new, twin)
    assert [(c["user_id"], c["shelf"]) for c in service.suggestions(db, a.id, limit=2)] == [
        (new.id, "periphery_contact"), (twin.id, "same_shelf")]
    cards = service.suggestions(db, a.id, limit=5)
    assert [(c["user_id"], c["shelf"]) for c in cards][-1] == (ben.id, "known_colleague") and len(cards) == 3
    world.visible[ben.id] = {}  # a hidden profile is never linked to the viewer as a colleague (audit P2-5)
    assert ben.id not in [c["user_id"] for c in service.suggestions(db, a.id, limit=5)]


def test_colleague_is_recognised_from_either_side(db, make_user, world, on, monkeypatch):
    """Ana's record lists her under another key (not her ORCID iD), so Ben's record does not show her; Ben's ORCID iD
    is in her record."""
    monkeypatch.setattr("agora.modules.matching.deps.own_author_keys", lambda db, uid: set())
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("joint", "ana-key", B_ID, "x1"), _work("p2", "x9")],
                orcid=A_ID)
    ben = _member(db, make_user, world, "Ben", BIOLOGIST, [_work("joint", "ana-key", B_ID, "x1")], orcid=B_ID)
    new = _member(db, make_user, world, "New", ECONOMIST, [_work("p3", "new", "x1")])
    _refresh(db, a, ben, new)
    assert [(c["user_id"], c["shelf"]) for c in service.suggestions(db, a.id)] == [
        (new.id, "periphery_contact"), (ben.id, "known_colleague")]


def test_guessed_own_keys_never_mark_a_colleague(db, make_user, world, on, monkeypatch):
    """Ana's two works both list x1, so the own-key heuristic takes x1 for Ana herself. Ben also lists x1, but he
    never wrote with Ana: he must not be set aside as a colleague."""
    monkeypatch.setattr("agora.modules.matching.deps.own_author_keys", lambda db, uid: set())
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", "ana-key", "x1", "x2"),
                                                          _work("p2", "ana-key", "x1", "x2")], orcid=A_ID)
    ben = _member(db, make_user, world, "Ben", BIOLOGIST, [_work("p3", "ben-key", "x1", "x2")])
    _refresh(db, a, ben)
    assert network.identity_keys(db, a.id, None) == set()
    assert [(c["user_id"], c["shelf"] != "known_colleague") for c in service.suggestions(db, a.id)] == [(ben.id, True)]


def test_colleagues_keep_the_hard_rules(db, make_user, world, on):
    joint = _work("joint", A_ID, B_ID)
    a = _member(db, make_user, world, "Ana", PHYSICIST, [joint], orcid=A_ID)
    ben = _member(db, make_user, world, "Ben", BIOLOGIST, [joint], orcid=B_ID)
    _refresh(db, a, ben)
    assert _ids(db, a) == [ben.id]
    world.blocks.add((ben.id, a.id))
    assert _ids(db, a) == []


def test_need_is_matched_on_the_whole_method_name(db, make_user, world, on):
    """Classic: "statistical model" in a question matches anyone with a method containing "model"."""
    asker = dict(PHYSICIST, open_questions=["Which statistical model fits sparse counts?"])
    a = _member(db, make_user, world, "Ana", asker)
    mouse = _member(db, make_user, world, "Mouse", dict(BIOLOGIST, methods=["mouse model"]))
    stats = _member(db, make_user, world, "Stats", dict(BIOLOGIST, methods=["statistical model"]))
    _refresh(db, a, mouse, stats)
    fa, fm, fs = (get_fingerprint(db, u.id) for u in (a, mouse, stats))
    assert network.complement_items(fa, fm) == [] and network.complement_items(fa, fs) == ["statistical model"]
    why = {c["user_id"]: c["why"] for c in service.suggestions(db, a.id)}
    assert "mouse model" not in why[mouse.id] and "statistical model, which you asked about" in why[stats.id]


def test_card_does_not_claim_co_authors_the_ranker_did_not_count(db, make_user, world, on):
    """Ben has verified works but no known author identity: the ranker ranks him on text alone, so his card must
    not say "you share N co-authors" (he could be one of them). Cy, with an identity, keeps the line."""
    a = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", A_ID, "x1", "x2")], orcid=A_ID)
    ben = _member(db, make_user, world, "Ben", BIOLOGIST, [_work("p2", "ben-key", "x1", "x2")], orcid=None)
    cy = _member(db, make_user, world, "Cy", ECONOMIST, [_work("p3", B_ID, "x1", "x2")], orcid=B_ID)
    _refresh(db, a, ben, cy)
    cards = {c["user_id"]: c for c in service.suggestions(db, a.id)}
    assert cards[cy.id]["shelf"] == "periphery_contact" and "share 2 co-authors" in cards[cy.id]["why"]
    assert cards[ben.id]["shelf"] == "same_shelf" and "co-author" not in cards[ben.id]["why"]
