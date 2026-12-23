import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/mvp_models.dart' show NotificationPrefs;
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/auth/oidc_browser.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/screens/notification_settings.dart';
import 'package:zulip/agora/screens/privacy.dart';
import 'package:zulip/agora/screens/safety.dart';
import 'package:zulip/agora/screens/safety_people.dart';
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/timezones.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _privacy = {'appear_in_search': true, 'discoverable_by_email': false, 'search_engine_indexing': false,
  'show_online_status': true, 'read_receipts': true};

void main() {
  late FakeBackend fake;
  setUp(() => fake = FakeBackend());

  group('privacy switches', () {
    testWidgets('appear in search can be turned off; one switch is sent at a time', (tester) async {
      fake
        ..on('GET /v1/account/privacy', _privacy)
        ..on('PUT /v1/account/privacy', {..._privacy, 'appear_in_search': false});
      await tester.pumpWidget(screen(fake.services(), const PrivacyScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('privacy-appear_in_search')));
      check(fake.lastBody('PUT /v1/account/privacy')).deepEquals({'appear_in_search': false});
      check(tester.widget<SwitchListTile>(find.byKey(const Key('privacy-appear_in_search'))).value).isFalse();
    });

    testWidgets('a refused change goes back and says why', (tester) async {
      fake
        ..on('GET /v1/account/privacy', _privacy)
        ..routes['PUT /v1/account/privacy'] = (_) => http.Response('{}', 500);
      await tester.pumpWidget(screen(fake.services(), const PrivacyScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('privacy-read_receipts')));
      check(tester.widget<SwitchListTile>(find.byKey(const Key('privacy-read_receipts'))).value).isTrue();
      expect(find.textContaining("Couldn't save."), findsOneWidget);
    });

    testWidgets('a switch the server does not have is not shown; offline has a retry', (tester) async {
      fake.routes['GET /v1/account/privacy'] = (_) => throw const SocketException('offline');
      await tester.pumpWidget(screen(fake.services(), const PrivacyScreen()));
      await tester.pumpAndSettle();
      expect(find.textContaining("Can't reach Agora"), findsOneWidget);
      fake.on('GET /v1/account/privacy', {'read_receipts': true});
      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();
      expect(find.byType(SwitchListTile), findsOneWidget);
    });

    testWidgets('per-field visibility says who in plain words', (tester) async {
      fake
        ..on('GET /v1/profile/me', {'user_id': 'u1', 'visibility': {'bio': 'matches'}})
        ..on('PATCH /v1/profile/me', {'user_id': 'u1'});
      await tester.pumpWidget(screen(fake.services(), const VisibilityScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('vis-bio')));
      await tester.tap(find.text('Followers').last);
      await tester.pumpAndSettle();
      check(fake.lastBody('PATCH /v1/profile/me')).deepEquals({'visibility': {'bio': 'followers'}});
    });

    testWidgets('fits at twice the text size', (tester) async {
      fake
        ..on('GET /v1/account/privacy', _privacy)
        ..on('GET /v1/profile/me', {'user_id': 'u1'});
      await checkLargeText(tester, fake.services(), const PrivacyScreen());
      await checkLargeText(tester, fake.services(), const VisibilityScreen());
    });
  });

  group('notification delivery', () {
    Map<String, Object?> controls = {};
    void serve(Map<String, Object?> c) {
      controls = {'kinds': <String, Object?>{}, 'timezone': 'UTC',
        'email': {'address': 'me@example.org', 'digest_kinds': <String>[], 'opted_out': false}, ...c};
      fake
        ..routes['GET /v1/notifications/controls'] = ((_) => controls)
        ..routes['PUT /v1/notifications/preferences'] = ((r) {
          final b = fake.lastBody('PUT /v1/notifications/preferences');
          controls = {...controls, ...b, if (b['clear_quiet'] == true) ...{'quiet_start': null, 'quiet_end': null}};
          return controls;
        })
        ..routes['POST /v1/notifications/pause'] = ((_) => controls = {...controls, 'paused_indefinitely': true})
        ..routes['DELETE /v1/notifications/pause'] = ((_) => controls = {...controls, 'paused_indefinitely': false})
        ..on('POST /v1/notifications/test', {'devices': 0, 'sent': 0});
    }

    testWidgets('quiet hours: pick a time and a zone, save, turn off', (tester) async {
      usePhone(tester);
      serve({});
      await tester.pumpWidget(screen(fake.services(), const DeliveryScreen()));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('quiet-save')), findsNothing);
      await tapShown(tester, find.byKey(const Key('quiet-on')));
      check(count(fake, 'PUT /v1/notifications/preferences')).equals(0); // nothing saved until Save
      await tapShown(tester, find.byKey(const Key('quiet-start')));
      await tester.tap(find.byIcon(Icons.keyboard_outlined));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first, '9');
      await tester.enterText(find.byType(TextField).last, '30');
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('quiet-zone')));
      await tester.enterText(find.byKey(const Key('zone-search')), 'zurich');
      await tester.pumpAndSettle();
      await tester.tap(find.text('Zurich (Europe)'));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('quiet-save')));
      check(fake.lastBody('PUT /v1/notifications/preferences')).deepEquals(
        {'quiet_start': '21:30', 'quiet_end': '07:00', 'timezone': 'Europe/Zurich'});
      await tapShown(tester, find.byKey(const Key('quiet-on')));
      check(fake.lastBody('PUT /v1/notifications/preferences')).deepEquals({'clear_quiet': true});
      expect(find.byKey(const Key('quiet-save')), findsNothing);
    });

    testWidgets('turning quiet hours off fails: the switch stays on', (tester) async {
      serve({'quiet_start': '22:00', 'quiet_end': '07:00', 'timezone': 'Asia/Tokyo'});
      fake.routes['PUT /v1/notifications/preferences'] = (_) => http.Response('{}', 500);
      await tester.pumpWidget(screen(fake.services(), const DeliveryScreen()));
      await tester.pumpAndSettle();
      expect(find.text('Tokyo (Asia)'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('quiet-on')));
      check(tester.widget<SwitchListTile>(find.byKey(const Key('quiet-on'))).value).isTrue();
      expect(find.textContaining("Couldn't save."), findsOneWidget);
    });

    testWidgets('pause until turned back on, then resume', (tester) async {
      serve({});
      await tester.pumpWidget(screen(fake.services(), const DeliveryScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('pause-forever')));
      check(fake.lastBody('POST /v1/notifications/pause')).deepEquals({'duration': 'forever'});
      expect(find.textContaining('paused until you turn them back on'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('resume')));
      expect(find.byKey(const Key('pause-1h')), findsOneWidget);
    });

    testWidgets('e-mail digests can be stopped; a test says when no phone is set up', (tester) async {
      serve({});
      await tester.pumpWidget(screen(fake.services(), const DeliveryScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('email-opt')));
      check(fake.lastBody('PUT /v1/notifications/preferences')).deepEquals({'email_opt_out': true});
      await tapShown(tester, find.byKey(const Key('send-test')));
      await tester.pump(const Duration(seconds: 5));
      check(calls(fake)).contains('POST /v1/notifications/test');
    });

    testWidgets('fits at twice the text size', (tester) async {
      serve({'quiet_start': '22:00', 'quiet_end': '07:00'});
      await checkLargeText(tester, fake.services(), const DeliveryScreen());
    });

    test('the most specific choice wins, channel by channel, like on the server', () {
      final p = NotificationPrefs.fromJson({'defaults': {'in_app': true, 'push': true, 'email': true},
        'kinds': {'*': {'push': false}, 'feed': {'push': true, 'in_app': false}, 'feed.follow': {'in_app': true}}});
      check(p.isOn('chat.message', 'push')).isFalse();
      check(p.isOn('feed.follow', 'push')).isTrue();
      check(p.isOn('feed.follow', 'in_app')).isTrue();
      check(p.isOn('feed.mention', 'in_app')).isFalse();
      check(p.isOn('group_invite', 'email')).isTrue();
    });

    testWidgets('e-mail at once exists only for the kinds the server names, and keeps the other choices', (tester) async {
      var kinds = <String, Object?>{'connect_request': {'push': false}};
      var fails = false;
      Map<String, Object?> prefs() => {'kinds': kinds, 'defaults': {'in_app': true, 'push': true, 'email': false,
        'email_digest': false}, 'email_kinds': ['connect_request'], 'language': null, 'email_opt_out': false};
      fake
        ..routes['GET /v1/notifications/preferences'] = ((_) => prefs())
        ..routes['PUT /v1/notifications/preferences'] = ((_) {
          if (fails) return http.Response('{}', 500);
          kinds = (fake.lastBody('PUT /v1/notifications/preferences')['kinds']! as Map).cast();
          return prefs();
        });
      await tester.pumpWidget(screen(fake.services(), const NotificationPrefsScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('kind-connect_request')));
      final row = find.byKey(const Key('email-connect_request'));
      await tapShown(tester, row);
      check(fake.lastBody('PUT /v1/notifications/preferences')['kinds']).isA<Map<String, Object?>>()
        .deepEquals({'connect_request': {'push': false, 'email': true}});
      check(tester.widget<SwitchListTile>(row).value).isTrue();
      fails = true;
      await tapShown(tester, row);
      check(tester.widget<SwitchListTile>(row).value).isTrue(); // refused: as it was
      expect(find.textContaining("Couldn't save"), findsOneWidget);
      await tester.tap(find.byType(BackButton));
      await tester.pumpAndSettle();
      expect(find.text('In app · E-mail'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('kind-chat.message')));
      expect(find.text('Daily e-mail digest'), findsOneWidget);
      expect(find.text('E-mail at once'), findsNothing);
    });

    testWidgets('a server from before e-mail at once shows nothing new', (tester) async {
      fake
        ..on('GET /v1/notifications/preferences', {'kinds': <String, Object?>{}})
        ..on('GET /v1/notifications/controls', {'email': {'address': 'me@example.org', 'digest_kinds': ['chat']}});
      await tester.pumpWidget(screen(fake.services(), const NotificationPrefsScreen()));
      await tester.pumpAndSettle();
      expect(find.textContaining('at once'), findsNothing);
      await tapShown(tester, find.byKey(const Key('kind-connect_request')));
      expect(find.text('E-mail at once'), findsNothing);
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(screen(fake.services(), const DeliveryScreen()));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(find.byKey(const Key('email-body')), 200, scrollable: find.byType(Scrollable).first);
      expect(find.textContaining('at once'), findsNothing);
      expect(find.text('Language of the e-mail Agora sends'), findsNothing);
      expect(find.text('Stop all e-mail digests'), findsOneWidget);
    });

    testWidgets('mail language and stopping all e-mail, when the server has them', (tester) async {
      var c = <String, Object?>{'language': null, 'email': {'address': 'me@example.org', 'digest_kinds': <String>[],
        'notice_kinds': ['connect_request'], 'opted_out': false}};
      fake
        ..routes['GET /v1/notifications/controls'] = ((_) => c)
        ..routes['PUT /v1/notifications/preferences'] = ((_) => c = {...c,
          ...fake.lastBody('PUT /v1/notifications/preferences')});
      await tester.pumpWidget(screen(fake.services(), const DeliveryScreen()));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(find.byKey(const Key('email-body')), 200, scrollable: find.byType(Scrollable).first);
      expect(find.text('E-mail at once is on for 1 kind of notification.'), findsOneWidget);
      await tapShown(tester, find.byKey(const ValueKey('email-language-null')));
      await tester.tap(find.text('Français').last);
      await tester.pumpAndSettle();
      check(fake.lastBody('PUT /v1/notifications/preferences')).deepEquals({'language': 'fr'});
      expect(find.byKey(const ValueKey('email-language-fr')), findsOneWidget);
      await tester.pump(const Duration(seconds: 5)); // the first message leaves
      await tapShown(tester, find.byKey(const Key('email-opt')));
      expect(find.text('You will get no more e-mail, except security notices.'), findsOneWidget);
    });

    test('time zones: the guess matches the phone\'s offsets, or falls back to UTC', () {
      check(guessTimezone(offsetAt: (d) => Duration(hours: d.month == 7 ? 2 : 1))).equals('Europe/Berlin');
      check(guessTimezone(offsetAt: (_) => const Duration(hours: 5, minutes: 30))).equals('Asia/Kolkata');
      check(guessTimezone(offsetAt: (_) => const Duration(minutes: 7))).equals('UTC');
      check(timezoneLabel('America/Argentina/Buenos_Aires')).equals('Buenos Aires (America)');
      check(timeLeft(DateTime(2026, 1, 1, 13, 20), DateTime(2026, 1, 1, 10))).equals('3 h 20 min');
    });
  });

  group('safety', () {
    void people() => fake
      ..on('GET /v1/moderation/blocks', <Object>[])
      ..on('GET /v1/moderation/mutes', [{'user_id': 'u7', 'display_name': 'Noa'}])
      ..routes['GET /v1/moderation/restricts'] = ((_) => http.Response('{}', 500))
      ..on('DELETE /v1/moderation/mutes/u7', {'removed': true});

    testWidgets('muted people can be unmuted; one list failing leaves the others', (tester) async {
      people();
      await tester.pumpWidget(screen(fake.services(), const SafetyScreen()));
      await tester.pumpAndSettle();
      expect(find.text('Could not load this list.'), findsOneWidget);
      expect(find.text('You have not blocked anyone.'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('unmute-u7')));
      check(calls(fake)).contains('DELETE /v1/moderation/mutes/u7');
      expect(find.text('You have not muted anyone.'), findsOneWidget);
    });

    testWidgets('who can send requests, and the filtered ones', (tester) async {
      var prefs = <String, Object?>{'allow': 'everyone', 'outside': 'filter', 'limited': true};
      fake
        ..routes['GET /v1/moderation/contact-prefs'] = ((_) => prefs)
        ..routes['PUT /v1/moderation/contact-prefs'] = ((_) =>
          prefs = {...prefs, ...fake.lastBody('PUT /v1/moderation/contact-prefs')})
        ..on('GET /v1/requests/incoming', [{'id': 'r1', 'from_user_id': 'u5', 'to_user_id': 'u1', 'note': 'Hello'}])
        ..on('GET /v1/profile/u5', {'user_id': 'u5', 'display_name': 'Ira'})
        ..on('POST /v1/requests/r1/decline', {'id': 'r1'});
      await tester.pumpWidget(screen(fake.services(), const Scaffold(body: ContactSettings())));
      await tester.pumpAndSettle();
      expect(find.textContaining('Some members can only send you a request'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('allow-groups')));
      check(fake.lastBody('PUT /v1/moderation/contact-prefs')).deepEquals({'allow': 'groups', 'outside': 'filter'});
      await tapShown(tester, find.byKey(const Key('filtered-requests')));
      check(fake.last('GET /v1/requests/incoming').url.queryParameters).deepEquals({'folder': 'filtered'});
      expect(find.text('Ira'), findsOneWidget);
      fake.on('GET /v1/requests/incoming', <Object>[]);
      await tapShown(tester, find.byKey(const Key('filtered-decline-r1')));
      check(calls(fake)).contains('POST /v1/requests/r1/decline');
      expect(find.textContaining('No filtered requests.'), findsOneWidget);
    });

    testWidgets('fits at twice the text size', (tester) async {
      people();
      fake
        ..on('GET /v1/moderation/contact-prefs', {'allow': 'fields', 'outside': 'filter', 'limited': true})
        ..on('GET /v1/requests/incoming', [{'id': 'r1', 'from_user_id': 'u5', 'note': 'Hello there'}]);
      await checkLargeText(tester, fake.services(), const Scaffold(body: SafetyPeople()));
      await checkLargeText(tester, fake.services(), const Scaffold(body: ContactSettings()));
      await checkLargeText(tester, fake.services(), const FilteredRequestsScreen());
    });
  });

  group('data and account', () {
    testWidgets('export asks for a fresh sign-in when the server wants one; backing out stops there', (tester) async {
      fake
        ..on('GET /v1/account/me', {'user_id': 'u1', 'status': 'active'})
        ..routes['POST /v1/account/export'] = (_) => http.Response(
          '{"detail": {"code": "reauth_required", "message": "sign in again"}}', 401);
      final tokens = BrowserTokens()..failure = const SignInCancelled();
      final s = fake.services(tokenProvider: tokens, store: MemoryTokenStore()..values[deviceOwnerKey] = 'u1');
      await tester.pumpWidget(screen(s, const SettingsScreen()));
      await tester.pumpAndSettle();
      Future<void> export() async {
        await tapShown(tester, find.byKey(const Key('export-data')));
        await tester.tap(find.byKey(const Key('confirm-export')));
        await tester.pumpAndSettle();
        expect(find.textContaining('sign in again to download all your data'), findsOneWidget);
        await tester.tap(find.byKey(const Key('reauth-go')));
        await tester.pumpAndSettle();
      }
      await export();
      check(count(fake, 'POST /v1/account/export')).equals(1);
      tokens.failure = null;
      await export();
      check(tokens.freshSignIns).equals(2);
      check(count(fake, 'POST /v1/account/export')).equals(3); // asked, signed in, asked once more
      expect(find.textContaining('not fresh enough'), findsOneWidget);
    });

    testWidgets('take a break hides the account, then signs out here', (tester) async {
      fake.routes['POST /v1/account/deactivate'] = (_) => http.Response('{}', 500);
      final s = fake.services(store: MemoryTokenStore()..values[deviceOwnerKey] = 'u1');
      await tester.pumpWidget(screen(s, const SettingsScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('take-a-break')));
      await tester.tap(find.byKey(const Key('confirm-run')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Agora had a problem'), findsOneWidget); // still asking, still signed in
      check(await s.tokens.accessToken()).isNotNull();
      fake.on('POST /v1/account/deactivate', {'status': 'deactivated'});
      await tester.tap(find.byKey(const Key('confirm-run')));
      await tester.pumpAndSettle();
      check(await s.tokens.accessToken()).isNull();
      check(fake.chat.signOuts).equals(1);
    });
  });
}
