# Wave 2 addendum (read after BRIEF_COMMON.md; where they differ, this wins)

- Wave 1 is merged: 22 service modules, web, mobile and infra exist and the full suite is green
  (`cd /home/user/agora/services && .venv/bin/pytest -q -p no:warnings`, about 440 tests). Read the `README.md`
  and `api.py` of any module you call; call it for real where it exists (still lazily imported), and prefer real
  cross-module tests over monkeypatching when the other module is stable.
- New locked features are described in `docs/spec/locked-ideas.md` (rounds 1 to 3, escrow, IP system). Find your
  features there by name and read their full entries (what it does, risks, cheap first version) before designing.
  Build the "cheap first version" first, commit it green, then deepen.
- Decisions by the founder on 2026-12-05: the product is **Agora**; the company is registered in **Canada** (PIPEDA for
  privacy; payments must be FINTRAC/RPAA-aware; Agora never holds or controls deal money: card flows are
  "payment on acceptance" with the processor holding funds, crypto is non-custodial); all money movement stays in
  test/sandbox mode behind fakes; a group may plug in a server it already owns as a workspace, joined over a
  Tailscale-style mesh (Headscale for self-hosting).
- Feature flags: a feature that needs legal review before launch ships OFF by default. Use this pattern inside your
  own module (core is owned by another agent): `os.environ.get("AGORA_FLAG_<NAME>", "0") == "1"`; when off, routes
  return 404 `{"detail": "feature not enabled"}`. Tests turn it on with `monkeypatch.setenv`. List the flag in your README
  and in `docs/NEEDS_HUMAN.md` with the reason.
- A module that fails to import breaks the whole app for every agent. Never commit code that does not import.
  Before your final commit run the whole suite once and make sure your paths did not break it; if another agent's
  path is red, leave it and mention it.
- Verified identity building blocks that already exist: `profile.api.persona_for(db, user_id)` (verified pen name +
  badges), `integrations.api.works_for` (papers), `seal.api` (seal/timestamp/release), `ledger.api`,
  `governance.api` (votes, disputes), `payments.api` (wallet ledger), `escrow.api` (deals), `agents.api.ask_llm`
  (budget-checked LLM gateway), `moderation.api`, `agora.core.notify`.
- You MAY spawn your own sub-agents (the founder allowed it) when your scope splits into independent parts with
  disjoint folders. Give each this same pair of briefs, its exact paths and your hard stop. The machine allows about
  20 agents at once in total, so a spawn can be refused: if it is, just do the work yourself.
- Hard stop for wave 2: **12:25 UTC**. Everything committed (via scripts/agent_commit.sh) and green by then.
- Talking to other agents: there is a shared board at `/home/user/agora/.agent_team/board/`. To ask a question or
  announce something others need (a new `api.py` function, a changed payload, a request to the owner of another
  module), write a small file `<HHMM>-<your-area>-<topic>.md` there (who you are, which paths you own, the question
  or notice, what you will assume if nobody answers). Check the board with `ls -t /home/user/agora/.agent_team/board | head`
  when you start, about every 10 minutes, and before you finish; answer questions aimed at your area by appending
  `## Answer from <area>` to that file. Never block waiting for an answer: state your assumption and move on.
  The integration agent (owner of `services/agora/core/`) reads the board for core change requests.
