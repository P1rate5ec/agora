import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/questions.dart';
import 'package:zulip/agora/screens/questions_community.dart';
import 'package:zulip/agora/screens/questions_community_manage.dart';
import 'package:zulip/agora/screens/questions_detail.dart';

import 'fake_http.dart';
import 'questions_communities_test.dart' show brief, community, full, namedAuthor;
import 'screen_helpers.dart';

const _path = '/v1/questions/communities/soil';

http.Response refuse(int status, String detail) => http.Response(jsonEncode({'detail': detail}), status);

Map<String, Object?> managed({String? role = 'owner', Map<String, Object?>? pending, List<Object>? admins}) => {
  ...community('soil', role: role, joined: true), 'rules': 'Cite sources.',
  'admins': admins ?? [
    {'user_id': 'u-ana', 'role': 'owner', 'display_name': 'Ana'},
    {'user_id': 'u-ben', 'role': 'admin', 'display_name': 'Ben'}],
  'pending_edit': ?pending,
};

void main() {
  late FakeBackend fake;
  setUp(() => fake = FakeBackend()..on('GET $_path', managed()));

  test('a pasted profile link or a bare id gives the member id', () {
    check(memberIdFrom(' https://site.test/profile/u-1?from=x ')).equals('u-1');
    check(memberIdFrom('https://site.test/profile/u-1/')).equals('u-1');
    check(memberIdFrom('u-1')).equals('u-1');
    check(memberIdFrom('  ')).equals('');
  });

  testWidgets('edit: checks the name, sends all three texts, then shows what waits for staff', (tester) async {
    fake.on('PATCH $_path', managed(pending: {'description': '', 'rules': 'New rules', 'at': '2026-12-20T10:00:00Z'}));
    await tester.pumpWidget(screen(fake.services(), const ManageCommunityScreen(slug: 'soil')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('community-pending')), findsNothing);
    await tapShown(tester, find.byKey(const Key('community-edit')));
    await tester.enterText(find.byKey(const Key('community-edit-name')), 'ab');
    await tapShown(tester, find.byKey(const Key('community-edit-save')));
    expect(find.text('At least 3 characters'), findsOneWidget);
    check(count(fake, 'PATCH $_path')).equals(0);

    await tester.enterText(find.byKey(const Key('community-edit-name')), 'Soil SOIL');
    await tester.enterText(find.byKey(const Key('community-edit-about')), '');
    await tester.enterText(find.byKey(const Key('community-edit-rules')), ' New rules ');
    await tapShown(tester, find.text('Send for review'));
    check(fake.lastBody('PATCH $_path')).deepEquals(
      {'name': 'Soil SOIL', 'description': '', 'rules': 'New rules'});
    expect(find.text('Sent to Agora staff. The live text stays until they accept the change.'), findsOneWidget);
    expect(find.textContaining('the live text (what it is for, rules)'), findsOneWidget);
    await tester.tap(find.text('Live text now'));
    await tester.pumpAndSettle();
    expect(find.text('Cite sources.'), findsOneWidget);

    // Editing again starts from the waiting change, not the live text.
    await tapShown(tester, find.byKey(const Key('community-edit')));
    expect(find.text('New rules'), findsOneWidget);
  });

  testWidgets('edit: a refusal keeps what was typed and says why', (tester) async {
    fake.routes['PATCH $_path'] = (_) => throw const SocketException('offline');
    await tester.pumpWidget(screen(fake.services(), const ManageCommunityScreen(slug: 'soil')));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('community-edit')));
    await tester.enterText(find.byKey(const Key('community-edit-rules')), 'Kept');
    await tapShown(tester, find.byKey(const Key('community-edit-save')));
    expect(find.text('Kept'), findsOneWidget);
    expect(find.textContaining('connection'), findsOneWidget);
    expect(find.text('Send for review'), findsOneWidget); // usable again
  });

  testWidgets('admins: add by connection or link, with the reason when it is refused', (tester) async {
    fake
      ..on('GET /v1/requests/connections', [
        {'user_id': 'u-ben', 'display_name': 'Ben'}, {'user_id': 'u-cy', 'display_name': 'Cy'}])
      ..routes['POST $_path/admins'] = (_) =>
        refuse(400, 'only members who joined the community can become its admins');
    await tester.pumpWidget(screen(fake.services(), const ManageCommunityScreen(slug: 'soil')));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('community-add-admin')));
    expect(find.byKey(const Key('admin-add-u-ben')), findsNothing); // already an admin
    await tapShown(tester, find.byKey(const Key('admin-link-add')));
    expect(find.text("Paste a member's profile link first."), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('admin-add-u-cy')));
    expect(find.textContaining('Ask them to join first.'), findsOneWidget);

    fake.on('POST $_path/admins', managed(admins: [
      {'user_id': 'u-ana', 'role': 'owner', 'display_name': 'Ana'},
      {'user_id': 'u-dee', 'role': 'admin', 'display_name': 'Dee'}]));
    await tester.enterText(find.byKey(const Key('admin-link')), 'https://site.test/profile/u-dee');
    await tapShown(tester, find.byKey(const Key('admin-link-add')));
    check(fake.lastBody('POST $_path/admins')).deepEquals({'user_id': 'u-dee'});
    expect(find.text('Dee'), findsOneWidget);
    expect(find.text('Admin added. They were notified.'), findsOneWidget);
  });

  testWidgets('admins: remove asks first; the only admin cannot step down; stepping down leaves', (tester) async {
    fake.on('DELETE $_path/admins/u-ben', managed(admins: [
      {'user_id': 'u-ana', 'role': 'owner', 'display_name': 'Ana'}]));
    fake.routes['DELETE $_path/admins/u-ana'] = (_) => refuse(400, 'add another admin before you step down');
    await tester.pumpWidget(screen(fake.services(), Builder(builder: (context) => TextButton(
      onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
        builder: (_) => const ManageCommunityScreen(slug: 'soil'))), child: const Text('open')))));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('admin-remove-u-ben')));
    expect(find.text('Remove Ben as admin?'), findsOneWidget);
    check(count(fake, 'DELETE $_path/admins/u-ben')).equals(0);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.text('Ben'), findsNothing);

    await tapShown(tester, find.byKey(const Key('admin-remove-u-ana')));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.text('You are the only admin. Add another admin before you step down.'), findsOneWidget);
    fake.on('DELETE $_path/admins/u-ana', managed(role: null, admins: []));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.text('open'), findsOneWidget);
  });

  testWidgets('an admin cannot remove the owner; a member is told they cannot manage', (tester) async {
    fake.on('GET $_path', managed(role: 'admin'));
    await tester.pumpWidget(screen(fake.services(), const ManageCommunityScreen(slug: 'soil')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('admin-remove-u-ana')), findsNothing);
    expect(find.byKey(const Key('admin-remove-u-ben')), findsOneWidget);
    fake.on('GET $_path', managed(role: null));
    await tester.pumpWidget(screen(fake.services(), const ManageCommunityScreen(key: Key('m'), slug: 'soil')));
    await tester.pumpAndSettle();
    expect(find.text('Only admins of a/soil can manage it.'), findsOneWidget);
  });

  testWidgets('bans: load failure can be retried, lifting asks first, then empty', (tester) async {
    const bans = '$_path/bans';
    fake.routes['GET $bans'] = (_) => throw const SocketException('offline');
    final s = fake.services();
    final c = await s.agora.questions.community('soil');
    await tester.pumpWidget(screen(s, CommunityBansScreen(community: c)));
    await tester.pumpAndSettle();
    fake.on('GET $bans', {'items': [{'ban_id': 'b1', 'display_name': 'Anonymous member', 'reason': 'spam',
      'created_at': '2026-12-09T10:00:00Z'}]});
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Anonymous member'), findsOneWidget);
    fake.on('DELETE $bans/b1', {'ok': true});
    await tester.tap(find.byKey(const Key('unban-b1')));
    await tester.pumpAndSettle();
    check(count(fake, 'DELETE $bans/b1')).equals(0);
    fake.on('GET $bans', {'items': <Object>[]});
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'DELETE $bans/b1')).equals(1);
    expect(find.textContaining('Nobody is banned.'), findsOneWidget);
  });

  testWidgets('large text fits on a small phone', (tester) async {
    fake
      ..on('GET $_path', managed(pending: {'rules': 'New', 'at': '2026-12-20T10:00:00Z'}))
      ..on('GET /v1/requests/connections', [{'user_id': 'u-cy', 'display_name': 'Cy with a rather long name'}]);
    final s = fake.services();
    final c = await s.agora.questions.community('soil');
    await checkLargeText(tester, s, const ManageCommunityScreen(slug: 'soil'));
    await checkLargeText(tester, s, EditCommunityScreen(community: c));
    await checkLargeText(tester, s, AddCommunityAdminScreen(community: c));
    await checkLargeText(tester, s, SingleChildScrollView(child: Material(child: CommunityHeader(community: c))));
  });

  group('saving a question', () {
    testWidgets('list: save, the Saved filter, and its empty text', (tester) async {
      fake
        ..on('GET /v1/questions/communities', {'home': <Object>[], 'popular': <Object>[], 'fields': <Object>[]})
        ..on('GET /v1/questions', {'items': [brief('q1', by: namedAuthor())]})
        ..on('PUT /v1/questions/q1/save', {'question_id': 'q1', 'saved': true});
      await tester.pumpWidget(screen(fake.services(), const QuestionsScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byTooltip('Save'));
      check(fake.lastBody('PUT /v1/questions/q1/save')).deepEquals({'on': true});
      expect(find.byTooltip('Remove from saved'), findsOneWidget);

      fake.on('GET /v1/questions', {'items': <Object>[]});
      await tapShown(tester, find.byKey(const Key('scope-saved')));
      check(fake.last('GET /v1/questions').url.queryParameters['scope']).equals('saved');
      expect(find.textContaining('Only you see what you save.'), findsOneWidget);
    });

    testWidgets('question page: starts from the server, goes back when it fails', (tester) async {
      fake.on('GET /v1/questions/q1', {...full('q1', moderate: false), 'saved': true});
      await tester.pumpWidget(screen(fake.services(), const QuestionDetailScreen(questionId: 'q1')));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byTooltip('Remove from saved')); // no route: refused
      check(fake.lastBody('PUT /v1/questions/q1/save')).deepEquals({'on': false});
      expect(find.byTooltip('Remove from saved'), findsOneWidget);
    });
  });
}
