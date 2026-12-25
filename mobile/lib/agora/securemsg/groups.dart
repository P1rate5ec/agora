/// Small groups. Agora keeps who is in a group and lets members reach each other, but this phone decides whom it writes
/// to: someone who appears in Agora's list and was not accepted here is "joining", and nothing is sent until the member
/// says yes. People who left simply stop getting messages.
library;

import 'api.dart';
import 'models.dart';

String groupThread(String conv) => 'g:$conv';

/// Brings conversations in line with Agora's list of the member's groups. Never adds anyone to `members` by itself.
/// [all]: this is the whole list, so a group that is not in it was left.
void foldGroups(VaultState s, List<SecureGroup> groups, {bool all = true}) {
  for (final g in groups) {
    for (final m in g.members) {
      if (m.userId != s.userId && m.name.isNotEmpty) s.contact(m.userId).name = m.name;
    }
    if (g.myState != 'joined') continue;
    final others = [for (final m in g.members) if (m.userId != s.userId) m.userId];
    final known = s.conversations[s.convs[g.conv] ?? ''];
    if (known != null && !known.group) continue; // a one-to-one conversation never becomes a group
    // Joined from another device: start with nobody accepted here, so the member sees who is in it first.
    final c = s.conversations[groupThread(g.conv)] ??= _newGroup(g, []);
    s.convs[g.conv] = c.thread;
    c..version = g.version..owner = g.owner..left = false
      ..members = [for (final u in c.members) if (others.contains(u)) u];
    c.joining = [for (final u in others) if (!c.members.contains(u)) u];
  }
  final joined = {for (final g in groups) if (g.myState == 'joined') g.conv};
  final listed = {for (final g in groups) g.conv};
  for (final c in s.conversations.values) {
    if (c.group && !joined.contains(c.conv) && (all || listed.contains(c.conv))) c.left = true;
  }
}

Conversation _newGroup(SecureGroup g, List<String> members) => Conversation(thread: groupThread(g.conv), conv: g.conv, group: true,
  members: members, updated: DateTime.now().millisecondsSinceEpoch, owner: g.owner, version: g.version);

/// The member started this group, or accepted the invitation after seeing these people: they are the ones to write to.
Conversation openGroup(VaultState s, SecureGroup g, List<String> accepted, String? title) {
  final c = _newGroup(g, [for (final u in accepted) if (u != s.userId) u])..title = title;
  s.conversations[c.thread] = c;
  s.convs[g.conv] = c.thread;
  return c;
}

void acceptJoining(VaultState s, String thread, List<String> shown) {
  final c = s.conversations[thread];
  if (c == null) return;
  c.members = {...c.members, for (final u in c.joining) if (shown.contains(u)) u}.toList();
  c.joining = [for (final u in c.joining) if (!shown.contains(u)) u];
}
