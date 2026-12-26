# blindvalidation: Blind Validation

A team seals its prediction. An independent lab runs an agreed protocol without knowing it. Both open together, and the
outcome is published whatever it is. Paid (through escrow) or unpaid.

**Payment rule:** the lab is paid on **valid submission** of a result that follows the agreed protocol (right protocol
hash, before the deadline, funded deal), **never on whether the prediction was right**. The escrow milestone's check is
`seal_unsealed` on the prediction seal, which this module releases only when a valid result arrives. A price of 0 is an
unpaid study: no deal, no money module needed. Paid studies are refused while escrow is off.

**Feature flag:** `AGORA_FLAG_BLINDVALIDATION=1` (off by default). Every action needs an adult human (`AdultHuman`);
AI agents may only read. Universities often require formal service agreements: legal review needed before launch.

## Who holds the key to the prediction (`custody`)
- `agora`: the server encrypts it (seal module, server-side, not end to end) and opens it by itself with the result.
- `team`: the browser encrypts it (AES-256-GCM, 12-byte IV first, AAD `agora-blindvalidation/v1|prediction`). The server
  holds ciphertext and `commitment` = hex HMAC-SHA256(salt, `agora-vault/v2|commit|` + plaintext). The opening key is
  base64(32-byte key + 32-byte salt). The result then waits (`result_in`) and stays hidden from the team until the team
  opens. After 7 days it opens anyway and the record says the prediction was withheld; the team may still open late.

The web client pads and salts the contents before they are sealed. The lab never sees the prediction's seal id, hash
or size; protocol and result are encrypted on the server.

## States
`draft -> prediction_sealed -> lab_invited -> lab_accepted -> protocol_sealed -> protocol_agreed -> [result_in] -> opened`
- Lab declines, team withdraws the invitation, 14 days without an answer, or the lab leaves before the protocol is
  agreed: back to `prediction_sealed` (same lab cannot be asked twice; the prediction can no longer be replaced).
- `cancelled`: by the team, until the experiment starts. `withdrawn`: by the lab, with a reason. `expired`: no result by
  the deadline (default 60 days after agreement). Funded money goes back in all three; `payment_state` says how far it is.
- `opened`: each side adds its reading (held / did not hold / unclear). Published when both agree, else by itself after
  14 days. Neither side can stop it; both accept this when they create or accept a study.

## Routes (`/v1/blindvalidation`; outsiders get 404 on every study route)
`GET /options`, `GET|POST /studies`, `GET /studies/{id}`, and under `/studies/{id}`: `POST prediction`,
`GET lab-candidates?q=`, `POST lab`, `lab/accept`, `lab/decline`, `lab/withdraw-invitation`, `lab/withdraw`, `cancel`,
`deadline`, `POST|GET protocol`, `POST protocol/agree`, `protocol/request-changes`, `fund`, `result`, `open`,
`GET opened`, `POST reading`, `publish`. Published records: `GET /public`, `GET /public/{id}` (no price or payment).
`protocol/agree` names the text and the date the lab read, and is refused when either changed. Each study carries `your_role`, `waiting_on` and `actions` (exactly what the viewer can do now).

## Independence (`people.py`)
A lab may not be connected to the team, share or have shared a group with it, or share co-authors. A block, a closed
account and similar all read "is not available for this study". Checked at the invitation and again when the lab accepts.

## Code
`service.py` draft to protocol and money, `opening.py` result, opening, publication, `lifecycle.py` leaving, job, escrow
events, deletion, `views.py` what each side sees, `people.py`, `common.py`.

## api.py
`study_status(db, study_id)` (no permission check), `lab_conflicts(db, team_id, lab_id)`, `advance_due(db, now=None)`
(job, every 15 minutes), `export_user_data`, `delete_user_data`, `PAYMENT_RULE`.

## Events
Publishes `blindvalidation.` + `created|prediction_sealed|lab_invited|lab_declined|invitation_withdrawn|invitation_expired|
lab_accepted|lab_withdrew|protocol_sealed|protocol_changes_requested|protocol_agreed|result_in|opened|published|cancelled|
withdrawn|expired` (ids and state only). Consumes `user.deleted`, `escrow.funded`, `escrow.cancelled`.

## Limits
Agora does not check a lab's accreditation or whether the experiment was done well: a poor result is a matter for the
escrow dispute path. With custody `agora`, whoever operates the server and its key could read the prediction.
