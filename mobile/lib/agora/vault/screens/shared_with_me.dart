import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart' show AgoraApiException;
import '../../services.dart';
import '../../widgets/loader.dart';
import '../../widgets/member_avatar.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_content.dart';
import '../vault_crypto.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_ui.dart';
import 'content_view.dart';

String _from(VaultShare s) => s.ownerName ?? 'A connection';

/// What connections share with me, until its time limit.
class SharedWithMeTab extends StatefulWidget {
  const SharedWithMeTab({super.key, required this.keys, required this.identity});

  final VaultKeys keys;
  final VaultIdentity? identity;

  @override
  State<SharedWithMeTab> createState() => _SharedWithMeTabState();
}

class _SharedWithMeTabState extends State<SharedWithMeTab> with VaultAction, AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true;

  Future<void> _open(VaultShare s, Future<void> Function() reload) => act(() async {
    final services = AgoraScope.of(context);
    final SharedContent c;
    try {
      c = await services.features.vault.openShare(s.id);
    } on AgoraApiException catch (e) {
      if (e.statusCode != 410) rethrow;
      await reload();
      throw const VaultProblem('This is no longer shared with you.');
    }
    // An earlier key of mine still on this phone opens what was shared with it.
    List<int>? key;
    for (final id in [?widget.identity, ...await widget.keys.earlier()]) {
      try {
        key = await unwrapKey(c.wrappedKey, id);
        break;
      } on Object {
        // Locked to another key.
      }
    }
    if (key == null) {
      throw VaultProblem(c.recipientKeyChanged ? 'This was shared with your previous vault key. Ask them to share it again.'
        : "This phone's key does not open it. Ask them to share it again.");
    }
    final OpenedContent content;
    try {
      content = await openContent(c, key);
    } on Object {
      throw const VaultProblem('The content could not be decrypted. Ask them to share it again.');
    }
    var name = '';
    try {
      name = (await services.agora.me()).displayName;
    } on Object {
      // The code still marks the copy.
    }
    if (mounted) {
      await openVault<void>(context, SharedContentScreen(share: s, content: content,
        mark: VaultMark(name: name.isEmpty ? 'You' : name, watermarkId: c.watermarkId)));
    }
    return null;
  });

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final vault = AgoraScope.of(context).features.vault;
    return AgoraLoader<List<VaultShare>>(load: vault.sharedWithMe, builder: (context, list, reload) => ListView(children: [
      const HelpText('The person who shared something can see when you open it.', padding: EdgeInsets.fromLTRB(16, 16, 16, 8)),
      ...feedback,
      if (list.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text(
        'Nothing here. When a connection shares a vault entry with you, it shows here until its time limit.',
        textAlign: TextAlign.center)),
      for (final s in list) ActionRow(
        leading: MemberAvatar(userId: s.ownerId, name: _from(s)),
        title: Text('From ${_from(s)}'),
        subtitle: Text('Until ${whenText(s.expiresAt)}${s.recipientKeyChanged ? ' · locked to your previous key' : ''}'),
        actions: [OutlinedButton(onPressed: busy ? null : () => _open(s, reload),
          child: Text('Open', semanticsLabel: 'Open what ${_from(s)} shared'))]),
    ]));
  }
}

/// Someone else's entry, view-only and marked with my name. Gone from memory when the screen closes.
class SharedContentScreen extends StatelessWidget {
  const SharedContentScreen({super.key, required this.share, required this.content, required this.mark});

  final VaultShare share;
  final OpenedContent content;
  final VaultMark mark;

  @override
  Widget build(BuildContext context) {
    final m = content.meta;
    return Scaffold(
      appBar: AppBar(title: Text(m.title.isNotEmpty ? m.title : m.file?.name ?? 'From ${_from(share)}')),
      body: ListView(padding: const EdgeInsets.only(bottom: 24), children: [
        HelpText('Shared by ${_from(share)} until ${whenText(share.expiresAt)}'),
        ContentView(content: content, mark: mark),
      ]));
  }
}
