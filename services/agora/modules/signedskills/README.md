# signedskills

Skills (short instructions for AI assistants) written and approved by verified experts: signed with Ed25519 by their
author, countersigned by Agora after passing their tests in a locked room, and installable only while every check holds.
A signature shows who vouches for a text. It is not a safety guarantee.

## How it works
- **Package** (`packages.py`): name, description, what changed, instructions, optional tool descriptions, 1 to 20 tests
  `{name, input, expect: {contains, not_contains, regex, max_chars}}`, plus version number and skill id. Every test has
  at least one check and at least one test says what a good answer contains. Patterns run in a separate process with a
  time limit (`regexbox.py`). Stored with SHA-256 over canonical JSON (sorted keys, compact, ASCII, no fractions).
- **Who may write and endorse** (`service.expert_evidence`): works confirmed through ORCID (`integrations.api.works_for`,
  `unverified` is False) or a moderator-confirmed career badge. Claimed works and an ORCID sign-in alone do not count.
- **What is signed** (`crypto.py`): `agora-skill-signature/v2\n` + canonical JSON of `{role, skill_id, name, version,
  author_id, signer_id, sha256}`; role is `author`, `endorse` or `agora`. Agora's statement also covers the author's key
  and signature, the test totals, its key id and the time. The web builds these bytes itself.
- **Member keys** (`keys.py`): the private key stays with the member. Registering needs a signature by the new key;
  replacing needs a sign-in within the last five minutes; the member is notified. History is kept: a replaced or retired
  key's signatures stay valid, a key reported stolen withdraws every skill it signed and removes its endorsements.
- **Agora's key** (`agora_key.py`): `AGORA_SKILL_SIGNING_KEY` (base64 32-byte seed). Production without it refuses to
  publish and says so; drafts are kept. Elsewhere a fixed development key is used. To rotate, put the old PUBLIC key in
  `AGORA_SKILL_PUBLIC_KEYS` (comma separated) and set the new seed. Installs signed with a key that is no longer listed
  show as paused; `GET /key-health` (admin) and the hourly job `signedskills.check_signing_key` report it. Running a
  skill's tests again signs it with the current key.
- **Automatic text check** (`scanner.py`): looks for wording aimed at the assistant's rules, secrets, permissions or
  approvals in every text field, also through odd spacing, look-alike letters, hidden characters and encodings. A high
  finding stops publication; in test questions it is only a remark. It is an aid, not proof that a text is safe. Scope
  and permission entries in tool descriptions are shown but never granted.
- **Tests** (`runner.py`): `agents.api.ask_llm` with no tools and no network; skill text goes into messages, never the
  system prompt. A run works about 20 seconds per request and goes on with the next one. An unpublished draft goes to an
  AI provider that is not confirmed zero-retention only with the author's consent. AI switched off, busy or out of budget
  is reported to the author and never counted against the skill. The results a version was published with are frozen; later
  runs are kept separately.
- **Publishing**: author signature + all tests passed + clean text check => Agora countersigns, status `published`.
  Unpublished versions exist for their author only. Changing a published skill means a new version.
- **Installing** (`installs.py`): into a group (its admins) or onto one's own assistant; one version per skill per place,
  at most 10 skills per place. AI study rooms are not a place: they use each owner's own assistant.
  Updates are never automatic. People in charge are notified about new versions and
  withdrawals. A suspended author's skills pause.
- **Withdrawing** (`revocations.py`): by the author, by an admin (audited), after a stolen key, or when the author leaves.
  The text of a withdrawn version is shown to its author only. The list of withdrawn versions is available signed.
- **Export and deletion** (`api.py`): export has the member's texts, keys, signatures, installs. Deletion removes all of
  them; what stays is the withdrawal of each version that was public (id, hash, date, no name), and skills they put
  into a group, without their name.

## Routes (`/v1/signedskills`)
- Keys: `PUT|GET /keys/me`, `POST /keys/me/retire {compromised, key_id?}`, `GET /agora-key`, `GET /key-health` (admin).
- Skills: `POST /skills` (new, or a new version with `skill_id`), `GET /skills?q&limit&offset` (newest version of each),
  `GET /skills/mine`, `GET|PUT|DELETE /versions/{id}` (PUT and DELETE: unpublished only),
  `POST /versions/{id}/sign|test|publish|endorse|revoke`, `DELETE /versions/{id}/endorse`.
- Withdrawn: `GET /revocations`, `GET /revocations/signed`.
- Places: `GET /targets`, `POST /versions/{id}/install {target_kind: group|agent, target_id}`, `GET /installs`
  (all my places, or `?target_kind&target_id`), `POST /installs/{id}/update`, `DELETE /installs/{id}`.

## For other modules (`api.py`)
- `installed_skills(db, "group"|"agent", target_id) -> [{version_id, name, version, instructions, allowed_tools, granted_scopes,
  skill_id, install_id, sha256, untrusted_configuration}]`: only versions that pass every check now. For "agent" the id is
  the agent's own User id. `allowed_tools` and `granted_scopes` are always empty. Raises `FeatureUnavailable` while this
  module is off.
- `verify_version(db, version_id) -> {ok, status, why, ...}`, `export_user_data`, `delete_user_data`.

Events published: `signedskills.published`, `signedskills.revoked` (ids only). Consumed: `user.deleted`.
Notifications: `signedskills.update`, `signedskills.withdrawn`, `signedskills.endorsed`, `security.skill_key_changed`.
Uses, when present: `agents` (tests), `integrations` and `profile` (evidence, names), `passport` (a skill installed on an
agent is listed there), `moderation` (blocks, text filter).
