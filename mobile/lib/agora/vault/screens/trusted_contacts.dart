import 'package:material_ui/material_ui.dart';

import '../../api/group_admin.dart' show PersonRow;
import '../../api/json_http.dart' show AgoraApiException;
import '../../services.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_problem.dart';
import '../vault_recovery.dart';
import '../vault_ui.dart';

/// Choose 3 to 5 connections. The recovery key is split on this phone and each piece is locked to that contact's vault
/// key before it is sent; no single contact, and not Agora, can put the key together.
class TrustedContactsScreen extends StatefulWidget {
  const TrustedContactsScreen({super.key, required this.backup});

  final StoredBackup backup;

  @override
  State<TrustedContactsScreen> createState() => _TrustedContactsScreenState();
}

class _TrustedContactsScreenState extends State<TrustedContactsScreen> with VaultAction {
  final _typed = TextEditingController();
  final Set<String> _picked = {};
  int? _needed;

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
    final keys = <(String, String)>[];
    final missing = <String>[];
    for (final p in people.where((p) => _picked.contains(p.userId))) {
      try {
        keys.add((p.userId, (await vault.contactKey(p.userId)).publicKey));
      } on AgoraApiException catch (e) {
        if (e.statusCode != 404) rethrow;
        missing.add(p.displayName);
      }
    }
    if (missing.isNotEmpty) {
      throw VaultProblem('These people have not set up a vault yet: ${missing.join(', ')}. '
        'Ask them to, or pick someone else.');
    }
    final owner = (await s.agora.me()).userId;
    await vault.putRecoveryContacts(_threshold, await makeShareEnvelopes(key, owner, _threshold, keys));
    if (mounted) Navigator.pop(context, 'Trusted contacts saved. We let them know.');
    return null;
  });

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Trusted contacts')),
    body: AgoraLoader<List<PersonRow>>(load: AgoraScope.of(context).agora.groupAdmin.connections,
      builder: (context, people, _) {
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
              _needed = null;
            })),
          if (n >= minTrusted) ...[
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: DropdownButtonFormField<int>(
              key: ValueKey(n), isExpanded: true, initialValue: _threshold,
              decoration: const InputDecoration(labelText: 'How many must approve'),
              items: [for (var i = 2; i <= n; i++) DropdownMenuItem(value: i, child: Text('$i of $n'))],
              onChanged: (v) => _needed = v)),
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: TextField(controller: _typed, minLines: 2, maxLines: 4,
              autocorrect: false, enableSuggestions: false, textCapitalization: TextCapitalization.characters,
              decoration: const InputDecoration(labelText: 'Your recovery key', helperMaxLines: 3,
                helperText: 'It is split on this phone and never sent to Agora.'))),
          ],
          ...feedback,
          VaultButton('Save trusted contacts', busy: busy, working: 'Saving…',
            onPressed: n < minTrusted ? null : () => _save(people)),
        ]);
      }));
}
