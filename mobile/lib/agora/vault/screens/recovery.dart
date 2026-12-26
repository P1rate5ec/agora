import 'package:material_ui/material_ui.dart';

import '../../features/vault_key_change.dart';
import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_ui.dart';
import 'helping_others.dart';
import 'recovery_key.dart';
import 'recovery_request.dart';
import 'trusted_contacts.dart';

class _Overview {
  const _Overview(this.hasKey, this.backup, this.contacts, this.request, this.requestIsMine, this.held, this.incoming);

  final bool hasKey;
  final StoredBackup? backup;
  final RecoveryContacts contacts;
  final RecoveryRequest? request;

  /// The open request was started on this phone.
  final bool requestIsMine;
  final List<HeldShare> held;
  final List<IncomingRequest> incoming;
}

/// Ways back into the vault: the recovery key, trusted contacts, restoring on a new phone, and helping others.
/// All key material stays on the phone; Agora stores only what it cannot open.
class VaultRecoveryScreen extends StatelessWidget {
  const VaultRecoveryScreen({super.key, required this.keys});

  final VaultKeys keys;

  Future<_Overview> _load(VaultClient vault) async {
    // Asked for together; Future.wait passes on the first error as it is, so the screen can say what went wrong.
    final (key, backed, chosen, asked, holding, waiting) = (keys.local(), vault.backup(), vault.recoveryContacts(),
      vault.myRequest(), vault.held(), vault.incoming());
    await Future.wait<Object?>([key, backed, chosen, asked, holding, waiting]);
    final request = await asked;
    final open = request != null && request.isOpen ? request : null;
    return _Overview(await key != null, await backed, await chosen, open,
      open != null && await keys.recoveryKey(open.tempPublicKey) != null, await holding, await waiting);
  }

  @override
  Widget build(BuildContext context) {
    final vault = AgoraScope.of(context).features.vault;
    return Scaffold(
      appBar: AppBar(title: const Text('Vault recovery')),
      body: AgoraLoader<_Overview>(load: () => _load(vault), builder: (context, o, reload) {
        Future<void> go(Widget screen) async {
          final said = await openVault<String>(context, screen);
          if (!context.mounted) return;
          if (said != null) sayInVault(context, said);
          await reload();
        }
        Future<void> fresh(Future<void> Function() run, [String why = recoveryReauthText]) async {
          if (!await withFreshSignIn(context, why, run)) {
            throw const VaultProblem('You were not signed in again, so nothing was changed.');
          }
        }
        final backup = o.backup;
        final contacts = o.contacts;
        final names = [for (final c in contacts.contacts) c.name.isEmpty ? 'a former member' : c.name].join(', ');
        return ListView(padding: const EdgeInsets.only(bottom: 24), children: [
          const HelpText('Your vault is encrypted on your device (not independently reviewed yet), so Agora cannot bring '
            'it back for you. Set up a way back in before you need it.', padding: EdgeInsets.fromLTRB(16, 16, 16, 8)),
          if (o.request != null && !o.requestIsMine) VaultNote(kind: VaultNoteKind.problem,
            title: 'A recovery request for your account is open',
            'It was not started on this phone. If you did not start it on another device, cancel it and change your '
            'sign-in details.', actions: [TextButton(onPressed: () => go(RecoveryRequestScreen(keys: keys)),
              child: const Text('Look at the request'))]),
          for (final r in o.incoming) VaultNote(kind: VaultNoteKind.warning,
            title: '${r.name.isEmpty ? 'A connection' : r.name} asks for your help',
            'They want to get back into their vault. Speak to them before you approve.',
            actions: [FilledButton(onPressed: () => go(ApproveRecoveryScreen(keys: keys, request: r)),
              child: const Text('Answer'))]),
          const SectionTitle('Recovery key'),
          ActionRow(leading: const AgoraGlyph('key'),
            title: Text(backup == null ? 'No recovery key yet' : 'Recovery key is on'),
            subtitle: Text(backup == null ? 'Without one, losing your devices means losing your vault.'
              : 'Last changed ${dayText(backup.updatedAt)}'),
            below: true, actions: [
              if (o.hasKey) FilledButton(onPressed: () => go(RecoveryKeyScreen(keys: keys, replaces: backup)),
                child: Text(backup == null ? 'Set up a recovery key' : 'Replace')),
              if (backup != null) TextButton(onPressed: () async {
                if (await confirmAndRun(context, title: 'Turn off recovery?', action: 'Turn off', danger: true,
                    body: backup.previous.isEmpty ? "This deletes the backup and your trusted contacts' pieces."
                      : "This deletes all backups, also those of earlier vault keys, and your trusted contacts' pieces.",
                    run: () => fresh(vault.deleteBackup), problem: vaultProblemText)) {
                  await reload();
                }
              }, child: const Text('Turn off')),
            ]),
          if (backup != null && backup.previous.isNotEmpty) ActionRow(
            title: Text(backup.previous.length == 1 ? 'One backup of an earlier vault key is kept too'
              : '${backup.previous.length} backups of earlier vault keys are kept too'),
            subtitle: const Text('Each opens only with the recovery key you were shown then. Entries still locked with an '
              'earlier key need it.'),
            below: true, actions: [TextButton(onPressed: () async {
              if (await confirmAndRun(context, title: 'Delete earlier backups?', action: 'Delete', danger: true,
                  body: 'Entries still locked with an earlier vault key can then never be opened again, unless you have that '
                    'key elsewhere.', run: () => fresh(vault.deleteEarlierBackups),
                  problem: vaultProblemText)) {
                await reload();
              }
            }, child: const Text('Delete', semanticsLabel: 'Delete earlier backups'))]),
          const SectionTitle('Trusted contacts (optional)'),
          if (backup == null) const HelpText('Set up a recovery key first; trusted contacts each hold a piece of it.')
          else ...[
            ActionRow(leading: const AgoraGlyph('bond'),
              title: Text(contacts.contacts.isEmpty ? 'None chosen'
                : 'Any ${contacts.threshold} of ${contacts.contacts.length} can help you back in'),
              subtitle: contacts.contacts.isEmpty ? null : Text(names),
              below: true, actions: [
                OutlinedButton(onPressed: () => go(TrustedContactsScreen(keys: keys, backup: backup)),
                  child: Text(contacts.contacts.isEmpty ? 'Choose trusted contacts' : 'Change')),
                if (contacts.contacts.isNotEmpty) TextButton(onPressed: () async {
                  if (await confirmAndRun(context, title: 'Remove all trusted contacts?', action: 'Remove', danger: true,
                      run: () => fresh(vault.deleteRecoveryContacts, contactsReauthText), problem: vaultProblemText)) {
                    await reload();
                  }
                }, child: const Text('Remove', semanticsLabel: 'Remove trusted contacts')),
              ]),
            if (_contactsProblem(contacts) case final String p) VaultNote(p, kind: VaultNoteKind.warning),
          ],
          const SectionTitle('Lost your device or your key?'),
          ListTile(leading: const AgoraGlyph('again'), title: const Text('Restore with my recovery key'),
            onTap: () => go(RestoreWithKeyScreen(keys: keys))),
          ListTile(leading: const AgoraGlyph('help'),
            title: const Text('Restore with help from my trusted contacts'),
            subtitle: o.request == null ? null : const Text('A request is open'),
            onTap: () => go(RecoveryRequestScreen(keys: keys))),
          if (o.held.isNotEmpty) ...[
            const SectionTitle('Helping others recover'),
            const HelpText('These people chose you as a trusted contact. You hold one locked piece of their recovery key: '
              'you cannot read it, and it is useless on its own. If they lose their device, they will call you.'),
            for (final h in o.held) _heldRow(context, vault, h, reload),
          ],
        ]);
      }));
  }

  static String? _contactsProblem(RecoveryContacts c) {
    if (c.contacts.isEmpty) return null;
    if (!c.matchesBackup) return 'Their pieces belong to an older recovery key. Choose your contacts again.';
    String names(bool keyChanged) => [for (final x in c.contacts) if (!x.canHelp && x.keyChanged == keyChanged)
      x.name.isEmpty ? 'A former member' : x.name].join(', ');
    final (gone, newKey) = (names(false), names(true));
    if (gone.isEmpty && newKey.isEmpty) return null;
    final few = c.contacts.where((x) => x.canHelp).length < c.threshold;
    return '${gone.isEmpty ? '' : '$gone can no longer help, because you are not connected any more. '}'
      '${newKey.isEmpty ? '' : '$newKey can no longer help, because their vault key changed since: the piece they hold was '
        'made for the old one. '}'
      '${few ? 'Too few are left to get you back in. Choose your contacts again now.' : 'Choose your contacts again soon.'}';
  }

  Widget _heldRow(BuildContext context, VaultClient vault, HeldShare h, Future<void> Function() reload) {
    final name = h.name.isEmpty ? 'A connection' : h.name;
    return ActionRow(title: Text(name), actions: [TextButton(onPressed: () async {
      if (await confirmAndRun(context, title: 'Stop helping $name?', action: 'Stop helping',
          body: 'Your piece is deleted and they are told, so they can choose someone else.',
          run: () => vault.stopHolding(h.ownerId))) {
        await reload();
      }
    }, child: Text('Stop helping', semanticsLabel: 'Stop helping $name'))]);
  }
}

/// [VaultRecoveryScreen] from a notification.
class VaultRecoveryPage extends StatelessWidget {
  const VaultRecoveryPage({super.key});

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return VaultRecoveryScreen(keys: VaultKeys(s.store, s.features));
  }
}
