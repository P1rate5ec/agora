"""Rows for test_upgrade_with_data.py, written the way the released code wrote them (columns of the released schema)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

T0 = datetime(2026, 11, 1, 9, tzinfo=UTC)
T1 = T0 + timedelta(days=1)
SHA = "a" * 64


def _own(*ids: str) -> list[dict[str, Any]]:
    return [{"user_id": u, "share": 100 // len(ids)} for u in ids]


def _test(**prop: Any) -> dict[str, Any]:
    return {"schema": "agora-test/1", "prompt": "p", "property": prop, "severity": "low", "environment": ""}


ROWS: list[tuple[str, dict[str, Any]]] = [
    # members, groups, feed, questions, notifications
    ("users", {"id": "ada", "display_name": "Ada", "status": "active", "email": "ada@example.org"}),
    ("users", {"id": "bo", "display_name": "Bo", "status": "active", "email": "bo@example.org"}),
    ("users", {"id": "bot-user", "display_name": "Bot", "status": "active", "is_agent": True}),
    ("groups", {"id": "lab", "name": "Lab"}),
    ("group_members", {"id": "gm1", "group_id": "lab", "user_id": "ada", "role": "admin"}),
    ("group_members", {"id": "gm2", "group_id": "lab", "user_id": "bo", "role": "member"}),
    ("profile_profiles", {"id": "prof", "user_id": "ada", "bio": "Protein folding", "topics": ["folding", "naïve Bayes"]}),
    ("feed_posts", {"id": "post", "status_id": "s1", "user_id": "ada", "text": "First result", "visibility": "public"}),
    ("questions_questions", {"id": "q", "author_id": "ada", "title": "Why?", "status": "open", "score": 3}),
    ("questions_posts", {"id": "qa", "question_id": "q", "author_id": "bo", "body": "Because.", "status": "visible"}),
    ("notifications_items", {"id": "told", "user_id": "ada", "kind": "pilotmatch.accepted",
                             "data": {"actor_id": "bo", "invite_id": "i1"}}),
    ("moderation_actions", {"id": "act"}),
    ("matching_fingerprints", {"id": "fp", "user_id": "ada"}),
    # vault, escrow, secure messages
    ("vault_entries", {"id": "entry", "owner_id": "ada", "ciphertext": "AAAA", "nonce": "n", "sha256": SHA,
                       "owner_wrapped_key": {"v": 1}, "encrypted_meta": {"title": "sealed"}}),
    ("escrow_deals", {"id": "deal", "created_by": "ada", "buyer_id": "ada", "seller_id": "bo", "title": "Data set",
                      "total_minor": 5000, "fee_bps": 100, "state": "in_progress", "rail": "card", "currency": "USD"}),
    ("escrow_milestones", {"id": "ms1", "deal_id": "deal", "amount_minor": 5000}),
    ("payments_checkouts", {"id": "co"}),
    ("securemsg_devices", {"id": "phone", "user_id": "ada", "suite": "agora-e2e/v1", "bundle": {"v": 1}}),
    ("securemsg_messages", {"id": "dm", "sender_user_id": "ada", "conv_id": "c1", "ciphertext": "AAAA"}),
    # publishing: a race stored two "version 2"; one person reviewed one round twice; one person twice on a board
    ("publishing_manuscripts", {"id": "ms"}),
    *[("publishing_versions", {"id": i, "manuscript_id": "ms", "number": n, "content": text, "created_at": at})
      for i, n, text, at in (("v1", 1, "first", T0), ("v2", 2, "second", T0), ("v2b", 2, "second again", T1),
                             ("v3", 3, "third", T1))],
    ("publishing_submissions", {"id": "sub", "manuscript_id": "ms", "version_id": "v3", "status": "accepted"}),
    ("publishing_authors", {"id": "author", "manuscript_id": "ms", "user_id": "ada", "confirmed_at": T1,
                            "journal_consent": True}),
    *[("publishing_invitations", {"id": i, "manuscript_id": "ms", "reviewer_id": "bo", "round": 1, "status": s,
                                  "created_at": at})
      for i, s, at in (("inv0", "invited", T0), ("inv1", "submitted", T0), ("inv2", "submitted", T1))],
    ("publishing_reviews", {"id": "rev1", "invitation_id": "inv1", "manuscript_id": "ms", "reviewer_id": "bo"}),
    ("publishing_reviews", {"id": "rev2", "invitation_id": "inv2", "manuscript_id": "ms", "reviewer_id": "bo"}),
    ("publishing_board", {"id": "member", "journal_id": "j", "user_id": "ada", "role": "board_member", "created_at": T0}),
    ("publishing_board", {"id": "chief", "journal_id": "j", "user_id": "ada", "role": "editor_in_chief", "created_at": T1}),
    # handover, anomaly
    ("handover_interviews", {"id": "hopen", "group_id": "lab", "leaver_id": "bo", "status": "open", "updated_at": T1}),
    ("handover_interviews", {"id": "hreview", "group_id": "lab", "leaver_id": "bo", "status": "review", "updated_at": T0}),
    ("handover_interviews", {"id": "hfiled", "group_id": "lab", "leaver_id": "bo", "status": "approved", "draft": "Notes"}),
    ("handover_matches", {"id": "moffered", "project_id": "p", "user_id": "bo", "status": "offered", "created_at": T0}),
    ("handover_matches", {"id": "magreed", "project_id": "p", "user_id": "bo", "status": "agreed", "created_at": T1}),
    ("anomaly_matches", {"id": "apending", "entry_a": "ea", "entry_b": "eb", "status": "pending", "created_at": T0}),
    ("anomaly_matches", {"id": "aintro", "entry_a": "ea", "entry_b": "eb", "status": "introduced", "created_at": T1}),
    # a reading of a text that exists (readings of deleted texts go)
    ("coldread_submissions", {"id": "cs", "author_id": "ada"}),
    ("coldread_assignments", {"id": "ca", "submission_id": "cs"}),
    ("coldread_readings", {"id": "cr", "submission_id": "cs"}),
    # lists in JSON that become rows
    ("ifwevanish_deposits", {"id": "dep", "company_id": "ada", "title": "Keys", "release_agents": ["ada", "bo"]}),
    ("nearmiss_circles", {"id": "circle", "owner_group_id": "lab", "created_by": "ada", "group_ids": ["lab", "other"]}),
    ("nearmiss_reports", {"id": "nplain", "status": "shared", "test": _test(regex_absent=["drop table", "(a+)+$"])}),
    ("nearmiss_reports", {"id": "nregex", "status": "shared", "test": _test(regex_absent=["(a+)+$"])}),
    ("ipregistry_titles", {"id": "title", "created_by": "ada", "owners": _own("ada"), "meta": {"contributor_ids": ["bo"]}}),
    ("ipregistry_records", {"id": "record", "contributors": [{"user_id": "ada", "role": "author"}]}),
    # states and times
    ("coopmodel_rounds", {"id": "r1", "coop_id": "coop", "number": 1, "status": "done", "job_ref": "fake-job-1"}),
    ("coopmodel_rounds", {"id": "r2", "coop_id": "coop", "number": 1, "status": "running", "location": {"region": "eu"}}),
    ("workspaces_workspaces", {"id": "wold", "group_id": "lab", "state": "active", "provider": "vultr", "instance_id": "i1",
                               "created_at": T0}),
    ("workspaces_workspaces", {"id": "wnew", "group_id": "lab", "state": "active", "provider": "vultr", "instance_id": "i2",
                               "created_at": T1}),
    ("passport_spends", {"id": "spend", "purpose": "escrow:dataset:USD"}),
    ("passport_spends", {"id": "spend2", "purpose": "tools"}),
    ("labrefs_labs", {"id": "pilab", "pi_orcid": "0000-0002-1825-009x"}),
    ("missingpiece_pings", {"id": "ref", "request_id": "r", "user_id": "bo", "referred_by": "ada"}),
    ("neutralground_exports", {"id": "exp", "artifact_name": "run-r1/out.csv"}),
    ("lookthenpay_listings", {"id": "listing", "title": "Big Data Set"}),
    ("favorloops_loops", {"id": "loop", "status": "active"}),
    ("byoagent_agents", {"id": "bot-old", "user_id": "bot-user", "owner_id": "ada", "status": "active"}),
    ("byoagent_oauth_grants", {"id": "gold", "owner_id": "ada", "client_id": "c", "agent_id": "bot-old", "created_at": T0}),
    ("byoagent_oauth_grants", {"id": "gnew", "owner_id": "ada", "client_id": "c", "agent_id": "bot-new", "created_at": T1}),
]

_BOTH: list[dict[str, Any]] = [{}, {}]


def _in(*states: str) -> list[dict[str, Any]]:
    return [{"status": s} for s in states]


# For the new unique rules that hold only for some rows (a WHERE): the doubles that would break each one.
DOUBLES: dict[tuple[str, tuple[str, ...]], list[dict[str, Any]]] = {
    ("coopmodel_contributions", ("coop_id", "sha256")): _in("active", "active"),
    ("fieldverdict_matchups", ("voter_id", "field")): _BOTH,  # `status` is newer than the rows: they become "void"
    ("handover_interviews", ("group_id", "leaver_id")): _in("open", "review", "open"),
    ("proam_claims", ("request_id", "user_id")): _in("pending", "accepted", "accepted", "assigned"),
    ("proam_submissions", ("claim_id",)): _in("submitted", "submitted"),
    ("proam_credits", ("user_id", "request_id")): _BOTH,
    ("publishing_invitations", ("manuscript_id", "reviewer_id", "round")): _in("invited", "accepted", "submitted"),
    ("rulebooks_rulebooks", ("group_id",)): _in("active", "active", "proposed", "proposed"),
}
