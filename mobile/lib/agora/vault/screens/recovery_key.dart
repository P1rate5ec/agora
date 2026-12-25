import 'dart:math';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_crypto.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_recovery.dart';
import '../vault_ui.dart';
import 'key.dart' show adoptVaultKey;

/// The ids a member's backup and pieces may be bound to: the Agora member id, and the sign-in id older web versions used.
Future<Set<String>> recoveryIds(AgoraServices s) async =>
  {(await s.agora.me()).userId, ?signInIdOf(await s.tokens.accessToken())};

/// The member's backup, or a plain message when there is none.
Future<StoredBackup> requireBackup(AgoraServices s) async => await s.features.vault.backup()
  ?? (throw const VaultProblem('There is no recovery backup for your account.'));

/// Make (or replace) the recovery key. It is made here and shown once; the backup is sent only after the member types
/// one group back. The server gets what it cannot open, never the key.
class RecoveryKeyScreen extends StatefulWidget {
  const RecoveryKeyScreen({super.key, required this.keys, required this.replacing});

  final VaultKeys keys;
  final bool replacing;

  @override
  State<RecoveryKeyScreen> createState() => _RecoveryKeyScreenState();
}

class _RecoveryKeyScreenState extends State<RecoveryKeyScreen> with VaultAction {
  final _typed = TextEditingController();
  Uint8List? _key;
  String _text = '';
  int _ask = 0;

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  Future<void> _make() => act(() async {
    final key = vaultRandom(32);
    _text = await formatRecoveryKey(key);
    _ask = Random.secure().nextInt(_text.split('-').length - 1); // never the checksum group
    _key = key;
    return null;
  });

  Future<void> _turnOn() => act(() async {
    final s = AgoraScope.of(context);
    if (plainKeyText(_typed.text) != _text.split('-')[_ask]) {
      throw const VaultProblem('That group does not match. Check what you saved.');
    }
    final me = await widget.keys.local();
    if (me == null) throw const VaultProblem('There is no vault key on this phone.');
    await s.features.vault.putBackup(await encryptBackup(_key!, (await s.agora.me()).userId, me));
    if (mounted) {
      Navigator.pop(context, 'Recovery key saved. Keep it somewhere safe: Agora cannot show it again or reset it.');
    }
    return null;
  });

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Recovery key')),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      if (_key == null) ...[
        const HelpText('A recovery key is a long code that brings your vault back on a new device. It is made on this phone; '
          'Agora never sees it.'),
        if (widget.replacing) const VaultNote(kind: VaultNoteKind.warning, 'A new key makes the old one useless and clears '
          'your trusted contacts, so you would choose them again.'),
        ...feedback,
        VaultButton('Make my recovery key', busy: busy, onPressed: _make),
      ] else ...[
        const VaultNote(kind: VaultNoteKind.warning, title: 'Write this down or save it in a password manager now',
          'It is shown only once. Anyone with it and access to your account can open your vault.'),
        VaultCode(_text, label: 'Your new recovery key'),
        VaultButton('Copy', busy: false, primary: false, onPressed: () => act(() async {
          await Clipboard.setData(ClipboardData(text: _text));
          return 'Copied. Paste it into your password manager, then clear the clipboard.';
        })),
        Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: TextField(controller: _typed, maxLength: 4,
          autocorrect: false, enableSuggestions: false, textCapitalization: TextCapitalization.characters,
          decoration: InputDecoration(labelText: 'Type group ${_ask + 1} to confirm', helperMaxLines: 3,
            helperText: 'Count the groups of four from the start.', counterText: ''))),
        ...feedback,
        VaultButton('I saved it, turn on recovery', busy: busy, working: 'Saving…', onPressed: _turnOn),
      ],
    ]));
}

/// Bring the vault key back with the recovery key.
class RestoreWithKeyScreen extends StatefulWidget {
  const RestoreWithKeyScreen({super.key, required this.keys});

  final VaultKeys keys;

  @override
  State<RestoreWithKeyScreen> createState() => _RestoreWithKeyScreenState();
}

class _RestoreWithKeyScreenState extends State<RestoreWithKeyScreen> with VaultAction {
  final _typed = TextEditingController();

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  Future<void> _restore() => act(() async {
    final s = AgoraScope.of(context);
    final key = await parseRecoveryKey(_typed.text);
    final id = await decryptBackup(key, await recoveryIds(s), await requireBackup(s));
    if (!mounted) return null;
    final said = await adoptVaultKey(context, widget.keys, id);
    if (mounted) Navigator.pop(context, said);
    return null;
  });

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Restore with recovery key')),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: TextField(controller: _typed, minLines: 2, maxLines: 4,
        autocorrect: false, enableSuggestions: false, textCapitalization: TextCapitalization.characters,
        decoration: const InputDecoration(labelText: 'Recovery key', helperMaxLines: 3,
          helperText: '14 groups of 4 characters. Spaces, dashes and small letters are fine.'))),
      ...feedback,
      const HelpText('If this phone has another vault key, that one is kept as an earlier key.'),
      VaultButton('Restore my vault key', busy: busy, working: 'Restoring…', onPressed: _restore),
    ]));
}
