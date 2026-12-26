import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/api/group_admin.dart';
import 'package:zulip/agora/screens/group_links.dart';
import 'package:zulip/agora/screens/group_manage.dart';
import 'package:zulip/agora/screens/group_members.dart';
import 'package:zulip/agora/screens/group_requests.dart';
import 'package:zulip/agora/screens/group_share.dart';
import 'package:zulip/agora/screens/groups.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _token = 'abc123.ZmFrZXNpZ25hdHVyZTEyMzQ1Ng';

Map<String, Object?> groupJson({String role = 'admin', String visibility = 'private', String? channel = '42'}) => {
  'id': 'g1', 'name': 'Bayes club', 'description': 'Priors', 'member_count': 2, 'my_role': role,
  'visibility': visibility, 'chat_channel_id': channel, 'ai_policy': 'humans_only'};

void main() {
  late FakeBackend fake;

  setUp(() => fake = FakeBackend()
    ..on('GET /v1/groups/g1', groupJson())
    ..on('GET /v1/groups/g1/members', [
      {'user_id': 'u1', 'display_name': 'Ana', 'role': 'admin'},
      {'user_id': 'u2', 'display_name': 'Ben', 'role': 'member'},
      {'user_id': 'a1', 'display_name': 'Scribe', 'role': 'member', 'is_agent': true}])
    ..on('GET /v1/groups/g1/join-requests', [
      {'id': 'r1', 'user_id': 'u3', 'display_name': 'Cleo', 'note': 'I work on priors', 'was_removed': true,
        'created_at': '2026-12-20T10:00:00Z'}])
    ..on('GET /v1/requests/interviews', <Object>[]));

  http.Response refuse(int code, String detail) => http.Response('{"detail": "$detail"}', code);

  groupPageTests();

  testWidgets('manage: rows for an admin; a member is told they cannot', (tester) async {
    await tester.pumpWidget(screen(fake.services(), const ManageGroupScreen(groupId: 'g1')));
    await tester.pumpAndSettle();
    expect(find.text('1 person is waiting'), findsOneWidget);
    expect(find.text('AI policy'), findsNothing);
    fake.on('GET /v1/groups/g1', groupJson(role: 'member'));
    await tester.pumpWidget(screen(fake.services(), const ManageGroupScreen(key: Key('again'), groupId: 'g1')));
    await tester.pumpAndSettle();
    expect(find.text('Only admins of this group can manage it.'), findsOneWidget);
  });

  testWidgets('make an admin; the last admin cannot step down; an admin is not offered for removal', (tester) async {
    fake.on('PUT /v1/groups/g1/members/u2/role', {'role': 'admin'});
    fake.routes['PUT /v1/groups/g1/members/u1/role'] = (_) => refuse(409, 'a group needs at least one admin');
    await tester.pumpWidget(screen(fake.services(), const GroupMembersScreen(groupId: 'g1', canManage: true)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('member-menu-u2')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Make admin'));
    await tester.pumpAndSettle();
    check(count(fake, 'PUT /v1/groups/g1/members/u2/role')).equals(0); // asks first
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('PUT /v1/groups/g1/members/u2/role')).deepEquals({'role': 'admin'});
    expect(find.text('Ben is now an admin.'), findsOneWidget);

    await tester.tap(find.byKey(const Key('member-menu-u1')));
    await tester.pumpAndSettle();
    expect(find.text('Remove from group'), findsNothing);
    await tester.tap(find.text('Remove as admin'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.text('A group needs at least one admin. Make someone else an admin first.'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('member-menu-a1'))); // an AI agent is never made admin
    await tester.pumpAndSettle();
    expect(find.text('Make admin'), findsNothing);
    expect(find.text('Remove from group'), findsOneWidget);
  });

  testWidgets('remove and ban a member; members without the role see no menu', (tester) async {
    fake
      ..on('DELETE /v1/groups/g1/members/u2', {'ok': true})
      ..on('POST /v1/groups/g1/bans', {'state': 'banned'});
    await tester.pumpWidget(screen(fake.services(), const GroupMembersScreen(groupId: 'g1', canManage: true)));
    await tester.pumpAndSettle();
    for (final (label, call) in [('Remove from group', 'DELETE /v1/groups/g1/members/u2'),
        ('Ban from group', 'POST /v1/groups/g1/bans')]) {
      await tester.tap(find.byKey(const Key('member-menu-u2')));
      await tester.pumpAndSettle();
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-run')));
      await tester.pumpAndSettle();
      check(count(fake, call)).equals(1);
    }
    check(fake.lastBody('POST /v1/groups/g1/bans')).deepEquals({'user_id': 'u2'});
    await tester.pumpWidget(screen(fake.services(), const GroupMembersScreen(key: Key('m'), groupId: 'g1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('member-menu-u2')), findsNothing);
  });

  group('join requests', () {
    testWidgets('approve; says when an admin removed them before', (tester) async {
      fake.on('POST /v1/groups/g1/join-requests/r1/approve', {'ok': true});
      await tester.pumpWidget(screen(fake.services(), const JoinRequestsScreen(groupId: 'g1')));
      await tester.pumpAndSettle();
      expect(find.textContaining('An admin removed this person before.'), findsOneWidget);
      fake.on('GET /v1/groups/g1/join-requests', <Object>[]);
      await tapShown(tester, find.byKey(const Key('approve-r1')));
      check(calls(fake)).contains('POST /v1/groups/g1/join-requests/r1/approve');
      expect(find.textContaining('Nobody is waiting.'), findsOneWidget);
    });

    testWidgets('interview first: open it, see the ratings, open its chat, then decide', (tester) async {
      fake
        ..on('POST /v1/requests/group-interviews', {'id': 'iv1'})
        ..on('GET /v1/requests/group-interviews/iv1/ratings', {'yes': 2, 'no': 1})
        ..routes['POST /v1/requests/group-interviews/iv1/decide'] =
          (_) => refuse(409, 'the newcomer has not accepted the interview invitation');
      final s = fake.services();
      await tester.pumpWidget(screen(s, const JoinRequestsScreen(groupId: 'g1')));
      await tester.pumpAndSettle();
      fake.on('GET /v1/requests/interviews', [
        {'id': 'iv1', 'kind': 'group', 'group_id': 'g1', 'newcomer_id': 'u3', 'status': 'open',
          'conversation_id': '77', 'jitsi_url': 'https://meet.test/a'},
        {'id': 'iv2', 'kind': 'group', 'group_id': 'g2', 'newcomer_id': 'u9', 'status': 'open'}]);
      await tapShown(tester, find.byKey(const Key('interview-start-r1')));
      check(fake.lastBody('POST /v1/requests/group-interviews')).deepEquals({'group_id': 'g1', 'newcomer_id': 'u3'});
      expect(find.byKey(const Key('interview-start-r1')), findsNothing);
      expect(find.text("Members' ratings so far: 2 good fit, 1 not a fit."), findsOneWidget);
      expect(find.byKey(const Key('interview-iv2')), findsNothing);
      await tapShown(tester, find.byKey(const Key('admit-iv1')));
      await tester.tap(find.byKey(const Key('confirm-run')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/requests/group-interviews/iv1/decide')).deepEquals({'admit': true});
      expect(find.textContaining("They haven't accepted the interview invitation yet"), findsOneWidget);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('interview-chat-iv1')));
      check(s.push.lastTap.value!.conversationId).equals('77');
    });

    testWidgets('interviews failing leaves the requests usable', (tester) async {
      fake.routes['GET /v1/requests/interviews'] = (_) => http.Response('{}', 500);
      await tester.pumpWidget(screen(fake.services(), const JoinRequestsScreen(groupId: 'g1')));
      await tester.pumpAndSettle();
      expect(find.text('Could not load interviews.'), findsOneWidget);
      expect(find.byKey(const Key('approve-r1')), findsOneWidget);
      expect(find.byKey(const Key('interview-start-r1')), findsNothing);
    });
  });

  group('invite links', () {
    final link = {'id': 'l1', 'token': _token, 'path': '/join/$_token', 'expires_at': '2026-12-30T10:00:00Z',
      'max_uses': 5, 'uses': 1, 'status': 'active'};

    testWidgets('create with limits, copy, revoke', (tester) async {
      usePhone(tester);
      String? copied;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (c) async {
        if (c.method == 'Clipboard.setData') copied = (c.arguments as Map)['text'] as String;
        return null;
      });
      fake
        ..on('GET /v1/groups/g1/links', [link, {...link, 'id': 'l0', 'status': 'used_up'}])
        ..on('POST /v1/groups/g1/links', link)
        ..on('DELETE /v1/groups/g1/links/l1', {'status': 'revoked'});
      await tester.pumpWidget(screen(fake.services(),
        const InviteLinksScreen(groupId: 'g1', webBase: 'https://app.example')));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('link-uses')));
      await tester.tap(find.text('Up to 5 people').last);
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('link-create')));
      check(fake.lastBody('POST /v1/groups/g1/links')).deepEquals({'max_uses': 5, 'expires_in_hours': 168});
      await tapShown(tester, find.byKey(const Key('link-copy-l1')));
      check(copied).equals('https://app.example/join/$_token');
      expect(find.byKey(const Key('link-copy-l0')), findsNothing); // used up: nothing to copy
      await tapShown(tester, find.byKey(const Key('link-revoke-l1')));
      await tester.tap(find.byKey(const Key('confirm-run')));
      await tester.pumpAndSettle();
      check(calls(fake)).contains('DELETE /v1/groups/g1/links/l1');
    });

    test('what is shared and what can be pasted', () {
      final l = InviteLink.fromJson(link);
      check(inviteText(l, base: '')).equals(_token);
      check(parseGroupLink(' https://app.example/join/$_token?x=1 ').token).equals(_token);
      check(parseGroupLink(_token).token).equals(_token);
      check(parseGroupLink('app.example/join/${'a' * 32}').groupId).equals('a' * 32);
      check(parseGroupLink('/join/%E0%A4%A').token).isNull(); // a broken escape never crashes
      final nothing = parseGroupLink('hello there');
      check(nothing.token).isNull();
      check(nothing.groupId).isNull();
    });

    testWidgets('join with a pasted link: preview first, then in', (tester) async {
      fake
        ..on('GET /v1/groups/links/$_token', {'status': 'active', 'my_state': 'none',
          'group': {'id': 'g1', 'name': 'Bayes club', 'description': 'Priors', 'member_count': 3}})
        ..on('POST /v1/groups/links/$_token/accept', {'group_id': 'g1'});
      await tester.pumpWidget(screen(fake.services(), const JoinByLinkScreen()));
      await tester.enterText(find.byKey(const Key('join-link')), 'nonsense');
      await tapShown(tester, find.byKey(const Key('join-look')));
      expect(find.textContaining('not an Agora invite link'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('join-link')), 'https://app.example/join/$_token');
      await tapShown(tester, find.byKey(const Key('join-look')));
      expect(find.text('3 members'), findsOneWidget);
      check(count(fake, 'POST /v1/groups/links/$_token/accept')).equals(0);
      await tapShown(tester, find.byKey(const Key('join-go')));
      expect(find.byType(GroupDetailScreen), findsOneWidget);
    });

    testWidgets('an expired or unknown link says what to do', (tester) async {
      fake.on('GET /v1/groups/links/$_token', {'status': 'expired', 'group': null});
      await tester.pumpWidget(screen(fake.services(), const JoinByLinkScreen()));
      await tester.enterText(find.byKey(const Key('join-link')), _token);
      await tapShown(tester, find.byKey(const Key('join-look')));
      expect(find.text(linkProblems['expired']!), findsOneWidget);
      fake.routes.remove('GET /v1/groups/links/$_token');
      await tapShown(tester, find.byKey(const Key('join-look')));
      expect(find.textContaining('This invite link does not work.'), findsOneWidget);
    });
  });

  testWidgets('invite a connection: only those not in the group', (tester) async {
    fake
      ..on('GET /v1/requests/connections', [{'user_id': 'u2', 'display_name': 'Ben'},
        {'user_id': 'u5', 'display_name': 'Eli'}])
      ..on('POST /v1/groups/g1/invites', {'id': 'i1'});
    await tester.pumpWidget(screen(fake.services(), const InviteConnectionScreen(groupId: 'g1')));
    await tester.pumpAndSettle();
    expect(find.text('Ben'), findsNothing);
    await tapShown(tester, find.byKey(const Key('invite-u5')));
    check(fake.lastBody('POST /v1/groups/g1/invites')).deepEquals({'user_id': 'u5'});
    expect(find.text('Invited'), findsOneWidget);
  });

  testWidgets('name, description and visibility; only what changed is sent; refusal keeps the text', (tester) async {
    fake.routes['PATCH /v1/groups/g1'] = (_) => refuse(400, 'text not allowed: spam');
    final g = AgoraGroup.fromJson(groupJson());
    await tester.pumpWidget(screen(fake.services(), EditGroupScreen(group: g)));
    await tester.enterText(find.byKey(const Key('edit-group-name')), ' ');
    await tapShown(tester, find.byKey(const Key('group-save')));
    expect(find.text('Give the group a name.'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('edit-group-name')), 'Priors club');
    await tapShown(tester, find.byKey(const Key('group-save')));
    check(fake.lastBody('PATCH /v1/groups/g1')).deepEquals({'name': 'Priors club'});
    expect(find.textContaining("This text can't be used."), findsOneWidget);
    expect(find.text('Priors club'), findsOneWidget);

    fake.on('PATCH /v1/groups/g1', groupJson(visibility: 'public'));
    await tester.pumpWidget(screen(fake.services(), GroupVisibilityScreen(group: g)));
    await tapShown(tester, find.byKey(const Key('visibility-public')));
    check(fake.lastBody('PATCH /v1/groups/g1')).deepEquals({'visibility': 'public'});
  });

  testWidgets('lift a ban', (tester) async {
    fake
      ..on('GET /v1/groups/g1/bans', [{'user_id': 'u8', 'display_name': 'Hal'}])
      ..on('DELETE /v1/groups/g1/bans/u8', {'state': 'removed'});
    await tester.pumpWidget(screen(fake.services(), const GroupBansScreen(groupId: 'g1')));
    await tester.pumpAndSettle();
    fake.on('GET /v1/groups/g1/bans', <Object>[]);
    await tapShown(tester, find.byKey(const Key('group-unban-u8')));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.text('Nobody is banned from this group.'), findsOneWidget);
  });

  testWidgets('every screen fits at twice the text size', (tester) async {
    fake
      ..on('GET /v1/groups/g1', groupJson(visibility: 'public'))
      ..on('GET /v1/groups/g1/bans', [{'user_id': 'u8', 'display_name': 'Hal'}])
      ..on('GET /v1/groups/g1/links', [{'id': 'l1', 'token': _token, 'path': '/join/$_token', 'max_uses': 1,
        'uses': 0, 'status': 'active', 'expires_at': '2026-12-30T10:00:00Z'}])
      ..on('GET /v1/requests/connections', [{'user_id': 'u5', 'display_name': 'Eli'}])
      ..on('GET /v1/requests/interviews', [{'id': 'iv1', 'kind': 'group', 'group_id': 'g1', 'newcomer_id': 'u3',
        'conversation_id': '77', 'jitsi_url': 'https://meet.test/a'}])
      ..on('GET /v1/requests/group-interviews/iv1/ratings', {'yes': 0, 'no': 0});
    final g = AgoraGroup.fromJson(groupJson());
    for (final w in [const GroupDetailScreen(groupId: 'g1', webBase: 'https://app.example'),
        const ManageGroupScreen(groupId: 'g1'), const GroupMembersScreen(groupId: 'g1', canManage: true),
        const JoinRequestsScreen(groupId: 'g1'), const InviteLinksScreen(groupId: 'g1'),
        const InviteConnectionScreen(groupId: 'g1'), const GroupBansScreen(groupId: 'g1'), EditGroupScreen(group: g),
        GroupVisibilityScreen(group: g), ShareUpdateScreen(group: g), const JoinByLinkScreen()]) {
      await checkLargeText(tester, fake.services(), w);
    }
  });
}

/// The group's own page.
void groupPageTests() => group('group page', () {
  late FakeBackend fake;
  setUp(() => fake = FakeBackend()
    ..on('GET /v1/groups/g1', groupJson())
    ..on('GET /v1/groups/g1/members', [{'user_id': 'u1', 'display_name': 'Ana', 'role': 'admin'}])
    ..on('GET /v1/groups/g1/join-requests', <Object>[]));

  testWidgets('opens the group\'s own chat; waits when it is not set up yet', (tester) async {
    final s = fake.services();
    await tester.pumpWidget(screen(s, const GroupDetailScreen(groupId: 'g1')));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('group-chat')));
    check(s.push.lastTap.value!.conversationId).equals('42');
    fake.on('GET /v1/groups/g1', groupJson(channel: null));
    await tester.pumpWidget(screen(s, const GroupDetailScreen(key: Key('b'), groupId: 'g1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('chat is being set up'), findsOneWidget);
  });

  testWidgets('offline: still a way back, and a retry', (tester) async {
    fake.routes['GET /v1/groups/g1'] = (_) => throw const SocketException('offline');
    await tester.pumpWidget(screen(fake.services(), const GroupDetailScreen(groupId: 'g1')));
    await tester.pumpAndSettle();
    expect(find.byType(AppBar), findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
  });

  testWidgets('leaving asks first; the only admin is told what to do', (tester) async {
    fake.routes['POST /v1/groups/g1/leave'] = (_) => http.Response(
      '{"detail": "you are the only admin: promote another member or archive the group first"}', 409);
    await tester.pumpWidget(screen(fake.services(), const GroupDetailScreen(groupId: 'g1')));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('leave-group')));
    check(count(fake, 'POST /v1/groups/g1/leave')).equals(0);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.textContaining('You are the only admin.'), findsOneWidget);
  });

  testWidgets('archive from Manage closes the group\'s page too', (tester) async {
    fake.on('POST /v1/groups/g1/archive', {'status': 'archived'});
    await tester.pumpWidget(screen(fake.services(), Builder(builder: (context) => Scaffold(body: TextButton(
      onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
        builder: (_) => const GroupDetailScreen(groupId: 'g1'))), child: const Text('open'))))));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('manage-group')));
    await tapShown(tester, find.byKey(const Key('manage-archive')));
    expect(find.textContaining('This cannot be undone here.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.text('open'), findsOneWidget);
    expect(find.text('Bayes club is archived'), findsOneWidget);
  });

  testWidgets('an admin turns reputation in the group off; a refusal leaves the switch as it was', (tester) async {
    const path = '/v1/reputation/groups/g1/recognition';
    fake
      ..on('GET $path', {'group_id': 'g1', 'recognition_enabled': true})
      ..on('POST $path', {'group_id': 'g1', 'recognition_enabled': false});
    await tester.pumpWidget(screen(fake.services(), const ManageGroupScreen(groupId: 'g1')));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('manage-recognition')));
    final row = find.byKey(const Key('group-recognition'));
    bool on() => tester.widget<SwitchListTile>(row).value;
    check(on()).isTrue();
    await tapShown(tester, row);
    check(fake.lastBody('POST $path')).deepEquals({'enabled': false});
    check(on()).isFalse();
    fake.on('POST $path', http.Response('{"detail":"x"}', 500));
    await tapShown(tester, row);
    check(on()).isFalse();
    expect(find.textContaining("Couldn't save"), findsOneWidget);
  });

  testWidgets('share an update posts it as the member\'s own', (tester) async {
    fake.on('POST /v1/feed/groups/g1/share-summary', {'id': 's1'});
    await tester.pumpWidget(screen(fake.services(), ShareUpdateScreen(group: AgoraGroup.fromJson(groupJson()))));
    await tapShown(tester, find.byKey(const Key('share-post')));
    expect(find.text('Write the update first.'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('share-text')), 'We agreed on priors.');
    await tapShown(tester, find.byKey(const Key('share-unlisted')));
    await tapShown(tester, find.byKey(const Key('share-post')));
    check(fake.lastBody('POST /v1/feed/groups/g1/share-summary'))
      .deepEquals({'text': 'We agreed on priors.', 'visibility': 'unlisted'});
  });
});
