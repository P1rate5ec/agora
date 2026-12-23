import 'package:material_ui/material_ui.dart';

import '../api/group_admin.dart' show PersonRow;
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/member_avatar.dart';
import '../widgets/parts.dart';
import 'profile.dart';

/// The people this member is connected with: the row opens their profile, Message opens the private chat.
class ConnectionList extends StatelessWidget {
  const ConnectionList({super.key});

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return AgoraLoader<List<PersonRow>>(
      load: s.agora.groupAdmin.connections,
      builder: (context, people, reload) => people.isEmpty
        ? emptyList('No connections yet. Accepted requests become connections, each with a private chat.')
        : ListView(children: [for (final c in people) ActionRow(
            leading: MemberAvatar(userId: c.userId, name: c.displayName),
            title: Text(c.displayName),
            subtitle: Text(c.conversationId == null ? 'Connected' : 'Connected · private chat open'),
            onTap: () async {
              await Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => ProfileScreen(userId: c.userId)));
              await reload();
            },
            actions: [if (c.conversationId != null) OutlinedButton(key: Key('message-${c.userId}'),
              onPressed: () => s.push.openChat(c.conversationId),
              child: Text('Message', semanticsLabel: 'Message ${c.displayName}'))])]));
  }
}
