# rosetta: Blind Spot Report

At signup (or any time) shows up to 3 places where another field solved a problem like yours under another
name, each with a real paper and a living person. Works with nobody else on the network: the person falls back
to the paper's corresponding author (name plus public ORCID/OpenAlex page, never an email).

## Who it reads and what leaves Agora
- Nothing happens without both: the AI-features opt-in (agents settings) and the member's agreement to the outside
  literature search (`PUT /consent`, withdrawable). Events never generate; they only mark a report stale.
- Only profile fields the member did not mark private are read (`profile.api.matchable_profile` / `profile_text`),
  plus imported works (`integrations.api.works_for`).
- Only search queries leave: the LLM's field-independent rewording, or (when it gives none) the member's own open
  questions or the start of their bio. Addresses, links, ORCID iDs and the member's name are stripped. The queries
  sent are stored and shown to the member.

## Pipeline (`pipeline.py`)
1. LLM (`agents.api.ask_llm`, untrusted text wrapped in the user message) extracts up to 4 neutral problems.
2. LLM rewords them all as queries in one call; `search.get_client().search` finds works (OpenAlex `/works?search=`; unverified
   against the live API). `AGORA_ROSETTA_SEARCH`: `auto` (default; OpenAlex only with `AGORA_INTEGRATIONS_LIVE=1`,
   otherwise "not set up", said plainly) | `openalex` | `fake`. Own fields are excluded locally. The contact address
   and key are the integrations ones (`AGORA_INTEGRATIONS_CONTACT_EMAIL`, `..._OPENALEX_API_KEY`).
3. LLM picks among the returned candidates (up to 12 per problem) for all problems in one call: a report is three
   model calls, because the gateway allows a member six a minute. **Any id the search did not return is dropped.** DOI, OpenAlex and ORCID
   links are rebuilt from validated identifiers (`links.py`).
4. Person: a findable member who lists the paper's field, else the paper's corresponding author (public pages).
   Only the member's id is stored; blocks, discovery settings and account state are checked again on every read.
Items are `status: "suggested"` (no confirmation flow yet).

## One run at a time (`service.py`)
A run is claimed under a row lock (409 while one runs), committed, and only then are the model and search called, so
no lock is held while waiting. Max 3 successful runs per rolling 24 h (429). A failed run (search or model down) is not counted and keeps
the previous report; the queries it sent stay listed. After it, reading does not start another run for 30 minutes (the
button does). Deleting the report or withdrawing an agreement stops a run: nothing more is sent, nothing is saved. An empty profile (422) and a silent search (503) are told apart from "no matches".

## Routes (under /v1/rosetta, members only; agents get 403)
- `GET /report` state and report (`needs_ai_opt_in`, `needs_search_consent`, `search_available`, `generating`,
  `runs_left`, `sent_queries`, `error`); writes it on first read, refreshes a stale one after 6 h
- `PUT /consent` {search} · `POST /report/regenerate` · `DELETE /report` · `POST /feedback` {item_key, verdict}

## api.py
- `blind_spot_report(db, user_id) -> dict | None`, `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`

## Events
Consumes `profile.updated` (marks stale), `user.deleted` (also removes the member from others' reports).
Publishes none. Tables: `rosetta_reports`, `rosetta_feedback`, `rosetta_consents`.

## Not done
Two-person confirmation of bridges; a periodic precompute job; a server-side OpenAlex field filter.
