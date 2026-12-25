import 'package:material_ui/material_ui.dart';

import '../../api/group_admin.dart' show PersonRow;
import '../../api/json_http.dart' show AgoraApiException, Json;
import '../../screens/profile.dart';
import '../../services.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_content.dart';
import '../vault_crypto.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_ui.dart';
import 'entries.dart';
import 'key_check.dart';

const _hours = {24: '24 hours', 72: '3 days', 168: '7 days', 720: '30 days', 2160: '90 days (longest)'};
const _states = {'active': 'Can open it', 'expired': 'Ended', 'revoked': 'Stopped', 'unavailable': 'Not available to them'};

/// Choose a connection, check whose key it is, share for a limited time; below, who has it now.
class ShareEntryScreen extends StatefulWidget {
  const ShareEntryScreen({super.key, required this.row});

  final VaultRow row;

  @override
  State<ShareEntryScreen> createState() => _ShareEntryScreenState();
}

class _ShareEntryScreenState extends State<ShareEntryScreen> with VaultAction {
  PersonRow? _to;
  RecipientKey? _key;
  bool _ack = false;
  int _for = 72;

  /// Locked once and sent again unchanged after a lost answer: Agora then knows it for the same share.
  (String, Json)? _sent;

  /// Raised to load the recipient's key again.
  int _round = 0;

  Future<void> _share(PersonRow to, RecipientKey key, Future<void> Function() reload) => act(() async {
    final vault = AgoraScope.of(context).features.vault;
    final VaultShare s;
    final what = '${to.userId}|${key.publicKey}|$_for';
    try {
      // Locked to exactly the key whose safety number is shown above; the server refuses if it changed meanwhile.
      final sent = _sent?.$1 == what ? _sent!.$2 : await wrapKey(widget.row.key!, key.publicKey);
      _sent = (what, sent);
      s = await vault.share(widget.row.entry.id, recipientId: to.userId,
        wrappedKey: sent, hours: _for,
        recipientFingerprint: key.fingerprint, acknowledgeKeyChange: key.needsAck && _ack);
    } on Object catch (e) {
      if (outcomeUnknown(e)) {
        await reload();
        throw VaultProblem('Agora did not answer, so ${to.displayName} may have it already. Look at the list below, or share '
          'again: that does it only once.');
      }
      if (e is! AgoraApiException || e.statusCode != 409) rethrow;
      if (mounted) setState(() { _round++; _key = null; _ack = false; });
      throw VaultProblem("${to.displayName}'s vault key just changed, so nothing was shared. "
        'Compare the safety number with them, then share again.');
    }
    _sent = null;
    await reload();
    return '${to.displayName} can open it until ${whenText(s.expiresAt)}. They were told that something was shared, not what.';
  });

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Share')),
      body: AgoraLoader<(List<PersonRow>, List<VaultShare>, VaultIdentity?)>(
        load: () async => (await s.agora.groupAdmin.connections(), await s.features.vault.shares(widget.row.entry.id),
          await VaultKeys(s.store, s.features).local()),
        builder: (context, data, reload) {
          final (people, shares, me) = data;
          final to = _to;
          return ListView(padding: const EdgeInsets.only(bottom: 24), children: [
            HelpText('"${widget.row.name}"'),
            if (people.isEmpty) const Padding(padding: EdgeInsets.all(16),
              child: Text('You can share with your connections, and you have none yet. Find people in Discover.'))
            else if (me != null) ...[
              Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: DropdownButtonFormField<String>(
                key: const Key('share-with'), isExpanded: true, initialValue: to?.userId,
                decoration: const InputDecoration(labelText: 'Share with'), hint: const Text('Choose a connection'),
                items: [for (final p in people) DropdownMenuItem(value: p.userId,
                  child: Text(p.displayName, overflow: TextOverflow.ellipsis))],
                onChanged: busy ? null : (id) => setState(() {
                  _to = people.firstWhere((p) => p.userId == id);
                  _key = null; _ack = false; note = null; problem = null;
                }))),
              if (to != null) ..._form(to, me, shares, reload),
            ],
            ...feedback,
            if (shares.isNotEmpty) const SectionTitle('Who has it'),
            for (final x in shares) _shareRow(x, reload),
          ]);
        }));
  }

  List<Widget> _form(PersonRow to, VaultIdentity me, List<VaultShare> shares, Future<void> Function() reload) {
    final name = to.displayName;
    final k = _key;
    final hasIt = shares.any((x) => x.recipientId == to.userId && x.state == 'active');
    final savesCopy = previewOf(widget.row.meta.file) == VaultPreview.none;
    return [
      KeyCheck(key: ValueKey('${to.userId}:$_round'), userId: to.userId, name: name, myPublicKey: me.publicKeyB64,
        onKey: (key) => setState(() => _key = key)),
      if (k != null && k.needsAck && !k.inconsistent) CheckboxListTile(controlAffinity: ListTileControlAffinity.leading,
        title: Text('I compared the safety number with $name; share with their new key'),
        value: _ack, onChanged: (v) => setState(() => _ack = v ?? false)),
      Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: DropdownButtonFormField<int>(isExpanded: true,
        initialValue: _for, decoration: const InputDecoration(labelText: 'For how long'),
        items: [for (final h in _hours.entries) DropdownMenuItem(value: h.key, child: Text(h.value))],
        onChanged: (v) => _for = v ?? _for)),
      HelpText('${savesCopy ? 'This type of file cannot be shown inside Agora, so $name will save a copy and keep it.'
        : '$name can view it in Agora, marked with their name. That discourages copying; it cannot prevent a screenshot.'} '
        'You can stop sharing at any time, but not take back what was already seen.'),
      if (hasIt) HelpText('$name already has it. Sharing again replaces that with the new time limit.'),
      VaultButton('Share with $name', busy: busy, working: 'Sharing…',
        onPressed: k == null || k.inconsistent || (k.needsAck && !_ack) ? null : () => _share(to, k, reload)),
    ];
  }

  Widget _shareRow(VaultShare x, Future<void> Function() reload) {
    final who = x.recipientName ?? 'A former connection';
    final views = x.views;
    return ActionRow(
      title: Text(who),
      subtitle: Text([
        _states[x.state] ?? 'Ended',
        x.state == 'revoked' && x.revokedAt != null ? 'since ${whenText(x.revokedAt)}' : 'until ${whenText(x.expiresAt)}',
        if (views != null) views == 0 ? 'not opened' : views == 1 ? 'opened once' : 'opened $views times',
        'code ${markCode(x.watermarkId)}',
        if (x.recipientKeyChanged && x.state == 'active') 'they have a new vault key since; share again if they cannot open it',
      ].join(' · ')),
      onTap: x.recipientName == null ? null
        : () => openVault<void>(context, ProfileScreen(userId: x.recipientId)),
      actions: [if (x.state == 'active') TextButton(onPressed: () async {
        final vault = AgoraScope.of(context).features.vault;
        if (await confirmAndRun(context, title: 'Stop sharing with $who?', action: 'Stop sharing', danger: true,
            run: () => vault.revoke(x.id))) {
          await reload();
        }
      }, child: Text('Stop sharing', semanticsLabel: 'Stop sharing with $who'))]);
  }
}
