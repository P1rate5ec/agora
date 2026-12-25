import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/app.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/screens/find_groups.dart';
import 'package:zulip/agora/screens/groups.dart';
import 'package:zulip/agora/screens/policy.dart';
import 'package:zulip/agora/screens/requests.dart';
import 'package:zulip/agora/screens/safety.dart';
import 'package:zulip/agora/screens/search.dart';
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/screens/support.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/vault/vault_keys.dart';

import 'fake_http.dart';

Widget host(AgoraServices s, Widget child) =>
  AgoraScope(services: s, child: MaterialApp(home: child));

List<String> calls(FakeBackend fake) => [for (final r in fake.requests) '${r.method} ${r.url.path}'];

void main() {
  group('account switched off or paused', () {
    testWidgets('an account set for deletion gets "Keep my account", not a wall of errors', (tester) async {
      var kept = false;
      final fake = FakeBackend();
      fake.routes['GET /v1/account/me'] = (_) => kept
        ? {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': true, 'status': 'active'}
        : {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': true, 'status': 'deactivated',
           'deactivated_at': '2026-12-19T10:00:00+00:00', 'deletion_scheduled_at': '2027-01-18T10:00:00+00:00'};
      fake.routes['POST /v1/account/me/cancel-deletion'] = (_) { kept = true; return {'status': 'active'}; };
      fake
        ..on('GET /v1/profile/onboarding', {'steps': <Object>[], 'completed': true})
        ..on('GET /v1/feed/home', {'statuses': <Object>[]});
      await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
      await tester.pumpAndSettle();
      expect(find.text('Your account is set to be deleted'), findsOneWidget);
      expect(find.textContaining('18 January 2027'), findsOneWidget);
      // Nothing else was asked of the server: every other route is refused for this account.
      check(calls(fake)).deepEquals(['GET /v1/account/me']);
      await tester.tap(find.byKey(const Key('keep-account')));
      await tester.pumpAndSettle();
      check(calls(fake)).contains('POST /v1/account/me/cancel-deletion');
      expect(find.text('Your account is set to be deleted'), findsNothing);
      expect(find.text('Home'), findsWidgets);
    });

    testWidgets('a switched-off account is switched back on with reactivate', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true, 'status': 'deactivated',
          'deactivated_at': '2026-12-19T10:00:00+00:00'})
        ..on('POST /v1/account/reactivate', http.Response('{"detail":"boom"}', 500));
      await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
      await tester.pumpAndSettle();
      expect(find.text('Your account is switched off'), findsOneWidget);
      await tester.tap(find.byKey(const Key('keep-account')));
      await tester.pumpAndSettle();
      check(calls(fake)).contains('POST /v1/account/reactivate');
      // A failure is said in plain words and the screen stays.
      expect(find.textContaining("Couldn't keep your account"), findsOneWidget);
      expect(find.textContaining('500'), findsNothing);
      expect(find.text('Your account is switched off'), findsOneWidget);
    });

    testWidgets('an account paused by Agora says so, gives no reason, and offers only sign out', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true, 'status': 'pending', 'age_hold': true});
      await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
      await tester.pumpAndSettle();
      expect(find.text('Your account is paused'), findsOneWidget);
      expect(find.byKey(const Key('keep-account')), findsNothing);
      expect(find.byKey(const Key('paused-sign-out')), findsOneWidget);
      expect(find.textContaining(RegExp(r'\bage\b|\b1[38]\b')), findsNothing);
    });

    test('account state fields are read from GET /account/me', () {
      final a = AgoraAccount.fromJson({'user_id': 'u', 'display_name': 'A', 'status': 'active'});
      check(a.isDeactivated).isFalse();
      check(a.ageHold).isFalse();
      check(AgoraAccount.fromJson({'user_id': 'u', 'deletion_scheduled_at': '2027-01-01T00:00:00Z'}).isDeactivated)
        .isTrue();
    });
  });

  testWidgets('delete account: says 30 days and how to undo; signs out but keeps the vault key', (tester) async {
    final fake = FakeBackend()
      ..on('DELETE /v1/account/me', {'deleted': false, 'scheduled': true,
        'deletion_scheduled_at': '2027-01-18T10:00:00+00:00'})
      ..on('DELETE /v1/notifications/devices', {'deleted': 0});
    final store = MemoryTokenStore();
    final s = fake.services(store: store);
    await store.write(deviceOwnerKey, 'u1');
    await store.write(VaultKeys.keyFor('u1'), 'c2VlZA==');
    await tester.pumpWidget(host(s, const SettingsScreen()));
    await tester.scrollUntilVisible(find.text('Delete my account'), 100);
    await tester.ensureVisible(find.text('Delete my account'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete my account'));
    await tester.pumpAndSettle();
    expect(find.textContaining('After 30 days it is deleted for good'), findsOneWidget);
    expect(find.textContaining('Keep my account'), findsOneWidget);
    expect(find.textContaining('cannot be undone'), findsNothing);
    await tester.tap(find.byKey(const Key('confirm-delete')));
    await tester.pumpAndSettle();
    check(calls(fake)).contains('DELETE /v1/account/me');
    check(fake.chat.signOuts).equals(1);
    // If the member keeps the account within the 30 days, the vault must still open.
    check(await store.read(VaultKeys.keyFor('u1'))).equals('c2VlZA==');
  });

  testWidgets('notification settings say when push is not set up on this phone', (tester) async {
    final fake = FakeBackend()..on('GET /v1/notifications/preferences', {'kinds': <String, Object?>{}});
    await tester.pumpWidget(host(fake.services(), const NotificationPrefsScreen()));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('push-not-set-up')), findsOneWidget);
  });

  testWidgets('community rules state no age', (tester) async {
    final fake = FakeBackend()..on('GET /v1/moderation/policy', {'summary': ['Be kind.'], 'minimum_age': 13});
    await tester.pumpWidget(host(fake.services(), const ModerationPolicyScreen()));
    await tester.pumpAndSettle();
    expect(find.text('Be kind.'), findsOneWidget);
    expect(find.textContaining(RegExp(r'\b1[38]\b|and over|adults')), findsNothing);
  });

  group('safety', () {
    testWidgets('blocked people can be unblocked', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/moderation/blocks', [{'blocked_id': 'u9', 'display_name': 'Rae'}])
        ..on('DELETE /v1/moderation/blocks/u9', {'ok': true})
        ..on('GET /v1/moderation/muted-words', <Object>[])
        ..on('GET /v1/moderation/reports/mine', <Object>[])
        ..on('GET /v1/moderation/me/actions', <Object>[]);
      await tester.pumpWidget(host(fake.services(), const SafetyScreen()));
      await tester.pumpAndSettle();
      expect(find.text('Rae'), findsOneWidget);
      await tester.tap(find.byKey(const Key('unblock-u9')));
      await tester.pumpAndSettle();
      check(calls(fake)).not((it) => it.contains('DELETE /v1/moderation/blocks/u9')); // asks first
      await tester.tap(find.byKey(const Key('confirm-run')));
      await tester.pumpAndSettle();
      expect(find.text('Rae'), findsNothing);
      check(calls(fake)).contains('DELETE /v1/moderation/blocks/u9');
    });

    testWidgets('mute a word for a week, then remove it', (tester) async {
      final words = <Map<String, Object?>>[];
      final fake = FakeBackend()..on('GET /v1/moderation/blocks', <Object>[]);
      fake
        ..routes['GET /v1/moderation/muted-words'] = ((_) => words)
        ..routes['POST /v1/moderation/muted-words'] = (_) {
          words.add({'id': 'w1', 'phrase': 'crypto', 'expires_at': '2026-12-26T00:00:00Z'});
          return words.last;
        }
        ..routes['DELETE /v1/moderation/muted-words/w1'] = (_) { words.clear(); return {'removed': true}; };
      await tester.pumpWidget(host(fake.services(), const SafetyScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Muted words'));
      await tester.pumpAndSettle();
      expect(find.text('No muted words.'), findsOneWidget);
      await tester.tap(find.byKey(const Key('mute-add'))); // empty: nothing is sent
      await tester.pumpAndSettle();
      check(calls(fake)).not((it) => it.contains('POST /v1/moderation/muted-words'));
      await tester.enterText(find.byKey(const Key('mute-phrase')), ' crypto ');
      await tester.tap(find.text('Until I remove it'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('7 days').last);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('mute-add')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/moderation/muted-words')).deepEquals({'phrase': 'crypto', 'duration': '7d'});
      expect(find.text('crypto'), findsOneWidget);
      expect(find.textContaining('Until 2026-12-2'), findsOneWidget);
      await tester.tap(find.byTooltip('Remove'));
      await tester.pumpAndSettle();
      expect(find.text('No muted words.'), findsOneWidget);
    });

    testWidgets('own reports show status; a decision can be appealed once', (tester) async {
      var appealed = false;
      final fake = FakeBackend()
        ..on('GET /v1/moderation/blocks', <Object>[])
        ..on('GET /v1/moderation/muted-words', <Object>[])
        ..on('GET /v1/moderation/reports/mine', [{'id': 'r1', 'kind': 'post', 'reason': 'spam',
          'status': 'resolved', 'outcome': 'content_removed', 'created_at': '2026-12-01T00:00:00Z'}]);
      fake
        ..routes['GET /v1/moderation/me/actions'] = ((_) => [{'id': 'a1', 'kind': 'remove_content',
          'reason': '', 'active': true, 'reason_category': 'spam', 'created_at': '2026-12-02T00:00:00Z',
          'appeal': appealed ? {'id': 'ap1', 'status': 'open', 'decision_note': null} : null}])
        ..routes['POST /v1/moderation/actions/a1/appeal'] = (_) { appealed = true; return {'id': 'ap1'}; };
      await tester.pumpWidget(host(fake.services(), const SafetyScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.text('My reports'));
      await tester.pumpAndSettle();
      expect(find.text('Post: Spam'), findsOneWidget);
      expect(find.textContaining('Resolved · Content removed'), findsOneWidget);
      await tester.tap(find.text('Decisions'));
      await tester.pumpAndSettle();
      expect(find.text('Remove content'), findsOneWidget);
      await tester.tap(find.byKey(const Key('appeal-a1')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('appeal-text')), 'It was a real question.');
      await tester.tap(find.byKey(const Key('appeal-send')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/moderation/actions/a1/appeal')).deepEquals({'text': 'It was a real question.'});
      expect(find.textContaining('Appeal: Open'), findsOneWidget);
      expect(find.byKey(const Key('appeal-a1')), findsNothing);
    });

    testWidgets('sessions: this one cannot be ended here; another can', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/security/sessions', {'items': [
          {'id': 's1', 'device': 'Agora on a phone', 'current': true, 'last_active_at': '2026-12-19T10:00:00Z'},
          {'id': 's2', 'device': 'Agora on the web', 'current': false, 'last_active_at': '2026-12-10T10:00:00Z'}]})
        ..on('DELETE /v1/security/sessions/s2', {'ended': true});
      await tester.pumpWidget(host(fake.services(), const SessionsScreen()));
      await tester.pumpAndSettle();
      expect(find.text('This session'), findsOneWidget);
      expect(find.byKey(const Key('end-s1')), findsNothing);
      await tester.tap(find.byKey(const Key('end-s2')));
      await tester.pumpAndSettle();
      check(calls(fake)).contains('DELETE /v1/security/sessions/s2');
    });
  });

  group('support', () {
    test('website links need a real address', () {
      check(webPage('/terms', base: '')).isNull();
      check(webPage('/terms', base: 'not a url')).isNull();
      check(webPage('/terms', base: 'https://app.agora.example/')!.toString()).equals('https://app.agora.example/terms');
      check(webPage('/help', base: 'https://agora.example/app')!.toString()).equals('https://agora.example/app/help');
    });

    testWidgets('lists tickets and legal links; a new message is checked before it is sent', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/support/tickets', {'items': [{'id': 't1', 'subject': 'Cannot link my feed', 'status': 'waiting'}]})
        ..on('POST /v1/support/tickets', {'id': 't2', 'subject': 'Export', 'status': 'open'});
      await tester.pumpWidget(host(fake.services(), const SupportScreen(webBase: 'https://app.agora.example')));
      await tester.pumpAndSettle();
      expect(find.text('Terms of Service'), findsOneWidget);
      expect(find.text('Privacy policy'), findsOneWidget);
      expect(find.text('Cannot link my feed'), findsOneWidget);
      expect(find.text('Agora replied'), findsOneWidget);
      await tester.tap(find.byKey(const Key('new-ticket')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('ticket-send')));
      await tester.pumpAndSettle();
      expect(find.text('Add a short subject.'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('ticket-subject')), 'Export');
      await tester.enterText(find.byKey(const Key('ticket-body')), 'short');
      await tester.tap(find.byKey(const Key('ticket-send')));
      await tester.pumpAndSettle();
      expect(find.text('Tell us a little more, at least a sentence.'), findsOneWidget);
      check(calls(fake)).not((it) => it.contains('POST /v1/support/tickets'));
      await tester.enterText(find.byKey(const Key('ticket-body')), 'My export never arrives.');
      await tester.tap(find.byKey(const Key('ticket-send')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/support/tickets')).deepEquals(
        {'category': 'account', 'subject': 'Export', 'body': 'My export never arrives.'});
      expect(find.text('Help and support'), findsOneWidget); // back on the list
    });

    testWidgets('without a website address no dead links are shown', (tester) async {
      final fake = FakeBackend()..on('GET /v1/support/tickets', {'items': <Object>[]});
      await tester.pumpWidget(host(fake.services(), const SupportScreen(webBase: '')));
      await tester.pumpAndSettle();
      expect(find.text('Terms of Service'), findsNothing);
      expect(find.textContaining('Nothing yet'), findsOneWidget);
    });

    testWidgets('a ticket shows the conversation and takes a reply', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/support/tickets/t1', {'id': 't1', 'subject': 'Feed', 'status': 'waiting', 'messages': [
          {'from_staff': false, 'body': 'It fails.'}, {'from_staff': true, 'body': 'Try again now.'}]})
        ..on('POST /v1/support/tickets/t1/reply', {'ok': true});
      await tester.pumpWidget(host(fake.services(), const TicketScreen(ticketId: 't1')));
      await tester.pumpAndSettle();
      expect(find.text('Agora support'), findsOneWidget);
      expect(find.text('Try again now.'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('ticket-reply')), 'Works, thanks');
      await tester.ensureVisible(find.byKey(const Key('ticket-reply-send')));
      await tester.tap(find.byKey(const Key('ticket-reply-send')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/support/tickets/t1/reply')).deepEquals({'body': 'Works, thanks'});
    });
  });

  group('search', () {
    testWidgets('waits for 3 letters, shows hits, opens a person', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/search', {'results': [
          {'type': 'people', 'id': 'u5', 'title': 'Dana', 'snippet': 'soil fungi'}]})
        ..on('GET /v1/profile/u5', {'user_id': 'u5', 'display_name': 'Dana'});
      await tester.pumpWidget(host(fake.services(), const SearchScreen()));
      await tester.enterText(find.byKey(const Key('search-box')), 'fu');
      await tester.pump(const Duration(milliseconds: 400));
      check(fake.requests).isEmpty();
      expect(find.textContaining('at least 3 letters'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('search-box')), 'fungi');
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      check(fake.last('GET /v1/search').url.queryParameters).deepEquals({'q': 'fungi', 'type': 'people', 'limit': '20'});
      expect(find.text('Dana'), findsOneWidget);
      expect(find.text('soil fungi'), findsOneWidget);
      await tester.tap(find.text('Questions'));
      await tester.pumpAndSettle();
      check(fake.last('GET /v1/search').url.queryParameters['type']).equals('questions');
      await tester.tap(find.text('Dana'));
      await tester.pumpAndSettle();
      check(calls(fake)).contains('GET /v1/profile/u5');
    });

    testWidgets('two Chinese, Japanese or Korean characters are a whole word and search', (tester) async {
      final fake = FakeBackend()..on('GET /v1/search', {'results': <Object>[]});
      await tester.pumpWidget(host(fake.services(), const SearchScreen()));
      for (final short in ['生', 'fu', '生 ']) {
        await tester.enterText(find.byKey(const Key('search-box')), short);
        await tester.pump(const Duration(milliseconds: 400));
      }
      check(fake.requests).isEmpty();
      for (final word in ['生態', 'かい', '생태', '\u{20000}\u{20001}']) {
        await tester.enterText(find.byKey(const Key('search-box')), word);
        await tester.pump(const Duration(milliseconds: 400));
        await tester.pumpAndSettle();
        check(fake.last('GET /v1/search').url.queryParameters['q']).equals(word);
      }
    });

    testWidgets('too many searches: the server\'s plain sentence, with a retry', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/search', http.Response(
          '{"detail":"You are searching very fast. Wait a moment and try again."}', 429));
      await tester.pumpWidget(host(fake.services(), const SearchScreen()));
      await tester.enterText(find.byKey(const Key('search-box')), 'fungi');
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(find.text("Couldn't search"), findsOneWidget);
      expect(find.text('You are searching very fast. Wait a moment and try again.'), findsOneWidget);
      expect(find.text('Try again'), findsOneWidget);
    });

    testWidgets('no hits says so', (tester) async {
      final fake = FakeBackend()..on('GET /v1/search', {'results': <Object>[]});
      await tester.pumpWidget(host(fake.services(), const SearchScreen()));
      await tester.enterText(find.byKey(const Key('search-box')), 'zzzz');
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(find.text('Nothing found. Try other words.'), findsOneWidget);
    });
  });

  group('requests', () {
    testWidgets('decline asks first; the note is private unless shared', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/requests/incoming', [<String, Object?>{
          'id': 'r1', 'from_user_id': 'u5', 'to_user_id': 'me', 'note': 'Hi', 'status': 'pending'}])
        ..on('GET /v1/requests/outgoing', <Object>[])
        ..on('GET /v1/requests/interviews', <Object>[])
        ..on('GET /v1/profile/u5', {'user_id': 'u5', 'display_name': 'Dana'})
        ..on('POST /v1/requests/r1/decline', {'id': 'r1', 'status': 'declined'});
      await tester.pumpWidget(host(fake.services(), const Scaffold(body: RequestsScreen())));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Decline'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      check(calls(fake)).not((it) => it.contains('POST /v1/requests/r1/decline'));
      await tester.tap(find.byTooltip('Decline'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('decline-note')), 'Different field');
      await tester.tap(find.byKey(const Key('decline-confirm')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/requests/r1/decline')).deepEquals({'note': 'Different field', 'share_note': false});
    });

    testWidgets('interviews come from the server, so they show on any device; rated ones are gone', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/requests/incoming', <Object>[])
        ..on('GET /v1/requests/outgoing', <Object>[])
        ..on('GET /v1/requests/interviews', [
          {'id': 'iv1', 'kind': 'pair', 'other_user_id': 'u5', 'other_display_name': 'Dana', 'my_rating_done': false},
          {'id': 'iv2', 'kind': 'pair', 'other_user_id': 'u6', 'other_display_name': 'Eli', 'my_rating_done': true}]);
      await tester.pumpWidget(host(fake.services(), const Scaffold(body: RequestsScreen())));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Interviews'));
      await tester.pumpAndSettle();
      expect(find.text('Dana'), findsOneWidget);
      expect(find.text('Eli'), findsNothing);
      expect(find.text('Rate fit'), findsOneWidget);
    });
  });

  group('groups', () {
    testWidgets('find a public group and ask to join with a note', (tester) async {
      var state = 'none';
      final fake = FakeBackend();
      fake
        ..routes['GET /v1/groups/explore'] = ((_) => {'groups': [
          {'id': 'g1', 'name': 'Bayes club', 'description': 'Priors and coffee', 'member_count': 1, 'my_state': state},
          {'id': 'g2', 'name': 'Mine', 'member_count': 4, 'my_state': 'member'}], 'total': 2})
        ..routes['POST /v1/groups/g1/join-requests'] = (_) { state = 'pending'; return {'id': 'jr1', 'status': 'pending'}; };
      await tester.pumpWidget(host(fake.services(), const FindGroupsScreen()));
      await tester.pumpAndSettle();
      expect(find.textContaining('1 member'), findsOneWidget);
      expect(find.text('You are a member'), findsOneWidget);
      expect(find.byKey(const Key('join-g2')), findsNothing);
      await tester.tap(find.byKey(const Key('join-g1')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('join-note')), 'I work on priors');
      await tester.tap(find.byKey(const Key('join-send')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/groups/g1/join-requests')).deepEquals({'note': 'I work on priors'});
      expect(find.text('Request sent'), findsOneWidget);
      expect(find.byKey(const Key('join-g1')), findsNothing);
    });

    testWidgets('pending invitations show on Groups and can be accepted', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/groups', <Object>[])
        ..on('GET /v1/groups/invites/mine', [{'id': 'i1', 'group_id': 'g3', 'group_name': 'Soil lab'}])
        ..on('POST /v1/groups/invites/i1/accept', {'ok': true});
      await tester.pumpWidget(host(fake.services(), const GroupsScreen()));
      await tester.pumpAndSettle();
      expect(find.text('Invitation to Soil lab'), findsOneWidget);
      await tester.tap(find.byKey(const Key('invite-accept-i1')));
      await tester.pumpAndSettle();
      check(calls(fake)).contains('POST /v1/groups/invites/i1/accept');
    });

    testWidgets('new group: needs a name; private unless listed on purpose', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/groups', <Object>[])
        ..on('GET /v1/groups/invites/mine', <Object>[])
        ..on('POST /v1/groups', {'id': 'g9', 'name': 'Soil lab'});
      await tester.pumpWidget(host(fake.services(), const GroupsScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('new-group')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('group-create')));
      await tester.pumpAndSettle();
      expect(find.text('Give the group a name.'), findsOneWidget);
      check(calls(fake)).not((it) => it.contains('POST /v1/groups'));
      await tester.enterText(find.byKey(const Key('group-name')), 'Soil lab');
      await tester.tap(find.byKey(const Key('group-create')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/groups')).deepEquals({'name': 'Soil lab', 'description': '', 'kind': 'study',
        'member_ids': <Object>[], 'visibility': 'private'});
      // Back on the list, which loads again.
      check(calls(fake).where((c) => c == 'GET /v1/groups').length).equals(2);
    });

    testWidgets('a failing invites call does not hide the member\'s groups', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/groups', [{'id': 'g1', 'name': 'Bayes club', 'member_count': 2}])
        ..on('GET /v1/groups/invites/mine', http.Response('{"detail":"boom"}', 500));
      await tester.pumpWidget(host(fake.services(), const GroupsScreen()));
      await tester.pumpAndSettle();
      expect(find.text('Bayes club'), findsOneWidget);
    });
  });
}
