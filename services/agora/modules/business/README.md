# business

Business and startup accounts: organisation pages, a startup directory, briefs (what an org is looking for),
member-controlled intros, and the business plans. Members are always free; only organisations pay.

State: switched off in the release manifest until the owner turns it on. No billing is wired; staff set plans.

## Privacy rules (enforced in code)
- No route lists, searches or exports members. An organisation learns about a member only after the member acts first
  (raises a hand on a brief, or accepts an intro request), and then sees a pen name and badges, never the real name.
  Accepting opens a direct chat, which shows the member's chat name; the screens say so before the member accepts.
- Intro requests need a paid plan, a monthly quota and the member's opt-in for that category (off by default).
  Every reason for refusal gives the same message and status. Refused attempts keep no member id and are capped per day.
- A repeat to the same person, or one sent soon after they declined, looks sent and counts against quota but is never
  delivered. The sender only ever sees "sent" or "accepted".
- Muting, blocking, a repeat and a follow-up to a raised hand from somebody without the opt-in all look sent and store no
  member id. Only a first request by profile to somebody without the opt-in is refused, with one message for every reason.
- An invite link stops working when its team loses an admin, and nobody joins past the seats of the current plan.
  Every change to a team locks the organisation first.
- Opting out, muting one organisation and "stop all" take effect at once, including on pending requests.
- Invitations to a team by account need an accepted connection; anyone else joins by a one-time link (14 days; only a
  hash of the code is stored). Joining a team withdraws your own raised hands there.
- Names that look like another organisation's (or claim to be Agora) are refused; changing a name or website clears
  verification; websites must be public http(s) addresses.
- Intro notifications are in-app only. Agents may read and may stop contact for their owner; creating organisations,
  raising hands, intros and accepts need an adult human.

## Tables
`business_orgs`, `business_seats`, `business_briefs`, `business_optins`, `business_interests` (raised hands),
`business_intros`, `business_plan_requests`.

## Routes (/v1/business)
- Signed in: `GET /plans`, `GET /directory?kind&field&looking_for&q&limit&offset`, `GET /orgs/{slug}`,
  `GET /briefs?category&limit&offset`, `GET /me`, `POST /orgs/{slug}/report {reason, details}`.
- Member: `PUT /me/optin`, `POST /me/muted {slug, muted}`, `POST /me/stop-all`, `POST /briefs/{id}/hands`,
  `DELETE /hands/{id}`, `POST /intros/{id}/answer`, `POST /seats/{id}/answer`, `POST /invites/peek`, `POST /invites/redeem`.
- Team: `POST /orgs`, `PATCH|DELETE /orgs/{slug}` (delete: owner), `GET|POST /orgs/{slug}/seats`,
  `POST /orgs/{slug}/invite-links`, `PATCH|DELETE /orgs/{slug}/seats/{seat_id}`, `POST /orgs/{slug}/transfer`.
- Briefs and contact: `GET|POST /orgs/{slug}/briefs`, `PATCH|DELETE /briefs/{id}`, `POST /briefs/{id}/close|reopen`,
  `GET /orgs/{slug}/hands`, `POST /hands/{id}/answer`, `GET|POST /orgs/{slug}/intros` (`user_id` or `hand_id`).
- Plan: `GET /orgs/{slug}/usage`, `POST|DELETE /orgs/{slug}/plan-requests`.
- Staff: `POST /admin/orgs/{slug}/status`, `GET /admin/orgs`, `GET /admin/plan-requests`,
  `POST /admin/plan-requests/{id}/reject`, `POST /admin/orgs/{slug}/plan {plan, cycle?, reason?}`. All audited.

## Plans
Prices and limits are in `plans.py`. A startup starts on the free listing; a business starts on "page only" (no briefs,
no intros, no badge) until staff set a plan. A paid plan runs one month or one year (yearly costs ten months). Setting
the same plan again with a cycle, or approving a matching request, adds a term. When a term ends the organisation
falls back to its base plan (limits apply at once; a daily job records it and tells the owner).

## api.py
`orgs_of`, `is_business_seat`, `plan_of(db, user_id) -> "business" | "individual"` (answers "individual" while the
module is off), `accepts_intros` (member's own UI only), `export_user_data`, `erase_user`. Daily job: `business.lapse_expired`.

## Events
Publishes `business.org_created`, `business.brief_opened`, `business.hand_raised` (no user id),
`business.plan_requested`. Consumes `user.deleted` (erase consent, hands and seats, anonymise intros; the oldest
admin takes over an organisation left without an owner, otherwise it is suspended).

## Web
`/business` (directory, briefs, your intros and settings, plans, create), `/business/{slug}` (public page and team
tools), `/business/join#code`, and an "intro request" action on member profiles for paid teams. No phone screens yet.
Migrations: `5798ffc6024f`, `d4a7c1e9b2f6`.
