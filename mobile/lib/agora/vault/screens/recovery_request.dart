import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_crypto.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_recovery.dart';
import '../vault_ui.dart';
import 'key.dart' show adoptVaultKey;
import 'recovery_key.dart' show recoveryIds, requireBackup;

const _states = {'pending': 'has not answered yet', 'approved': 'approved', 'declined': 'declined'};

/// Restore with help from trusted contacts: ask, read them the safety code, wait a day, finish.
class RecoveryRequestScreen extends StatefulWidget {
  const RecoveryRequestScreen({super.key, required this.keys});

  final VaultKeys keys;

  @override
  State<RecoveryRequestScreen> createState() => _RecoveryRequestScreenState();
}

class _RecoveryRequestScreenState extends State<RecoveryRequestScreen> with VaultAction {
  /// The latest request; the temporary key and safety code only when it was started on this phone.
  Future<(RecoveryRequest?, VaultIdentity?, String?)> _load() async {
    final r = await AgoraScope.of(context).features.vault.myRequest();
    final temp = r == null || !r.isOpen ? null : await widget.keys.recoveryKey(r.tempPublicKey);
    if (temp == null) return (r, null, null);
    // From this phone's own key, not from what the server sent back.
    return (r, temp, await safetyCode(temp.publicKeyB64));
  }

  Future<void> _start(Future<void> Function() reload) async {
    final vault = AgoraScope.of(context).features.vault;
    var tried = false;
    await confirmAndRun(context, title: 'Ask your trusted contacts?', action: 'Ask them',
      body: 'They get a notice, and you get an alert. Nothing is released until 24 hours after you ask.', run: () async {
        // Kept before it is sent, beside the key of an earlier request: nothing else opens the pieces of either.
        final temp = await widget.keys.nextRecoveryKey();
        tried = true;
        try {
          await vault.createRequest(temp.publicKeyB64);
        } on Object catch (e) {
          if (!outcomeUnknown(e)) rethrow;
          final now = await vault.myRequest(); // only the answer got lost?
          if (now == null || !now.isOpen || now.tempPublicKey != temp.publicKeyB64) rethrow;
        }
      });
    if (tried && mounted) await reload(); // also after a failure: what is open now decides what is shown
  }

  Future<void> _cancel(RecoveryRequest r, bool mine, Future<void> Function() reload) async {
    final vault = AgoraScope.of(context).features.vault;
    final done = await confirmAndRun(context, title: 'Cancel this recovery request?', action: 'Cancel request',
      cancel: 'Keep it', danger: true, run: () async {
        await vault.cancelRequest(r.id);
        if (mine) await widget.keys.saveRecoveryKey(null);
      });
    if (done) await reload();
  }

  Future<void> _finish(RecoveryRequest r, VaultIdentity temp) => act(() async {
    final s = AgoraScope.of(context);
    final backup = await requireBackup(s);
    final ids = await recoveryIds(s);
    final key = await combineShares(r.shares, temp, ids, backup.keyCheck);
    final id = await decryptBackup(key, ids, backup);
    if (!mounted) return null;
    final said = await adoptVaultKey(context, widget.keys, id);
    // The vault key is safe on the phone by now; an unfinished request only stays open until it runs out.
    try {
      await s.features.vault.completeRequest(r.id);
      await widget.keys.saveRecoveryKey(null);
    } on Object {
      // Shown as open next time; it can be cancelled then.
    }
    if (mounted) Navigator.pop(context, '$said Make a new recovery key now, because this one was put together for the request.');
    return null;
  });

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Help from contacts')),
    body: AgoraLoader<(RecoveryRequest?, VaultIdentity?, String?)>(load: _load, builder: (context, data, reload) {
      final (r, temp, code) = data;
      return ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
        if (r == null || !r.isOpen) ...[
          const HelpText('Your trusted contacts get a notice. Each must confirm it is really you by a call or in person before '
            'approving. For your safety, nothing is released until 24 hours after you ask, and you get an alert so you can '
            'cancel if it was not you.'),
          VaultButton('Ask my trusted contacts', busy: busy, onPressed: () => _start(reload)),
        ] else ...[
          if (temp == null) const VaultNote(kind: VaultNoteKind.problem, 'This request was not started on this phone. If it '
            'was not you, cancel it now and change your sign-in details. If it was you, finish it on the device you started it on.'),
          if (code != null) ...[
            const SectionTitle('Safety code for your contacts'),
            VaultCode(code, label: 'Safety code'),
            const HelpText('Call each contact, or meet them, and read it out. They need all 25 digits. Do not send it by message.'),
          ],
          SectionTitle('${r.approvals} of ${r.threshold} approvals'),
          for (final c in r.contacts) ListTile(dense: true,
            title: Text('${c.name.isEmpty ? 'A former member' : c.name} ${_states[c.state] ?? 'has not answered yet'}')),
          HelpText('${r.released ? 'The waiting period is over.' : 'You can finish after ${whenText(r.releaseAt)}.'} '
            'The request ends ${whenText(r.expiresAt)}.'),
          ...feedback,
          if (r.released && temp != null && r.approvals >= r.threshold)
            VaultButton('Finish recovery', busy: busy, working: 'Recovering…', onPressed: () => _finish(r, temp)),
          VaultButton('Check again', busy: busy, primary: false, onPressed: () => act(() async {
            await reload();
            return null;
          })),
          VaultButton('Cancel request', busy: busy, primary: false, onPressed: () => _cancel(r, temp != null, reload)),
        ],
      ]);
    }));
}
