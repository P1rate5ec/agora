# Tickles, Settle It, Surveys & polls, Startups & business (phone)

Screens for four modules that are switched off on the server. Each one exists only while `GET /v1/features` lists its
module (`ModuleGate` in `widgets.dart`): the Tools tiles (`hub.dart`), every screen, and what a notification opens
(`links.dart`). Clients are in `api/`; shared files get one line each.

Never run on a device or simulator, or against a live backend; all tests use a fake server.

## Store rules
The app has no purchase button, price to pay or purchase link. Paid Agora-wide surveys, business plans and fees for a
Settle It runner are arranged on the Agora website, and the screens say so without a link. Group polls are free and can
be created and published here.

## What stays on the website
- Settle It: the fingerprint of a data file with a result, the published record page, anything about a fee.
- Surveys: Agora-wide surveys (writing, paying, closing, deleting), sponsored ads, raw data export, staff review.
  The phone can read the status and totals of one you own.
- Business: creating an organisation, its briefs, team, raised hands, intros sent, and plans.
- Tickles: editing, archiving or deleting a tickle, and admin removal.

## Tests
`flutter test test/agora/social`: request shapes against `web/src/lib/__tests__/fixtures/openapi.json`, each flow,
feature off, loading, empty and refusals, and every screen in dark and light with Flutter's accessibility guidelines and
at 320 px with twice the text size. New screens go in `test/agora/social/screens_test.dart`.
