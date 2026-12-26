import 'package:material_ui/material_ui.dart';

import '../../api/group_admin.dart' show PersonRow;
import '../../api/json_http.dart' show AgoraApiException;
import '../../features/vault_key_change.dart';
import '../../services.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_recovery.dart';
import '../vault_ui.dart';
import 'key_check.dart';

/// Choose 3 to 5 connections. The recovery key is split on this phone and each piece is locked to that contact's vault
/// key before it is sent; no single contact, and not Agora, can put the key together.
class TrustedContactsScreen extends StatefulWidget {
  const TrustedContactsScreen({super.key, required this.keys, required this.backup});

  final VaultKeys keys;
  final StoredBackup backup;

  @override
  State<TrustedContactsScreen> createState() => _TrustedContactsScreenState();
}

class _TrustedContactsScreenState extends State<TrustedContactsScreen> with VaultAction {
  final _typed = TextEditingController();
  final Set<String> _picked = {};
  int? _needed;
  final Map<String, RecipientKey?> _keys = {};
  final Set<String> _acks = {};

  /// Raised to look at every key again.
  int _round = 0;

  bool _ready(String id) {
    final k = _keys[id];
    return k != null && !k.inconsistent && (!k.needsAck || _acks.contains(id));
  }

  int get _threshold => _needed ?? defaultThreshold(_picked.length);

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  Future<void> _save(List<PersonRow> people) => act(() async {
    final s = AgoraScope.of(context);
    final vault = s.features.vault;
    final key = await parseRecoveryKey(_typed.text);
    if (await keyCheck(key) != widget.backup.keyCheck) {
      throw const VaultProblem('That recovery key does not match your backup.');
    }
    // Locked to exactly the keys whose safety numbers are shown; the server refuses if one changed meanwhile.
    final keys = [for (final p in people) if (_picked.contains(p.userId)) (p.userId, _keys[p.userId]!.publicKey)];
    final owner = (await s.agora.me()).userId;
    final pieces = [for (final e in await makeShareEnvelopes(key, owner, _threshold, keys))
      {...e, 'acknowledge_key_change': _acks.contains(e['contact_id']) && _keys[e['contact_id']]!.needsAck}];
    if (!mounted) return null;
    try {
      if (!await withFreshSignIn(context, contactsReauthText, () => vault.putRecoveryContacts(_threshold, pieces))) {
        throw const VaultProblem('You were not signed in again, so nothing was changed.');
      }
    } on AgoraApiException catch (e) {
      if (e.statusCode != 409) rethrow;
      if (mounted) setState(() { _round++; _keys.clear(); _acks.clear(); });
      throw const VaultProblem('Something changed meanwhile, so nothing was sent. Look at the keys again, then save.');
    }
    if (mounted) Navigator.pop(context, 'Trusted contacts saved. We let them know.');
    return null;
  });

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Trusted contacts')),
    body: AgoraLoader<(List<PersonRow>, String)>(load: () async {
        final s = AgoraScope.of(context);
        // The key on this phone if there is one: the server cannot have swapped that.
        final mine = (await widget.keys.local())?.publicKeyB64;
        return (await s.agora.groupAdmin.connections(),
          mine ?? (await s.features.vault.contactKey((await s.agora.me()).userId)).publicKey);
      },
      builder: (context, data, _) {
        final (people, mine) = data;
        if (people.length < minTrusted) {
          return emptyList('You need at least $minTrusted connections to use trusted contacts.');
        }
        final n = _picked.length;
        return ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
          const HelpText('Pick $minTrusted to $maxTrusted connections you trust and can reach by phone or in person. Each gets '
            'one locked piece of your recovery key. Fewer than the number you choose below learn nothing.'),
          SectionTitle('$n of $maxTrusted chosen'),
          for (final p in people) CheckboxListTile(controlAffinity: ListTileControlAffinity.leading, title: Text(p.displayName),
            value: _picked.contains(p.userId),
            onChanged: busy || (n >= maxTrusted && !_picked.contains(p.userId)) ? null : (_) => setState(() {
              if (!_picked.remove(p.userId)) _picked.add(p.userId);
              _keys.remove(p.userId);
              _acks.remove(p.userId);
              _needed = null;
            })),
          for (final p in people) if (_picked.contains(p.userId)) ...[
            KeyCheck(key: ValueKey('${p.userId}:$_round'), userId: p.userId, name: p.displayName, myPublicKey: mine,
              recovery: true, onKey: (k) => setState(() => _keys[p.userId] = k)),
            if (_keys[p.userId] case final k? when k.needsAck && !k.inconsistent) CheckboxListTile(
              controlAffinity: ListTileControlAffinity.leading,
              title: Text('I compared the safety number with ${p.displayName}; give them a piece with their new key'),
              value: _acks.contains(p.userId),
              onChanged: (v) => setState(() => v == true ? _acks.add(p.userId) : _acks.remove(p.userId))),
          ],
          if (n >= minTrusted) ...[
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: DropdownButtonFormField<int>(
              key: ValueKey(n), isExpanded: true, initialValue: _threshold,
              decoration: const InputDecoration(labelText: 'How many must approve'),
              items: [for (var i = 2; i <= n; i++) DropdownMenuItem(value: i, child: Text('$i of $n'))],
              onChanged: (v) => _needed = v)),
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: VaultCover(child: TextField(controller: _typed, minLines: 2, maxLines: 4,
              autocorrect: false, enableSuggestions: false, textCapitalization: TextCapitalization.characters,
              decoration: const InputDecoration(labelText: 'Your recovery key', helperMaxLines: 3,
                helperText: 'It is split on this phone and never sent to Agora.')))),
          ],
          ...feedback,
          VaultButton('Save trusted contacts', busy: busy, working: 'Saving…',
            onPressed: n < minTrusted || !_picked.every(_ready) ? null : () => _save(people)),
        ]);
      }));
}
