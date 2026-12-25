import 'package:material_ui/material_ui.dart';

import '../../api/model/model.dart' show DmMessage, Message, StreamMessage;
import '../../widgets/chat_host.dart';
import '../screens/about.dart';
import '../screens/profile.dart' show ReportDialog;
import '../screens/search.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart' show showAgoraSnack;
import '../widgets/safety_menu.dart';
import 'chat_people.dart';

/// Hosts the chat app in Agora's Chats tab: Agora's bottom bar is the only one, and Report, Block and About in the
/// chat app are Agora's own (`POST /v1/moderation/reports`, `POST /v1/moderation/blocks/{id}`).
class AgoraChatHost extends StatefulWidget {
  const AgoraChatHost({super.key, required this.child});

  final Widget child;

  @override
  State<AgoraChatHost> createState() => _AgoraChatHostState();
}

class _AgoraChatHostState extends State<AgoraChatHost> implements ChatHostActions {
  // Questions open from this context, above the chat app, so they look like the rest of Agora.

  @override
  String get homeTitle => 'Chats';

  @override
  void openAbout() => Navigator.of(context).push(
    MaterialPageRoute<void>(builder: (_) => const AboutAgoraScreen()));

  @override
  Future<void> reportMessage(Message message) async {
    final api = AgoraScope.of(context).agora;
    final r = await showDialog<(String, String)>(context: context, builder: (_) => const ReportDialog());
    if (r == null || !mounted) return;
    String? author;
    try {
      // Helps the moderators, who check it themselves; the report goes out without it too.
      author = (await findChatPerson(api, chatUserId: message.senderId, name: message.senderFullName,
        channelId: _channelOf(message))).match?.userId;
    } catch (_) {}
    try {
      await api.report(kind: 'chat_message', targetId: '${message.id}', targetUserId: author,
        reason: r.$1, details: r.$2);
      if (mounted) showAgoraSnack(context, 'Report sent to moderators');
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'send the report');
    }
  }

  static int? _channelOf(Message m) => switch (m) {
    StreamMessage(:final streamId) => streamId,
    DmMessage() => null,
  };

  @override
  Future<void> reportPerson({required int userId, required String name, int? channelId}) async {
    final p = await _find('report', userId, name, channelId);
    if (p == null || !mounted) return;
    await reportContent(context, kind: 'user', targetId: p.userId, targetUserId: p.userId);
  }

  @override
  Future<void> blockPerson({required int userId, required String name, int? channelId}) async {
    final api = AgoraScope.of(context).agora;
    final p = await _find('block', userId, name, channelId);
    if (p == null || !mounted) return;
    await confirmBlock(context, p.name, () => api.block(p.userId));
  }

  /// The member behind someone in the chat app; asks when that is not certain. Null: not found, or cancelled.
  Future<ChatPerson?> _find(String verb, int userId, String name, int? channelId) async {
    final ChatPersonSearch found;
    try {
      found = await findChatPerson(AgoraScope.of(context).agora, chatUserId: userId, name: name,
        channelId: channelId);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'find this person');
      return null;
    }
    if (found.match != null || !mounted) return found.match;
    if (found.others.isEmpty) {
      final search = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
        title: Text("Couldn't find $name in Agora"),
        content: Text('They may have left, or changed their name. Search for them to $verb them from their profile.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Search')),
        ]));
      if (search == true && mounted) {
        await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const SearchScreen()));
      }
      return null;
    }
    return showDialog<ChatPerson>(context: context, builder: (c) => SimpleDialog(
      title: Text('Who do you want to $verb?'),
      children: [for (final p in found.others) SimpleDialogOption(
        onPressed: () => Navigator.pop(c, p),
        child: Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text(p.name)))]));
  }

  @override
  Widget build(BuildContext context) => ChatHost(actions: this, child: widget.child);
}
