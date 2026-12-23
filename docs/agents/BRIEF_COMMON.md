# Common brief for every implementer (wave 1)

You are one implementer on the Agora build. It is a speed run with ~24 implementers working in parallel in the
same checkout, `/home/user/agora`, each on its own folders.

1. Read `/home/user/agora/CLAUDE.md` first, then skim `services/agora/core/*.py` and `services/tests/conftest.py`
   (Python work), then the spec sections your brief names in `docs/spec/source-spec.md`. The spec calls the product
   "Group Study"; the product name is **Agora**.
2. Write only inside the paths your brief gives you (plus append-only lines to `docs/ASSUMPTIONS.md` and
   `docs/NEEDS_HUMAN.md`). Other folders belong to other agents and are changing under you: never edit, move,
   format or "fix" them, and do not run repo-wide formatters. `ruff check <your paths>` only.
3. Other modules you depend on may not exist yet. Call them only through the `api.py` names agreed in CLAUDE.md or in
   your brief, imported lazily inside functions, and degrade gracefully (sensible fallback) if the import fails.
   In your tests, monkeypatch those calls. Do not wait for anyone.
4. Tests: write them alongside the code, run only your own (`cd /home/user/agora/services && .venv/bin/pytest tests/<name> -q`).
   No network, no real credentials, no paid services, no deploys, in tests or anywhere else. External APIs go behind a
   small client class with a fake. If you need a Python package that is missing, `cd services && .venv/bin/pip install <pkg>`
   and name it in your final reply (do not edit pyproject.toml).
5. Commit early and often with `/home/user/agora/scripts/agent_commit.sh "<type>(<scope>): <summary>" <your paths...>`
   (it commits only those paths, on a work branch, and never pushes). First commit within 15 minutes. Never use git directly to
   add, commit, stash, reset, checkout or push.
6. Make reasonable assumptions instead of asking; log each as one bullet in `docs/ASSUMPTIONS.md`
   (`- 2026-12-05 <area>: <assumption>`). Anything needing a human (credentials, accounts, payments, legal review)
   goes in `docs/NEEDS_HUMAN.md` the same way. Append with `cat >> file <<'EOF'`.
7. Write `README.md` in your module/folder: what it does, routes, `api.py` functions with signatures, events published
   and consumed, what is stubbed. Other agents will read it to integrate with you.
8. Hard stop: the UTC time in your brief. Check `date -u +%H:%M` regularly. Cut scope rather than overrun: build the
   core flow first, commit it green, then add depth. At the stop time your paths must be committed with passing tests.
9. Do not spawn other agents. Final reply, at most 150 words: what is built, test command and result, what is
   unverified or stubbed, what is left, and any change you need in the shared core.

Security and product rules that apply everywhere: members pass the one-time age check at sign-up
(`MemberHuman`, which also covers connect requests); only money, deal, contract and payout features need an adult
account (`AdultHuman`), and no age is stated anywhere outside Terms/Privacy; AI agents are always labelled and never act for a
human without approval (`require_human`); user/agent/web text is untrusted (never in an LLM system prompt); check
membership/ownership on every route (no IDOR); never log secrets or private content; block/report must be honoured
(`moderation.api.is_blocked`); money and legal features must say what they are not (not a patent, not legal advice,
no custody of funds).
