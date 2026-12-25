import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart' show AgoraApiException;
import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_content.dart';
import '../vault_crypto.dart' show commitLegacy;
import '../vault_problem.dart';
import '../vault_ui.dart';
import 'content_view.dart';
import 'entries.dart';
import 'proof.dart';
import 'share.dart';

/// One of my entries: its content, and what can be done with it.
class VaultEntryScreen extends StatelessWidget {
  const VaultEntryScreen({super.key, required this.row});

  final VaultRow row;

  Future<OpenedContent> _open(BuildContext context) async {
    final full = await AgoraScope.of(context).features.vault.entry(row.entry.id);
    try {
      return await openContent(full, row.key!);
    } on Object {
      throw const VaultProblem('This entry could not be decrypted. It may be damaged.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final e = row.entry;
    final key = row.key;
    return Scaffold(
      appBar: AppBar(title: Text(row.name)),
      body: ListView(padding: const EdgeInsets.only(bottom: 24), children: [
        HelpText('${row.details}${e.commitAlg == commitLegacy ? ' · made with the older kind of seal' : ''}'),
        if (key == null) const VaultNote('This entry is locked with a vault key that is not in use on this phone. '
          'Go back to see how to open it.')
        else _Content(load: () => _open(context)),
        const Divider(),
        if (key != null) ListTile(leading: const AgoraGlyph('bond'), title: const Text('Share'),
          subtitle: const Text('Who has it, and letting one more person view it'),
          onTap: () => openVault<void>(context, ShareEntryScreen(row: row))),
        ListTile(leading: const AgoraGlyph('ledger'), title: const Text('Access history'),
          subtitle: const Text('Who opened it, and when'),
          onTap: () => openVault<void>(context, EntryHistoryScreen(entryId: e.id))),
        if (key != null) ListTile(leading: const AgoraGlyph('seal'), title: const Text('Time stamp and proof'),
          subtitle: const Text('What it proves, and the file to prove it later'),
          onTap: () => openVault<void>(context, EntryProofScreen(row: row))),
        ListTile(leading: Icon(Icons.delete_outline, color: Theme.of(context).colorScheme.error), title: const Text('Delete'),
          onTap: () async {
            final vault = AgoraScope.of(context).features.vault;
            final gone = await confirmAndRun(context, danger: true, action: 'Delete',
              title: key == null ? 'Delete this entry?' : 'Delete "${row.name}"?',
              body: 'It cannot be brought back, and everyone you shared it with loses it. Only the time stamp stays, '
                'which reveals nothing by itself.',
              run: () async {
                try {
                  await vault.remove(e.id);
                } on AgoraApiException catch (x) {
                  if (x.statusCode != 404) rethrow; // gone: an earlier try did it, and only the answer got lost
                }
              });
            if (gone && context.mounted) Navigator.pop(context, 'Deleted.');
          }),
      ]));
  }
}

/// Loads the content once; it is dropped from memory when the screen closes.
class _Content extends StatefulWidget {
  const _Content({required this.load});

  final Future<OpenedContent> Function() load;

  @override
  State<_Content> createState() => _ContentState();
}

class _ContentState extends State<_Content> {
  late Future<OpenedContent> _content = widget.load();

  @override
  Widget build(BuildContext context) => FutureBuilder(future: _content, builder: (context, snap) => switch (snap) {
    AsyncSnapshot(hasData: true, :final data?) => ContentView(content: data),
    AsyncSnapshot(hasError: true, :final error?) => VaultNote(vaultProblemText(error), kind: VaultNoteKind.problem,
      title: 'Could not open it', actions: [
        TextButton(onPressed: () => setState(() { _content = widget.load(); }), child: const Text('Try again'))]),
    _ => const Padding(padding: EdgeInsets.all(32),
      child: Center(child: CircularProgressIndicator(semanticsLabel: 'Opening'))),
  });
}

const _did = {
  'view': 'opened it',
  'denied_expired': 'tried to open it after the time limit',
  'denied_revoked': 'tried to open it after you stopped sharing',
  'denied_unavailable': 'tried to open it but is no longer allowed to',
};

/// Every time the encrypted copy was sent to someone's device, or refused.
class EntryHistoryScreen extends StatelessWidget {
  const EntryHistoryScreen({super.key, required this.entryId});

  final String entryId;

  @override
  Widget build(BuildContext context) {
    final vault = AgoraScope.of(context).features.vault;
    return Scaffold(
      appBar: AppBar(title: const Text('Access history')),
      body: AgoraLoader<List<AccessEvent>>(load: () => vault.accessLog(entryId), builder: (context, log, _) => ListView(children: [
        const HelpText('"Opened" means the encrypted copy was sent to their device. Agora cannot see whether they read it, '
          'or kept a copy.'),
        if (log.isEmpty) const ListTile(title: Text('Nobody has opened this entry.')),
        for (final a in log.reversed) ListTile(
          title: Text('${a.name ?? 'Someone no longer on Agora'} ${_did[a.action] ?? 'tried to open it'}'),
          subtitle: Text(whenText(a.at))),
      ])));
  }
}
