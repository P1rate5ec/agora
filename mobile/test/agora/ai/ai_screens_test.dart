import 'package:checks/checks.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/ai/ai_client.dart';
import 'package:zulip/agora/ai/approvals_screen.dart';
import 'package:zulip/agora/ai/bot_screens.dart';
import 'package:zulip/agora/ai/connected_ai_screen.dart';
import 'package:zulip/agora/ai/connected_app_screens.dart';
import 'package:zulip/agora/ai/my_ai_screen.dart';
import 'package:zulip/agora/ai/prescreen_screen.dart';
import 'package:zulip/agora/ai/room_screen.dart';
import 'package:zulip/agora/ai/rooms_screen.dart';
import 'package:zulip/agora/ai/skill_screen.dart';
import 'package:zulip/agora/ai/skills_screen.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/screens/group_assistant.dart';
import 'package:zulip/agora/screens/group_detail.dart';
import 'package:zulip/agora/services.dart';

import '../everything.dart';
import '../fake_http.dart';
import '../screen_helpers.dart';
import 'shapes.dart';

Future<AgoraServices> open(WidgetTester tester, FakeBackend fake, Widget child, {Size size = const Size(360, 3000),
    double textScale = 1}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final s = fake.services();
  await s.launchFeatures.refresh();
  await tester.pumpWidget(screen(s, child, textScale: textScale));
  await tester.pumpAndSettle();
  return s;
}

Future<void> tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Map<String, Object?> draft(String id, {String text = 'Hello lab', bool editable = true, String? fail,
    String action = 'post', Map<String, Object?>? context}) => {
  'id': id, 'action': action, 'action_label': 'Post in a group', 'status': 'pending', 'text': text,
  'editable': editable, 'target': {'kind': 'group', 'id': 'g1', 'name': 'Soil lab', 'topic': 'news'},
  'agent': {'name': 'Scout', 'is_external': context != null}, 'created_at': '2026-12-25T10:00:00+00:00',
  'expires_at': '2027-01-01T10:00:00+00:00', 'fail_reason': fail, 'context': ?context};

void main() {
  group('drafts', () {
    testWidgets('both lists merge; an edited draft sends the edited text, to the list it came from', (tester) async {
      final long = List.filled(60, 'every word of the draft is shown').join(' ');
      final fake = aiBackend()
        ..on('GET /v1/agents/approvals', [draft('a1', text: long)])
        ..on('GET /v1/byoagent/approvals', [draft('a1', text: long), draft('b1', text: 'From outside',
          context: {'kind': 'question', 'id': 'q1', 'title': 'Soil cores'})])
        ..on('POST /v1/agents/approvals/a1/approve', {'id': 'a1'})
        ..on('POST /v1/byoagent/approvals/b1/approve', {'id': 'b1'});
      await open(tester, fake, const ApprovalsScreen());
      expect(find.byKey(const Key('draft-a1')), findsOneWidget); // once, though both lists have it
      expect(find.text(long), findsOneWidget);
      expect(find.text('Goes to: Soil lab, topic “news”'), findsNWidgets(2));
      expect(find.text('About: Soil cores'), findsOneWidget);

      await tester.enterText(find.byKey(const Key('draft-a1')), 'My own words');
      await tester.pumpAndSettle();
      await tap(tester, find.text('Approve my version'));
      check(count(fake, 'POST /v1/agents/approvals/a1/approve')).equals(0); // asks first
      expect(find.text('It goes to: Soil lab, topic “news”.'), findsOneWidget);
      await tap(tester, find.text('Yes, approve'));
      check(fake.lastBody('POST /v1/agents/approvals/a1/approve')).deepEquals({'text': 'My own words'});

      await tap(tester, find.byKey(const Key('approve-b1')));
      await tap(tester, find.text('Yes, approve'));
      check(fake.lastBody('POST /v1/byoagent/approvals/b1/approve')).deepEquals({});
    });

    testWidgets('a draft that may not be sent cannot be approved; a refusal is said in words', (tester) async {
      final fake = aiBackend()
        ..on('GET /v1/agents/approvals', [draft('a1', fail: 'This group is for people only.'), draft('a2')])
        ..on('POST /v1/agents/approvals/a2/reject', http.Response('{"detail":"already decided"}', 409));
      await open(tester, fake, const ApprovalsScreen());
      expect(find.text('This group is for people only.'), findsOneWidget);
      check(tester.widget<FilledButton>(find.byKey(const Key('approve-a1'))).onPressed).isNull();
      await tap(tester, find.byKey(const Key('reject-a2')));
      await tap(tester, find.text('Reject it'));
      expect(find.text('Already decided.'), findsOneWidget);
    });

    testWidgets('history shows what was decided, without buttons', (tester) async {
      final fake = aiBackend()
        ..on('GET /v1/agents/approvals', [{...draft('a1'), 'status': 'expired', 'editable': false}]);
      await open(tester, fake, const ApprovalsScreen());
      await tap(tester, find.text('Decided'));
      expect(find.text('Expired'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
    });
  });

  group('my AI', () {
    testWidgets('turning AI off asks first', (tester) async {
      final fake = aiBackend()..on('PUT /v1/agents/settings', shape('settings'));
      await open(tester, fake, const MyAiScreen());
      expect(find.text('1 draft to read'), findsOneWidget);
      await tap(tester, find.byKey(const Key('ai-opt-in')));
      check(count(fake, 'PUT /v1/agents/settings')).equals(0);
      await tap(tester, find.text('Turn off'));
      check(fake.lastBody('PUT /v1/agents/settings')).deepEquals({'ai_opt_in': false});
    });

    testWidgets('a brief and a group post draft', (tester) async {
      final fake = aiBackend()
        ..on('POST /v1/agents/personal/brief', shape('brief'))
        ..on('POST /v1/agents/personal/drafts', shape('draft'));
      await open(tester, fake, const MyAiScreen());
      await tap(tester, find.byKey(const Key('brief-weekly')));
      check(fake.lastBody('POST /v1/agents/personal/brief')).deepEquals({'period': 'weekly'});
      expect(find.textContaining('Nothing new that your AI may read'), findsOneWidget);

      await tap(tester, find.text('Group'));
      await tap(tester, find.text('Soil lab').last);
      await tester.enterText(find.byKey(const Key('draft-what')), 'say hi');
      await tap(tester, find.byKey(const Key('draft-it')));
      check(fake.lastBody('POST /v1/agents/personal/drafts')).deepEquals(
        {'kind': 'post', 'instructions': 'say hi', 'group_id': groupId});
      expect(find.byKey(const Key('draft-waiting')), findsOneWidget);
    });

    testWidgets('the allowance message from the server is shown', (tester) async {
      final fake = aiBackend()..on('POST /v1/agents/personal/brief',
        http.Response('{"detail":"Your AI allowance for today is used up."}', 429));
      await open(tester, fake, const MyAiScreen());
      await tap(tester, find.byKey(const Key('brief-daily')));
      expect(find.text('Your AI allowance for today is used up.'), findsOneWidget);
    });
  });

  group('study rooms', () {
    testWidgets('accept an invitation; start a room by name', (tester) async {
      final fake = aiBackend()
        ..on('POST /v1/agents/rooms/$roomId/accept', shape('accept'))
        ..on('POST /v1/agents/rooms', shape('room_create'));
      await open(tester, fake, const RoomsScreen());
      await tap(tester, find.byKey(Key('room-accept-$roomId')));
      check(count(fake, 'POST /v1/agents/rooms/$roomId/accept')).equals(1);

      await tap(tester, find.byKey(const Key('new-room')));
      await tester.enterText(find.byKey(const Key('room-name')), 'Preprint');
      await tester.enterText(find.byKey(const Key('room-question')), 'Is X right?');
      await tap(tester, find.widgetWithText(CheckboxListTile, 'Bob Reyes'));
      await tap(tester, find.byKey(const Key('create-room')));
      final body = fake.lastBody('POST /v1/agents/rooms');
      check(body['user_ids']).isA<List<Object?>>().length.equals(1);
      check(body['include_mine']).equals(true);
      check(body['max_rounds']).equals(3);
      expect(find.byType(RoomScreen), findsOneWidget);
    });

    testWidgets('a running room is read again until it is done', (tester) async {
      var reads = 0;
      final fake = aiBackend();
      fake.routes['GET /v1/agents/rooms/$roomId'] = (_) => {
        ...shape('room') as Map<String, Object?>, if (++reads < 2) 'status': 'running'};
      tester.view.physicalSize = const Size(360, 3000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final s = fake.services();
      await s.launchFeatures.refresh();
      await tester.pumpWidget(screen(s, RoomScreen(roomId: roomId)));
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.textContaining('The assistants are working'), findsOneWidget);
      await tester.pump(Poll.every);
      await tester.pumpAndSettle();
      expect(find.text('Summary'), findsOneWidget);
      await tester.pump(const Duration(seconds: 10));
      check(reads).equals(2);
    });
  });

  testWidgets('declining from a room goes back, since the room is no longer readable', (tester) async {
    final fake = aiBackend()
      ..on('GET /v1/agents/rooms/$roomId', {...shape('room') as Map<String, Object?>, 'status': 'open',
        'my_seat': 'invited', 'created_by_me': false})
      ..on('POST /v1/agents/rooms/$roomId/decline', {'group_id': roomId, 'my_seat': 'declined'});
    await open(tester, fake, Builder(builder: (context) => Scaffold(body: TextButton(child: const Text('open'),
      onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
        builder: (_) => RoomScreen(roomId: roomId)))))));
    await tap(tester, find.text('open'));
    await tap(tester, find.text('Decline'));
    expect(find.byType(RoomScreen), findsNothing);
  });

  group('group', () {
    testWidgets('an admin switches the assistant and asks it', (tester) async {
      final fake = aiBackend()
        ..on('POST /v1/agents/groups/$groupId/assistant', {...shape('assistant') as Map<String, Object?>,
          'enabled': false, 'working': false, 'reason': 'The assistant is off. A group admin can turn it on.'})
        ..on('POST /v1/agents/groups/$groupId/ask', shape('ask'));
      await open(tester, fake, GroupAssistantScreen(groupId: groupId, groupName: 'Soil lab'));
      await tap(tester, find.text('Sum up this topic').evaluate().isEmpty
        ? find.byTooltip('Summarise') : find.text('Sum up this topic'));
      expect(find.text('We decided to sample again.'), findsOneWidget);
      expect(find.text('Only you can see this answer. AI can be wrong.'), findsOneWidget);
      await tap(tester, find.byKey(const Key('assistant-switch')));
      check(fake.lastBody('POST /v1/agents/groups/$groupId/assistant')).deepEquals({'enabled': false});
      expect(find.text('The assistant is off. A group admin can turn it on.'), findsOneWidget);
      expect(find.byTooltip('Ask'), findsNothing);
    });

    testWidgets('bots and members\' AI apps: an admin removes them', (tester) async {
      final fake = aiBackend(group: 'g1', into: everything())
        ..on('GET /v1/features', {'modules': {'bots': 'labs', 'byoagent': 'labs', 'agents': 'labs'}});
      final bot = (shape('group_bots') as List).first as Map<String, Object?>;
      final grant = (shape('group_grants') as List).first as Map<String, Object?>;
      fake
        ..on('DELETE /v1/bots/groups/g1/${bot['id']}', {'status': 'removed'})
        ..on('DELETE /v1/byoagent/groups/g1/agent-grants/${grant['id']}', grant);
      await open(tester, fake, const GroupDetailScreen(groupId: 'g1'), size: const Size(360, 6000));
      expect(find.byKey(const Key('add-bot')), findsOneWidget);
      await tap(tester, find.bySemanticsLabel('Remove ${bot['name']}'));
      await tap(tester, find.byKey(const Key('confirm-run')));
      check(count(fake, 'DELETE /v1/bots/groups/g1/${bot['id']}')).equals(1);
      expect(find.text("Ann Lee's app · may draft, read"), findsOneWidget);
      await tap(tester, find.bySemanticsLabel('Remove ${grant['agent_name']}'));
      await tap(tester, find.byKey(const Key('confirm-run')));
      check(count(fake, 'DELETE /v1/byoagent/groups/g1/agent-grants/${grant['id']}')).equals(1);
    });

    testWidgets('bot settings send only what changed; adding a bot sends them', (tester) async {
      final watcher = (shape('group_bots') as List)[1] as Map<String, Object?>;
      final fake = aiBackend()
        ..on('PATCH /v1/bots/groups/$groupId/${watcher['id']}', watcher)
        ..on('POST /v1/bots/groups/$groupId', {'bot_id': watcher['id']});
      await open(tester, fake, BotScreen(groupId: groupId, botId: watcher['id']! as String, admin: true));
      await tester.enterText(find.byKey(const Key('setting-topics')), 'soil\nfungi');
      await tap(tester, find.byKey(const Key('bot-submit')));
      check(fake.lastBody('PATCH /v1/bots/groups/$groupId/${watcher['id']}'))
        .deepEquals({'config': {'topics': ['soil', 'fungi']}});

      // Back to what it was: still a change from what is saved now.
      fake.on('GET /v1/bots/groups/$groupId', [{...watcher, 'config': {'topics': ['soil', 'fungi']}}]);
      await open(tester, fake, BotScreen(key: const Key('again'), groupId: groupId, botId: watcher['id']! as String,
        admin: true));
      await tester.enterText(find.byKey(const Key('setting-topics')), '');
      await tap(tester, find.byKey(const Key('bot-submit')));
      check(fake.lastBody('PATCH /v1/bots/groups/$groupId/${watcher['id']}'))
        .deepEquals({'config': {'topics': null}});

      await open(tester, fake, AddBotScreen(groupId: groupId, installed: const {}));
      await tap(tester, find.text(watcher['name']! as String));
      await tap(tester, find.text('Add to group'));
      check(fake.lastBody('POST /v1/bots/groups/$groupId')).deepEquals({'bot_id': watcher['id'], 'config': {}});
    });

    testWidgets('a member allows a bot their own messages', (tester) async {
      final bot = {...(shape('group_bots') as List).first as Map<String, Object?>, 'shares_all_messages': true};
      final fake = aiBackend()
        ..on('GET /v1/bots/groups/$groupId', [bot])
        ..on('POST /v1/bots/groups/$groupId/${bot['id']}/sharing', bot);
      await open(tester, fake, BotScreen(groupId: groupId, botId: bot['id']! as String, admin: false));
      await tap(tester, find.byKey(const Key('share-messages')));
      check(fake.lastBody('POST /v1/bots/groups/$groupId/${bot['id']}/sharing')).deepEquals({'allow': true});
    });
  });

  group('connected AIs', () {
    testWidgets('explains where to start, copies the link, disconnects', (tester) async {
      String? copied;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String;
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
      final fake = aiBackend()..on('DELETE /v1/byoagent/connections/$grantId', {'grant_id': grantId});
      await open(tester, fake, const ConnectedAiScreen());
      expect(find.textContaining('You start in the AI app, not here'), findsOneWidget);
      expect(find.text('Flow test · AI · unverified app'), findsOneWidget);
      await tap(tester, find.byKey(const Key('copy-link')));
      check(copied).equals(shape('setup')['mcp_url'] as String);
      await tap(tester, find.byKey(Key('disconnect-$grantId')));
      await tap(tester, find.text('Yes, disconnect'));
      check(count(fake, 'DELETE /v1/byoagent/connections/$grantId')).equals(1);
    });

    testWidgets('permissions are saved; group access is sent as the whole set', (tester) async {
      final app = Connection.fromJson((shape('connections') as List).first as Map<String, Object?>);
      final fake = aiBackend()
        ..on('PATCH /v1/byoagent/connections/$grantId', (shape('connections') as List).first)
        ..on('PUT /v1/byoagent/agents/$appAgentId/groups', shape('agent_groups_put'));
      await open(tester, fake, PermissionsScreen(app: app));
      final posting = find.byKey(const Key('scope-groups.post'));
      check(tester.widget<CheckboxListTile>(posting).value).equals(false);
      await tap(tester, posting);
      await tap(tester, find.byKey(const Key('save-permissions')));
      check(fake.lastBody('PATCH /v1/byoagent/connections/$grantId')['scopes']).isA<List<Object?>>()
        .contains('groups.post');

      await open(tester, fake, AppGroupsScreen(app: app));
      await tap(tester, find.byKey(Key('group-$groupId-read')));
      check(fake.lastBody('PUT /v1/byoagent/agents/$appAgentId/groups')).deepEquals(
        {'groups': [{'group_id': groupId, 'scopes': ['read']}]});
    });
  });

  group('signed skills', () {
    testWidgets('install into a chosen place; authoring points to the web', (tester) async {
      final fake = aiBackend()
        ..on('GET /v1/signedskills/installs', <Object>[])
        ..on('POST /v1/signedskills/versions/$skillVersionId/install', shape('install'));
      await open(tester, fake, SkillScreen(versionId: skillVersionId));
      expect(find.text('Always cite sources.'), findsOneWidget);
      expect(find.text('What it tells the assistant'), findsOneWidget);
      await tap(tester, find.byKey(const Key('install-skill')));
      check(fake.lastBody('POST /v1/signedskills/versions/$skillVersionId/install'))
        .deepEquals({'target_kind': 'group', 'target_id': groupId});

      await open(tester, fake, const SignedSkillsScreen(initialTab: 2, webBase: 'https://app.example'));
      expect(find.textContaining('cannot be signed from the phone'), findsOneWidget);
      expect(find.text('Copy the link to write a skill'), findsOneWidget);
    });

    testWidgets('an installed skill is removed by an admin; a member only reads', (tester) async {
      final install = (shape('installs') as List).first as Map<String, Object?>;
      final fake = aiBackend()..on('DELETE /v1/signedskills/installs/${install['install_id']}',
        http.Response('', 204));
      await open(tester, fake, const SignedSkillsScreen(initialTab: 1));
      await tap(tester, find.byKey(Key('remove-skill-${install['install_id']}')));
      await tap(tester, find.byKey(const Key('confirm-run')));
      check(count(fake, 'DELETE /v1/signedskills/installs/${install['install_id']}')).equals(1);

      fake.on('GET /v1/signedskills/installs', shape('installs_member'));
      await open(tester, fake, const SignedSkillsScreen(key: Key('member'), initialTab: 1));
      expect(find.text('A group admin can change this.'), findsOneWidget);
    });
  });

  group('switched off', () {
    final screens = <String, Widget>{
      'drafts': const ApprovalsScreen(), 'my AI': const MyAiScreen(), 'rooms': const RoomsScreen(),
      'room': const RoomScreen(roomId: 'r'), 'connected': const ConnectedAiScreen(),
      'skills': const SignedSkillsScreen(), 'skill': const SkillScreen(versionId: 'v'),
      'bot': const BotScreen(groupId: 'g', botId: 'b', admin: true)};
    for (final MapEntry(key: name, value: child) in screens.entries) {
      testWidgets('$name asks the server for nothing', (tester) async {
        final fake = FakeBackend()..on('GET /v1/features', {'modules': <String, Object?>{}});
        await open(tester, fake, child);
        expect(find.text('This is not available yet.'), findsOneWidget);
        check(calls(fake)).deepEquals(['GET /v1/features']);
      });
    }

    testWidgets('Tools lists the AI screens only when they are on', (tester) async {
      await open(tester, aiBackend(into: everything())..on('GET /v1/features', {'modules': {'vault': 'ga'}}),
        const FeaturesHub());
      expect(find.text('My AI'), findsNothing);
      expect(find.text('Connected AIs'), findsNothing);
      final s = await open(tester, aiBackend(), const FeaturesHub(key: Key('on')));
      check(s.launchFeatures.isOn('agents')).isTrue();
      for (final t in ['My AI', 'AI drafts', 'AI study rooms', 'Connected AIs', 'Signed Skills']) {
        expect(find.text(t), findsOneWidget);
      }
    });
  });

  group('small phone, large text: nothing overflows', () {
    final app = Connection.fromJson((shape('connections') as List).first as Map<String, Object?>);
    final screens = <String, Widget Function()>{
      'drafts': () => const ApprovalsScreen(), 'my AI': () => const MyAiScreen(briefId: 'br1'),
      'rooms': () => const RoomsScreen(), 'room': () => RoomScreen(roomId: roomId),
      'exchange': () => const PrescreenScreen(id: 'ps1'),
      'assistant': () => GroupAssistantScreen(groupId: groupId, groupName: 'A group with a rather long name'),
      'connected': () => const ConnectedAiScreen(), 'permissions': () => PermissionsScreen(app: app),
      'app groups': () => AppGroupsScreen(app: app), 'app activity': () => AppActivityScreen(app: app),
      'skills': () => const SignedSkillsScreen(), 'installed': () => const SignedSkillsScreen(initialTab: 1),
      'skill': () => SkillScreen(versionId: skillVersionId),
      'bot': () => BotScreen(groupId: groupId, botId: botId, admin: true),
      'add bot': () => AddBotScreen(groupId: groupId, installed: const {})};
    for (final MapEntry(key: name, value: build) in screens.entries) {
      for (final width in [320.0, 430.0]) {
        testWidgets('$name at ${width.toInt()}', (tester) async {
          await open(tester, aiBackend(), build(), size: Size(width, 6000), textScale: 2);
          expect(find.text('Try again'), findsNothing);
          check(tester.takeException()).isNull();
        });
      }
    }
  });
}
