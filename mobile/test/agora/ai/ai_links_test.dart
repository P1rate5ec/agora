import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/ai/approvals_screen.dart';
import 'package:zulip/agora/ai/connected_ai_screen.dart';
import 'package:zulip/agora/ai/my_ai_screen.dart';
import 'package:zulip/agora/ai/room_screen.dart';
import 'package:zulip/agora/ai/rooms_screen.dart';
import 'package:zulip/agora/ai/skill_screen.dart';
import 'package:zulip/agora/ai/skills_screen.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/screens/group_detail.dart';

Object? opens(String kind, [Map<String, Object?> data = const {}]) =>
  linkFor(AgoraNotification(id: 'n', kind: kind, data: data))?.screen?.call();

void main() {
  test('AI notifications open the screen they are about', () {
    check(opens('agents.approval', {'approval_id': 'a'})).isA<ApprovalsScreen>();
    check(opens('byoagent.draft_failed')).isA<ApprovalsScreen>();
    check(opens('agents.brief', {'brief_id': 'br'})).isA<MyAiScreen>().has((s) => s.briefId, 'brief').equals('br');
    check(opens('agents.prescreen', {'prescreen_id': 'p'})).isA<MyAiScreen>()
      .has((s) => s.prescreenId, 'prescreen').equals('p');
    check(opens('agents.room_invite', {'group_id': 'r'})).isA<RoomsScreen>();
    check(opens('agents.room_summary', {'group_id': 'r'})).isA<RoomScreen>().has((s) => s.roomId, 'room').equals('r');
    check(opens('byoagent.group_access', {'group_id': 'g'})).isA<GroupDetailScreen>();
    check(opens('byoagent.group_access_removed', {'group_id': 'g'})).isA<ConnectedAiScreen>();
    check(opens('bots.installed', {'group_id': 'g', 'bot_id': 'b'})).isA<GroupDetailScreen>();
    check(opens('signedskills.update', {'link': '/signed-skills/v1'})).isA<SkillScreen>()
      .has((s) => s.versionId, 'version').equals('v1');
    check(opens('signedskills.withdrawn', {'link': '/signed-skills?tab=installed'})).isA<SignedSkillsScreen>()
      .has((s) => s.initialTab, 'tab').equals(1);
  });
}
