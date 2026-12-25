import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../../features/vault_key_change.dart';
import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_crypto.dart';
import '../vault_files.dart';
import '../vault_fingerprint.dart';
import '../vault_key_file.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_ui.dart';
import 'entries.dart' show OpenKeyFileScreen;
import 'recovery.dart';

/// Puts a restored key on this phone and, when the account uses another one, offers to make it the account's key.
/// Returns what to tell the member.
Future<String> adoptVaultKey(BuildContext context, VaultKeys keys, VaultIdentity id) async {
  await keys.adopt(id);
  final VaultKeyExists? other;
  try {
    other = (await keys.state()).exists;
  } on Object {
    return 'Your vault key is back on this phone. Agora could not be reached to check it with your account.';
  }
  if (other == null) return 'Your vault key is back on this phone.';
  if (context.mounted && await replaceVaultKeyFlow(context, keys, other, onPhone: true) != null) {
    return 'Your vault key is back on this phone and is your account\'s key again.';
  }
  return 'Your vault key is back on this phone. Your account still uses another key, so new shares to you are locked to that one.';
}

/// Restore from the key backup file, saved on the web or on a phone. True when a key was restored.
Future<bool> restoreFromKeyFile(BuildContext context, VaultKeys keys) async {
  final id = await openVault<VaultIdentity>(context, const OpenKeyFileScreen(title: 'Restore your vault key',
    action: 'Use this key', help: 'Choose the key backup file you saved on the web or on another phone '
      '("$vaultKeyFileName") and type the passphrase you saved it with.'));
  if (id == null || !context.mounted) return false;
  final said = await adoptVaultKey(context, keys, id);
  if (context.mounted) sayInVault(context, said);
  return true;
}

/// This phone's key: fingerprint, history, backup file, recovery, removal.
class VaultKeyScreen extends StatelessWidget {
  const VaultKeyScreen({super.key, required this.keys});

  final VaultKeys keys;

  @override
  Widget build(BuildContext context) {
    final vault = AgoraScope.of(context).features.vault;
    return Scaffold(
      appBar: AppBar(title: const Text('Vault key and backups')),
      body: AgoraLoader<(VaultIdentity?, List<KeyHistoryItem>, int)>(
        load: () async => (await keys.local(), await vault.keyHistory(), (await keys.earlier()).length),
        builder: (context, data, reload) {
          final (me, history, earlier) = data;
          final mine = me == null ? null : vaultFingerprint(me.publicKeyB64);
          return ListView(padding: const EdgeInsets.only(bottom: 24), children: [
            if (mine != null) ...[
              const SectionTitle("This phone's vault key"),
              VaultCode(formatFingerprint(mine), label: "Fingerprint of this phone's vault key"),
              const HelpText('Your key fingerprint. Connections can compare it with you before they share something with you.'),
            ] else const VaultNote('There is no vault key on this phone.'),
            const SectionTitle('Backups'),
            if (me != null) ListTile(leading: const AgoraGlyph('deposit'), title: const Text('Save a key backup file'),
              subtitle: const Text('To open the same vault on the web or on another phone'),
              onTap: () => openVault<void>(context, SaveKeyFileScreen(identity: me))),
            ListTile(leading: const AgoraGlyph('again'), title: const Text('Restore from a key backup file'),
              onTap: () async { if (await restoreFromKeyFile(context, keys) && context.mounted) await reload(); }),
            ListTile(leading: const AgoraGlyph('help'), title: const Text('Vault recovery'),
              subtitle: const Text('Recovery key and trusted contacts'),
              onTap: () async {
                await openVault<void>(context, VaultRecoveryScreen(keys: keys));
                if (context.mounted) await reload();
              }),
            if (history.isNotEmpty) const SectionTitle('Keys of your account'),
            for (final k in history.reversed) ListTile(
              title: Text(formatFingerprint(k.fingerprint, groups: 4), semanticsLabel:
                'Key starting ${formatFingerprint(k.fingerprint, groups: 4)}'),
              subtitle: Text([
                k.retiredAt == null ? 'In use since ${whenText(k.createdAt)}'
                  : 'Used from ${whenText(k.createdAt)} until ${whenText(k.retiredAt)}',
                if (k.fingerprint == mine) 'on this phone',
              ].join(' · '))),
            if (history.length > 1) const HelpText('If you see a change you did not make, change your password and sign out '
              'your other sessions.'),
            if (me != null) ...[
              const Divider(),
              ListTile(leading: Icon(Icons.delete_outline, color: Theme.of(context).colorScheme.error),
                title: const Text('Remove the key from this phone'),
                subtitle: const Text('It normally stays here when you sign out'),
                onTap: () async {
                  final gone = await confirmAndRun(context, title: 'Remove your vault key from this phone?', danger: true,
                    action: 'Remove key', body: 'Only do this if you have it elsewhere (a key backup file, another device or '
                      'your recovery key): without it, entries locked to this key can never be opened again.${switch (earlier) {
                        0 => '', 1 => ' This also removes an earlier key of yours kept here. Entries still locked with it need that key too.',
                        _ => ' This also removes $earlier earlier keys of yours kept here. Entries still locked with them need those keys too.'}}',
                    run: keys.forget);
                  if (gone && context.mounted) Navigator.pop(context);
                }),
            ],
          ]);
        }));
  }
}

/// Saves the vault key, locked with a passphrase, as a file the web and other phones can open.
class SaveKeyFileScreen extends StatefulWidget {
  const SaveKeyFileScreen({super.key, required this.identity});

  final VaultIdentity identity;

  @override
  State<SaveKeyFileScreen> createState() => _SaveKeyFileScreenState();
}

class _SaveKeyFileScreenState extends State<SaveKeyFileScreen> with VaultAction {
  final _first = TextEditingController();
  final _second = TextEditingController();

  @override
  void dispose() {
    _first.dispose();
    _second.dispose();
    super.dispose();
  }

  Future<void> _save() => act(() async {
    if (_first.text != _second.text) throw const VaultProblem('The two passphrases are not the same.');
    final text = await makeKeyFile(widget.identity, _first.text);
    if (!await VaultFiles.instance.save(vaultKeyFileName, utf8.encode(text))) return null;
    _first.clear();
    _second.clear();
    return 'Key backup saved. Keep the file and its passphrase in different places.';
  });

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Save a key backup file')),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      const HelpText('The file holds your vault key, locked with a passphrase. With both, you can open your vault on the '
        'web or on another phone. So can anyone else who has both.'),
      PassphraseField(controller: _first, label: 'Passphrase',
        help: 'At least $minPassphrase characters. A few unrelated words are easy to remember and hard to guess. Agora cannot reset it.'),
      PassphraseField(controller: _second, label: 'Repeat passphrase'),
      ...feedback,
      const HelpText('Locking it can take up to a minute on an older phone.'),
      VaultButton('Lock and save', busy: busy, working: 'Locking…', onPressed: _save),
    ]));
}
