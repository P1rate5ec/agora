# Realm changes for account security (recovery codes, two-step sign-in, passkeys, sign-in alerts)

`agora-realm.json` has these settings for a fresh import. Keycloak imports the file only once, so a server that already
runs gets them from two scripts (idempotent; both the test-server and the small-server installer run them, on every
install and update):

- `infra/keycloak/apply_signin.py`: the sign-in rules below (steps 1 to 3), read from `agora-realm.json`. `--check` only
  says what differs. Users, passwords, factors, clients and mail settings are not touched.
- `infra/deploy/test-server/security-realm.sh`: calls it, then does steps 4 and 5 and the theme, mail and lockout settings.

```sh
cd infra && deploy/test-server/security-realm.sh                                  # everything; or only the sign-in rules:
KC_ADMIN_USER=... KC_ADMIN_PASSWORD=... keycloak/apply_signin.py --check          # exit 1 when something differs
KC_ADMIN_USER=... KC_ADMIN_PASSWORD=... keycloak/apply_signin.py
```

Checked on real Keycloak 26.8.4 and 26.8.2, on a fresh import and on a realm of the earlier file: `docs/TESTING.md` "Sign-in rules".

## 1. The second step, on every way in

| Way in | Member | Staff (`admin`, `moderator`) |
|---|---|---|
| E-mail and password | the second step they have: app, security key, passkey or recovery code | security key or app, always |
| Saved passkey | nothing more: the passkey is both steps | security key or app as well |
| Google, Apple, ORCID | as after a password | security key or app, always |
| Password reset | as after a password, after the mail and before the new password | security key or app, always |

- A reset never removes or replaces a factor. Someone who has none goes on without.
- A new account sets up an authenticator app at its first sign-in, whichever way in (`CONFIGURE_TOTP` default action), and
  confirms its e-mail address first when `verifyEmail` is on. An account without any factor is asked at its next sign-in.
- Staff without a factor do not get in and cannot set one up at sign-in: **set up the factor first, then give the role.** Another
  admin restores a staff member who lost it (admin console: take the role away, remove the lost credential, let them set
  up a new one, give the role back).
- Recovery codes are asked for in order; the page names the number.
- Wrong codes count towards the same temporary lockout as wrong passwords, during a reset too.

Flows: `agora-browser` (`agora-member-otp`, `agora-staff-mfa-*`), `agora-reset-credentials` (`agora-reset-member-step`,
`agora-reset-mfa-*`), `agora-post-broker` (`agora-post-broker-member-step`, `agora-post-broker-mfa-*`; every identity
provider's "Post login flow").

## 2. Pages after sign-in (required actions)

`VERIFY_EMAIL`, `UPDATE_PASSWORD`, `CONFIGURE_TOTP`, `webauthn-register`, `webauthn-register-passwordless`,
`CONFIGURE_RECOVERY_AUTHN_CODES`. The list in the realm file **replaces** Keycloak's own list, so a page that is missing
there is never shown, whatever other switch is on (`verifyEmail` needs `VERIFY_EMAIL`). The "Set up" buttons in Settings start
them with `kc_action`; Keycloak runs the sign-in flow first.

Where e-mail confirmation is on, an existing member whose address was never confirmed is asked to confirm it at the next
sign-in, so the server has to be able to send mail before the script runs. `small-server/accounts.sh` keeps
confirmation off while the server only has the mail catcher.

## 3. Authenticator apps, passkeys, session lengths

- Authenticator apps: SHA-1, 6 digits, 30 seconds, which every app supports (some ignore the algorithm in the QR code and
  then show codes that never match). Apps set up earlier with SHA-256 keep working: the algorithm is stored with each one.
  The code of the 30 seconds before and after is accepted (`otpPolicyLookAheadWindow` 1); a code works once.
- Passkeys: "Use a saved passkey" on the sign-in form, user verification required.
- Sessions: 30 minutes without use and 10 hours at most; with "Keep me signed in" 7 days without use and 30 days at most.
  Staff rights need a second step from the last 12 hours either way (`core/auth.py`).

Keycloak reads the `otpPolicy*` settings as one group: an update that sends only some of them sets the others to zero.
Send all of them (`apply_signin.py` does).

## Admin session for the steps below

```sh
KC=/opt/keycloak/bin/kcadm.sh
$KC config credentials --server http://localhost:8080 --realm master --user "$KC_ADMIN_USER" --password "$KC_ADMIN_PASSWORD"
R=agora
```

## 4. Sign-in and credential events (for sign-in alerts)

`enabledEventTypes` replaces the whole list, so send all of it. Expiration drops from 30 to 7 days (least data).

```sh
# REST: PUT /admin/realms/agora/events/config {...}  (kcadm: update events/config)
$KC update events/config -r $R -b '{
  "eventsEnabled": true, "eventsExpiration": 604800,
  "eventsListeners": ["jboss-logging"],
  "enabledEventTypes": ["REGISTER","LOGIN","LOGIN_ERROR","UPDATE_EMAIL","VERIFY_EMAIL","DELETE_ACCOUNT","UPDATE_PROFILE",
    "IDENTITY_PROVIDER_LINK_ACCOUNT","UPDATE_TOTP","REMOVE_TOTP","UPDATE_CREDENTIAL","REMOVE_CREDENTIAL","UPDATE_PASSWORD"] }'
```

Routing: the realm has no webhook listener yet (only `jboss-logging`; see README "Events webhook"). Once the webhook SPI
is installed, add its provider id to `eventsListeners` above (keep `jboss-logging`); REGISTER and these events then go
to `POST /v1/account/keycloak/events` together. Listeners receive every event; `enabledEventTypes` only picks what is
stored. Until then no sign-in alerts are sent (the API still works; it just never hears about sign-ins).
The webhook must not forward more than the event JSON; the API keeps only a coarse browser/OS and a salted hash of the
IP /24 (IPv4) or /48 (IPv6).

## 5. Service-account client for the API (sessions list, sign out, credential status)

```sh
$KC create clients -r $R -b '{"clientId":"agora-security","name":"Agora API: account security (service account)",
  "enabled":true,"publicClient":false,"standardFlowEnabled":false,"directAccessGrantsEnabled":false,
  "serviceAccountsEnabled":true,"secret":"'"$KC_AGORA_SECURITY_CLIENT_SECRET"'"}'
$KC add-roles -r $R --uusername service-account-agora-security --cclientid realm-management --rolename view-users --rolename manage-users
# Keycloak 26.x admin API only accepts tokens whose audience is the admin API: add the built-in client scope
# kc-admin-api as a DEFAULT scope of the client (without it every admin call is 401 "Expected audience not available").
CID=$($KC get clients -r $R -q clientId=agora-security --fields id --format csv --noquotes)
SID=$($KC get client-scopes -r $R --fields id,name --format csv --noquotes | awk -F, '$2=="kc-admin-api"{print $1}')
$KC update clients/$CID/default-client-scopes/$SID -r $R
# REST: GET /clients?clientId=agora-security -> id; GET /clients/{id}/service-account-user -> user id;
#       GET /clients?clientId=realm-management -> rm id; GET /clients/{rm id}/roles/view-users (and manage-users);
#       POST /users/{user id}/role-mappings/clients/{rm id} [role reps]
```

`manage-users` is needed to end sessions (`DELETE /admin/realms/agora/sessions/{id}`, `POST /users/{id}/logout`); it
is broad, so keep the secret only in the API's env. API env: `AGORA_KEYCLOAK_ADMIN_URL=http://keycloak:8080`,
`AGORA_KEYCLOAK_ADMIN_REALM=agora`, `AGORA_KEYCLOAK_ADMIN_CLIENT_ID=agora-security`,
`AGORA_KEYCLOAK_ADMIN_CLIENT_SECRET=<same secret>`. Unset URL = the API uses its in-memory fake in development; in production every call fails (and is retried).

## 6. Check

`keycloak/apply_signin.py --check` says 0 differences, and by hand:

1. A new member sets up an authenticator app; the next sign-in asks for its code, with "Try another way" once there are
   recovery codes or a key. "Forgot password?" asks for the same code after the mail.
2. Admin and moderator accounts: a security key or app code on every way in.
3. `GET /v1/security/overview` lists the credentials; a sign-in from a new browser creates a "New sign-in" notification.

## Browser sign-in only

No client in realm `agora` takes a username and password directly (`directAccessGrantsEnabled` is false on all of them,
Keycloak's built-in `admin-cli` included), so every member goes through `agora-browser`. Nothing in this repository uses
the direct grant in this realm; the admin scripts sign in to the **master** realm, whose own `admin-cli` is unchanged.
A fresh import has it; `deploy/test-server/security-realm.sh` applies it to a running realm. By hand:

```sh
$KC get clients -r $R --fields id,clientId,directAccessGrantsEnabled      # every "true" needs the next line
$KC update clients/<id> -r $R -s directAccessGrantsEnabled=false
```

Checked on a throwaway Keycloak 26.8.2 with this realm file (`services/tests/live/test_keycloak_live.py`).

## If the admin API refuses the agora-security token (401)

Solved on the test server (2026-12-07): Keycloak logged "Failed to verify identity token: Expected audience not
available in the token". The fix is the `kc-admin-api` default client scope in step 5 (already in agora-realm.json for
fresh imports). A master-realm client is NOT needed: it failed the same way. `AGORA_KEYCLOAK_ADMIN_TOKEN_REALM` stays
available but should be left empty.

## Two-step sign-in required for members (the founder, 2026-12-10)

`CONFIGURE_TOTP` is a default required action (realm JSON and `deploy/test-server/security-realm.sh`): every new
member sets up an authenticator app at first sign-in, and existing members without one are asked at their next
sign-in. After that every way in asks for the second step (step 1). On the test server the
automated walk accounts (weblive-*, e2e-*, persona-*) are exempt so the walks can sign in.
