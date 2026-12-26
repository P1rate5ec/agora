import '../api/agora_client.dart';
import '../api/mvp_models.dart' show GroupMember;

/// An Agora member met in a chat.
typedef ChatPerson = ({String userId, String name});

/// Which Agora member a person in the chat app is. [match] when that is certain enough to act on after a question;
/// otherwise [others] to choose from (empty: not found).
typedef ChatPersonSearch = ({ChatPerson? match, List<ChatPerson> others});

/// How many of the member's groups are looked through for someone whose group is not known.
const _maxGroups = 20;

/// The chat app knows its own user ids, Agora its own. Agora says who the other person of a private chat is; in a
/// group the member list and the name (the same one: Agora sets it in the chat) decide.
Future<ChatPersonSearch> findChatPerson(AgoraClient api, {required int chatUserId, required String name,
    int? channelId}) async {
  final wanted = name.trim();
  final chats = await api.chatConversations();
  for (final c in chats) {
    if (!c.isDirect || c.userIds.length != 1) continue;
    final ids = c.memberIds;
    // Two people: it is them. With more accounts in it (Agora's own helper), the name must agree too.
    if (ids.contains(chatUserId) && (ids.length == 2 || c.title.trim() == wanted)) {
      return (match: (userId: c.userIds.single, name: wanted), others: const <ChatPerson>[]);
    }
  }

  final groups = [for (final c in chats)
    if (c.groupId case final String id when channelId == null || c.id == '$channelId') id];
  if (groups.isEmpty) return (match: null, others: const <ChatPerson>[]);
  final me = (await api.me()).userId;
  Future<List<GroupMember>> membersOf(String group) async {
    try {
      return await api.groupMembers(group);
    } catch (_) {
      if (channelId != null) rethrow;
      return const []; // one group that cannot be read (left a moment ago) does not hide the others
    }
  }
  final lists = await Future.wait([for (final g in groups.take(_maxGroups)) membersOf(g)]);
  final people = <String, ChatPerson>{for (final m in lists.expand((l) => l))
    if (!m.isAgent && m.userId != me) m.userId: (userId: m.userId, name: m.displayName)};
  final same = [for (final p in people.values) if (p.name.trim() == wanted) p];
  if (same.length == 1) return (match: same.single, others: const <ChatPerson>[]);
  if (same.isNotEmpty) return (match: null, others: same);
  // Their name differs from the chat's (just changed): choose from this group, never from every group at once.
  return (match: null, others: channelId == null ? const <ChatPerson>[] : people.values.toList());
}
