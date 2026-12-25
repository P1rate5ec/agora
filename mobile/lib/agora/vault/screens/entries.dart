import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_content.dart';
import '../vault_crypto.dart';
import '../vault_key_file.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_files.dart';
import '../vault_ui.dart';
import 'entry.dart';
import 'new_entry.dart';
import 'proof.dart';

/// An entry with what this phone could read of it. [key] null: locked with another key, or damaged.
class VaultRow {
  const VaultRow(this.entry, this.key, this.meta);

  final VaultEntry entry;
  final List<int>? key;
  final VaultMeta meta;

  String get name => key == null ? 'Locked with an earlier key'
    : meta.title.isNotEmpty ? meta.title : meta.file?.name ?? 'Untitled entry';

  /// "Idea · stamped 2026-12-23 14:05 · shared with 2 people"
  String get details => [
    vaultKinds[entry.kind] ?? 'Entry',
    entry.timestamp == null ? 'waiting for its time stamp' : 'stamped ${whenText(entry.timestamp!.at)}',
    if (entry.activeShares == 1) 'shared with one person',
    if (entry.activeShares > 1) 'shared with ${entry.activeShares} people',
  ].join(' · ');
}

/// Titles are encrypted too: read them here with each entry's own key (the list carries no content).
Future<List<VaultRow>> readRows(List<VaultEntry> entries, VaultIdentity? me) async {
  if (me == null) return [for (final e in entries) VaultRow(e, null, const VaultMeta())];
  final seed = me.seed;
  // Each row costs a key exchange; a page of them would make the list stutter.
  final read = await vaultWork(entries.length * 15000, () async {
    final id = await VaultIdentity.fromSeed(seed);
    return [for (final e in entries) await _readable(e, id)];
  });
  return [for (final (i, (key, meta)) in read.indexed) VaultRow(entries[i], key, meta)];
}

Future<(List<int>?, VaultMeta)> _readable(VaultEntry e, VaultIdentity id) async {
  try {
    final key = await unwrapKey(e.ownerWrappedKey!, id);
    return (key, readMeta(await decryptMeta(e.encryptedMeta, key)));
  } on Object {
    return (null, const VaultMeta());
  }
}

/// My entries: list, open, and the way back in for entries locked with an earlier key.
class VaultEntriesTab extends StatefulWidget {
  const VaultEntriesTab({super.key, required this.keys, required this.identity, required this.header,
    this.settled = true});

  final VaultKeys keys;

  /// This phone's key is the account's: entries are moved only to that one.
  final bool settled;

  /// Null: the account's key is not on this phone, so nothing here can be opened.
  final VaultIdentity? identity;

  /// Notes about the key, above the list.
  final List<Widget> header;

  @override
  State<VaultEntriesTab> createState() => VaultEntriesTabState();
}

class VaultEntriesTabState extends State<VaultEntriesTab> with VaultAction, AutomaticKeepAliveClientMixin {
  final List<VaultRow> _older = [];
  bool _end = true;
  Future<void> Function()? _reload;

  @override
  bool get wantKeepAlive => true;

  @override
  void didUpdateWidget(VaultEntriesTab oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Another key: what can be read has changed.
    if (oldWidget.identity?.publicKeyB64 != widget.identity?.publicKeyB64) {
      WidgetsBinding.instance.addPostFrameCallback((_) { if (mounted) refresh(); });
    }
  }

  VaultClient get _vault => AgoraScope.of(context).features.vault;

  Future<List<VaultRow>> _load(int offset) async {
    final list = await _vault.entries(offset: offset);
    _end = list.length < VaultClient.page;
    return readRows(list, widget.identity);
  }

  Future<List<VaultRow>> _first() async {
    final rows = await _load(0);
    _older.clear();
    return rows;
  }

  Future<void> add() async {
    final done = await openVault<String>(context, NewVaultEntryScreen(identity: widget.identity!));
    if (done == null || !mounted) return;
    showAgoraSnack(context, done);
    await _reload?.call();
  }

  /// After the key on this phone may have changed.
  Future<void> refresh() async => _reload?.call();

  Future<void> _open(VaultRow r) async {
    final said = await openVault<String>(context, VaultEntryScreen(row: r));
    if (!mounted) return;
    if (said != null) showAgoraSnack(context, said);
    await _reload?.call();
  }

  /// Entries locked to one of [ids] get locked to the current key. The entry key moves; the content and its time stamp
  /// stay as they are.
  Future<int> _move(List<VaultRow> locked, List<VaultIdentity> ids) async {
    var n = 0;
    for (final r in locked) {
      for (final id in ids) {
        final List<int> key;
        try {
          key = await unwrapKey(r.entry.ownerWrappedKey!, id);
        } on Object {
          continue;
        }
        await _vault.rewrap(r.entry.id, await wrapKey(key, widget.identity!.publicKeyB64));
        n++;
        break;
      }
    }
    return n;
  }

  Future<void> _moveWith(List<VaultRow> locked, Future<List<VaultIdentity>?> Function() keys) => act(() async {
    final ids = await keys();
    if (ids == null) return null;
    final int n;
    try {
      n = await _move(locked, ids);
    } finally {
      await _reload?.call();
    }
    if (n == 0) throw const VaultProblem('That key does not open these entries. Try another key backup file.');
    return n == 1 ? 'Done. That entry opens with your current key now.' : 'Done. $n entries open with your current key now.';
  });

  Future<List<VaultIdentity>?> _fromFile() async {
    final id = await openVault<VaultIdentity>(context, const OpenKeyFileScreen(
      title: 'Earlier key', action: 'Open with this key',
      help: 'Choose the backup file of the vault key you had before. It is used once, to move your entries to your current key.'));
    return id == null ? null : [id];
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return AgoraLoader<(List<VaultRow>, List<VaultIdentity>)>(
      load: () async => (await _first(), await widget.keys.earlier()),
      builder: (context, data, reload) {
        _reload = reload;
        final rows = [...data.$1, ..._older];
        final locked = [for (final r in rows) if (r.key == null && r.entry.ownerWrappedKey != null) r];
        return ListView(padding: const EdgeInsets.only(bottom: 96), children: [
          ...widget.header,
          ...feedback,
          if (widget.settled && widget.identity != null && locked.isNotEmpty) VaultNote(kind: VaultNoteKind.warning,
            title: locked.length == 1 ? 'One entry is locked with an earlier vault key'
              : '${locked.length} entries are locked with an earlier vault key',
            data.$2.isEmpty ? 'With the backup file of that key, your current key can open them too.'
              : 'An earlier key is still on this phone. Use it once and your current key opens them too.',
            actions: [
              if (data.$2.isNotEmpty) FilledButton(onPressed: busy ? null : () => _moveWith(locked, () async => data.$2),
                child: Text(busy ? 'Working…' : 'Move to my current key')),
              OutlinedButton(onPressed: busy ? null : () => _moveWith(locked, _fromFile),
                child: const Text('Use a key backup file')),
            ]),
          const SectionTitle('My entries'),
          if (rows.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Column(children: [
            AgoraGlyph('storehouse', size: 40),
            SizedBox(height: 12),
            Text('No entries yet. Save an idea, a method or a file: it is encrypted on this phone and gets a time stamp.',
              textAlign: TextAlign.center),
          ])),
          for (final r in rows) ListTile(
            leading: AgoraGlyph(r.key == null ? 'key' : r.meta.file != null ? 'discourse' : 'storehouse'),
            title: Text(r.name), subtitle: Text(r.details), onTap: () => _open(r)),
          if (!_end) VaultButton('Show older entries', busy: busy, working: 'Loading…', primary: false,
            onPressed: () => act(() async {
              final next = await _load(rows.length);
              _older.addAll(next);
              return null;
            })),
          const Divider(),
          ListTile(leading: const AgoraGlyph('seal'), title: const Text('Check a proof file'),
            subtitle: const Text('Does this content match a time stamp? Checked on this phone.'),
            onTap: () => openVault<void>(context, const ProofCheckScreen())),
        ]);
      });
  }
}

/// Choose a key backup file and type its passphrase. Closes with the key.
class OpenKeyFileScreen extends StatefulWidget {
  const OpenKeyFileScreen({super.key, required this.title, required this.action, required this.help});

  final String title;
  final String action;
  final String help;

  @override
  State<OpenKeyFileScreen> createState() => _OpenKeyFileScreenState();
}

class _OpenKeyFileScreenState extends State<OpenKeyFileScreen> with VaultAction {
  final _pass = TextEditingController();
  Map<String, Object?>? _file;

  @override
  void dispose() {
    _pass.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.title)),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      HelpText(widget.help),
      ActionRow(title: Text(_file == null ? 'No file chosen' : 'Key backup file chosen'), actions: [
        OutlinedButton(onPressed: busy ? null : () => act(() async {
          final text = await pickTextFile();
          if (text != null) _file = parseKeyFile(text);
          return null;
        }), child: Text(_file == null ? 'Choose a file' : 'Change'))]),
      PassphraseField(controller: _pass, label: 'The passphrase it was saved with'),
      ...feedback,
      const HelpText('Opening it can take up to a minute on an older phone.'),
      VaultButton(widget.action, busy: busy, working: 'Opening…', onPressed: _file == null ? null : () => act(() async {
        final id = await openKeyFile(_file!, _pass.text);
        if (context.mounted) Navigator.pop(context, id);
        return null;
      })),
    ]));
}
