import 'package:checks/checks.dart';
import 'package:flutter_checks/flutter_checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart' show LaunchMode;
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/appearance.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/features/feature_parts.dart' show launchModeFor;
import 'package:zulip/agora/features/launch_features.dart';
import 'package:zulip/agora/features/web_tools.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/screens/discover.dart';
import 'package:zulip/agora/screens/group_disputes.dart';
import 'package:zulip/agora/screens/group_rules.dart';
import 'package:zulip/agora/screens/profile_edit.dart';
import 'package:zulip/agora/screens/feedback.dart';
import 'package:zulip/agora/screens/support.dart' show webPage;
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/shell.dart';
import 'package:zulip/agora/theme.dart';
import 'package:zulip/agora/unread.dart';

import 'everything.dart';
import 'everything_more.dart';
import 'fake_http.dart';

const _suggestion = {'user_id': 'u2', 'display_name': 'Bob Reyes', 'why': 'Same methods'};

Future<AgoraServices> _show(WidgetTester tester, FakeBackend fake, Widget screen) async {
  final s = fake.services();
  await tester.pumpWidget(AgoraScope(services: s, child: MaterialApp(home: Scaffold(body: screen))));
  await tester.pumpAndSettle();
  return s;
}

Future<void> _tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

AppLink? _link(String kind, Map<String, Object?> data) =>
  linkFor(AgoraNotification.fromJson({'id': 'n', 'kind': kind, 'title': 't', 'data': data}));

void main() {
  group('Discover', () {
    testWidgets('a skipped person can be brought back', (tester) async {
      final fake = everything()
        ..on('GET /v1/matching/suggestions', {'items': [_suggestion]})
        ..on('POST /v1/matching/suggestions/u2/skip', {'ok': true})
        ..on('DELETE /v1/matching/suggestions/u2/skip', {'ok': true});
      await _show(tester, fake, const DiscoverScreen());
      await _tap(tester, find.byKey(const Key('discover-skip')));
      check(find.text('Bob Reyes')).findsNothing();
      await _tap(tester, find.text('Undo'));
      check(fake.last('DELETE /v1/matching/suggestions/u2/skip').method).equals('DELETE');
      check(find.text('Bob Reyes')).findsOne();
    });

    testWidgets('nobody left: the reason, and only steps this app can do', (tester) async {
      final fake = everything()
        ..on('GET /v1/matching/suggestions', {'items': <Object>[]})
        ..on('DELETE /v1/matching/skips', {'ok': true, 'restored': 2});
      await _show(tester, fake, const DiscoverScreen());
      check(find.text('You have seen everyone for now')).findsOne();
      check(find.text('Not known here')).findsNothing();
      await _tap(tester, find.byKey(const Key('empty-undo_skips')));
      check(fake.requests.where((r) => r.method == 'DELETE' && r.url.path == '/v1/matching/skips')).length.equals(1);
    });

    testWidgets('nobody left and no reason to be had: still a sentence and a way to ask again', (tester) async {
      final fake = everything()
        ..on('GET /v1/matching/suggestions', {'items': <Object>[]})
        ..on('GET /v1/matching/empty-state', http.Response('{}', 500));
      await _show(tester, fake, const DiscoverScreen());
      check(find.text('Nobody new right now')).findsOne();
      check(find.byKey(const Key('discover-again'))).findsOne();
    });
  });

  group('tools without a phone screen', () {
    test('every module of the list is one the Tools button counts', () {
      check({for (final t in webTools) t.module}.difference(Feature.tools)).isEmpty();
      check({for (final t in webTools) t.path}).length.equals(webTools.length);
    });

    test('a module nobody here has heard of is not a dead entry', () async {
      final fake = FakeBackend()..on('GET /v1/features', {'modules': {'feed': 'core', 'timemachine': 'beta'}});
      final on = fake.services().launchFeatures;
      check(hasUnknownTools(on)).isFalse();
      await on.refresh();
      check(hasUnknownTools(on)).isTrue();
    });

    testWidgets('shown only when on; says so when this build has no website', (tester) async {
      final fake = everything()..on('GET /v1/features', {'modules': {'tally': 'beta'}});
      final s = fake.services();
      await s.launchFeatures.refresh();
      await tester.pumpWidget(AgoraScope(services: s, child: const MaterialApp(home: Scaffold(body: SingleChildScrollView(
        child: WebToolTiles(base: ''))))));
      check(find.text('Has Anyone Tried This')).findsOne();
      check(find.text('Beta')).findsOne();
      check(find.text('House Exam')).findsNothing();
      await _tap(tester, find.text('Has Anyone Tried This'));
      check(find.textContaining('on Agora’s website')).findsOne();
    });

    test('own pages open inside the app, other addresses do not', () {
      LaunchMode mode(String url) => launchModeFor(Uri.parse(url), webBase: 'https://web.test');
      check(mode('https://web.test/tools')).equals(LaunchMode.inAppBrowserView);
      check(mode('https://web.test.evil.example/tools')).equals(LaunchMode.externalApplication);
      check(mode('http://web.test/tools')).equals(LaunchMode.externalApplication);
      check('${webPage('/folklore?tab=mine', base: 'https://web.test')}').equals('https://web.test/folklore?tab=mine');
    });

    test('their notifications lead to the page of the thing itself', () {
      check(_link('publishing.invite', {'journal_id': 'j 1'})!.webPath).equals('/publishing/journals/j%201');
      check(_link('houseexam.done', {'exam_id': 'x1'})!.webPath).equals('/house-exam/x1');
      check(_link('tally.answer', {})!.webPath).equals('/has-anyone-tried');
      check(_link('tally.answer', {'link': '//evil.example/x'})!.webPath).equals('/has-anyone-tried');
      check(_link('tally.answer', {'link': '/has-anyone-tried?q=1'})!.webPath).equals('/has-anyone-tried?q=1');
      check(_link('tally.answer', {})!.feature).equals('tally');
    });
  });

  group('group rules', () {
    test('notifications open the vote or the dispute', () {
      check(_link('governance.vote_opened', {'group_id': 'g1', 'proposal_id': 'p1'})!.screen!()).isA<GroupRulesScreen>()
        .has((s) => s.initialTab, 'tab').equals(GroupRulesScreen.votesTab);
      check(_link('governance.resolution_proposed', {'dispute_id': 'd1'})!.screen!()).isA<DisputeScreen>();
    });

    testWidgets('voting asks first, because a vote cannot be changed', (tester) async {
      final fake = everything()..on('POST /v1/governance/proposals/p1/vote', {'ok': true});
      await _show(tester, fake, const GroupRulesScreen(groupId: 'g1', initialTab: GroupRulesScreen.votesTab));
      check(find.byKey(const Key('vote-yes-p2'))).findsNothing(); // over
      await _tap(tester, find.byKey(const Key('vote-no-p1')));
      check(fake.requests.where((r) => r.method == 'POST')).isEmpty();
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST /v1/governance/proposals/p1/vote')).deepEquals({'choice': 'no'});
    });

    testWidgets('a party answers the proposed resolution once', (tester) async {
      final fake = everything()..on('POST /v1/governance/disputes/d1/respond', {'ok': true});
      await _show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      fake.on('GET /v1/governance/disputes/d1', {...dispute, 'responses': {'u2': 'accept', 'u1': 'accept'}, 'status': 'resolved'});
      await _tap(tester, find.byKey(const Key('dispute-accept')));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST /v1/governance/disputes/d1/respond')).deepEquals({'accept': true});
      check(find.byKey(const Key('dispute-accept'))).findsNothing();
    });
  });

  group('edit profile', () {
    const profile = AgoraProfile(userId: 'u1', displayName: 'Ada', bio: 'Engines', goals: ['mentor'],
      visibility: {'bio': 'matches'});

    testWidgets('sends only what changed, with who sees it', (tester) async {
      final fake = everything()..on('PATCH /v1/profile/me', {'user_id': 'u1'});
      await _show(tester, fake, const EditProfileScreen(profile: profile));
      await tester.enterText(find.descendant(of: find.byKey(const Key('edit-bio')), matching: find.byType(TextField)), 'Looms');
      await _tap(tester, find.byKey(const Key('who-bio')));
      await _tap(tester, find.text('Only me').last);
      await tester.tap(find.byKey(const Key('save-profile')));
      await tester.pumpAndSettle();
      check(fake.lastBody('PATCH /v1/profile/me')).deepEquals({'bio': 'Looms', 'visibility': {'bio': 'private'}});
    });

    testWidgets('leaving with changes asks first', (tester) async {
      final fake = everything();
      await _show(tester, fake, Builder(builder: (context) => TextButton(child: const Text('open'),
        onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
          builder: (_) => const EditProfileScreen(profile: profile))))));
      await _tap(tester, find.text('open'));
      await tester.enterText(find.descendant(of: find.byKey(const Key('edit-bio')), matching: find.byType(TextField)), 'Looms');
      await tester.pageBack();
      await tester.pumpAndSettle();
      check(find.text('Discard your changes?')).findsOne();
      await _tap(tester, find.text('Keep editing'));
      check(find.text('Looms')).findsOne();
    });
  });

  testWidgets('feedback needs one of the five, then goes to the team', (tester) async {
    final fake = everything()..on('POST /v1/support/feedback', {'id': 't9'});
    await _show(tester, fake, const FeedbackScreen());
    await _tap(tester, find.byKey(const Key('form-send')));
    check(find.text('Choose one of the five first.')).findsOne();
    await _tap(tester, find.text('Poor'));
    await _tap(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST /v1/support/feedback')).deepEquals({'rating': 2, 'text': ''});
  });

  test('the look is kept on the phone and read at the next start', () async {
    final store = MemoryTokenStore();
    await Appearance(store).choose(AgoraLook.sumi);
    final next = Appearance(store);
    await Future<void>.delayed(Duration.zero);
    check(next.value).equals(AgoraLook.sumi);
    check(next.value.mode).equals(ThemeMode.dark);
    check(AgoraBrand.theme(Brightness.dark, AgoraPalette.sumi).scaffoldBackgroundColor).equals(const Color(0xFF000000));
  });

  test('unread: a failed answer leaves the last numbers alone', () async {
    final fake = everything();
    final unread = Unread(fake.services().agora);
    await unread.refresh();
    check((unread.chats, unread.alerts)).equals((120, 3));
    fake.on('GET /v1/chat/unread', http.Response('{}', 503));
    fake.on('GET /v1/notifications/unread-count', {'unread_count': 0});
    await unread.refresh();
    check((unread.chats, unread.alerts)).equals((120, 0));
  });

  testWidgets('the tabs show what waits behind them', (tester) async {
    final fake = everything();
    await tester.pumpWidget(AgoraScope(services: fake.services(),
      child: const MaterialApp(home: AgoraShell(chats: Text('chats')))));
    await tester.pumpAndSettle();
    check(find.text('99+')).findsOne();
    check(find.text('3')).findsOne();
  });
}
