import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart' show AgoraApiException;
import '../../services.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_fingerprint.dart';
import '../vault_ui.dart';

/// What sharing needs to know about the recipient's key. [fingerprint] is computed on this phone.
class RecipientKey {
  RecipientKey(ContactKey k) : publicKey = k.publicKey, fingerprint = vaultFingerprint(k.publicKey),
    changed = k.status == 'changed' || (k.verifiedFingerprint != null && k.verifiedFingerprint != vaultFingerprint(k.publicKey)),
    recent = k.recentlyChanged, verified = k.verifiedFingerprint == vaultFingerprint(k.publicKey),
    inconsistent = k.fingerprint != null && k.fingerprint != vaultFingerprint(k.publicKey);

  final String publicKey;
  final String fingerprint;

  /// Changed since this member checked it.
  final bool changed;

  /// Changed in the last days.
  final bool recent;
  final bool verified;

  /// The server's reported fingerprint does not match the key it handed out: never share.
  final bool inconsistent;

  /// Needs an explicit confirmation before sharing.
  bool get needsAck => changed || recent;
}

/// Safety number and verification for one contact's vault key. The number is computed here from my key and the key the
/// server returned; the contact sees the same number on their device. Compare it by call or in person.
class KeyCheck extends StatefulWidget {
  const KeyCheck({super.key, required this.userId, required this.name, required this.myPublicKey, required this.onKey,
    this.recovery = false});

  final String userId;
  final String name;
  final String myPublicKey;

  /// Choosing a trusted contact, who gets a piece of the recovery key instead of an entry.
  final bool recovery;

  /// The key once it is known, null while it is not.
  final ValueChanged<RecipientKey?> onKey;

  @override
  State<KeyCheck> createState() => _KeyCheckState();
}

class _KeyCheckState extends State<KeyCheck> with VaultAction {
  ContactKey? _info;
  String? _missing;
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _load();
  }

  Future<void> _load() async {
    ContactKey? info;
    String? missing;
    try {
      info = await AgoraScope.of(context).features.vault.contactKey(widget.userId);
    } on Object catch (e) {
      missing = e is AgoraApiException && e.statusCode == 404
        ? '${widget.name} has not set up their vault yet. Ask them to open the Idea Vault once, then '
          '${widget.recovery ? 'come back, or choose someone else' : 'share again'}.'
        : "${widget.name}'s key could not be loaded.";
    }
    if (!mounted) return;
    setState(() { _info = info; _missing = missing; });
    widget.onKey(info == null ? null : RecipientKey(info));
  }

  Future<void> _verify(String fingerprint) => act(() async {
    await AgoraScope.of(context).features.vault.verifyKey(widget.userId, fingerprint);
    await _load();
    return null;
  });

  Future<void> _unverify() => act(() async {
    await AgoraScope.of(context).features.vault.unverifyKey(widget.userId);
    await _load();
    return null;
  });

  @override
  Widget build(BuildContext context) {
    final name = widget.name;
    final go = widget.recovery ? 'choose them' : 'share';
    if (_missing != null) {
      return VaultNote(_missing!, actions: [TextButton(onPressed: () {
        setState(() => _missing = null);
        _load();
      }, child: const Text('Check again'))]);
    }
    final info = _info;
    if (info == null) return HelpText("Checking $name's key…");
    final k = RecipientKey(info);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (k.inconsistent) VaultNote(kind: VaultNoteKind.problem,
        'The key Agora sent for $name does not match its reported fingerprint. Do not $go; tell support.'),
      if (k.changed) VaultNote(kind: VaultNoteKind.problem, title: "$name's vault key changed since you checked it",
        'Before you $go, call them or meet and compare the safety number below. If they did not change their key, '
        'do not $go.')
      else if (k.recent) VaultNote(kind: VaultNoteKind.warning,
        '$name changed their vault key ${info.changedAt == null ? 'recently' : 'on ${dayText(info.changedAt)}'}. '
        'Compare the safety number with them first.')
      else if (k.verified) ActionRow(title: Text("You checked $name's key"
        "${info.verifiedAt == null ? '' : ' on ${dayText(info.verifiedAt)}'}, and it has not changed."),
        actions: [TextButton(onPressed: busy ? null : _unverify, child: const Text('Forget this check'))])
      else HelpText("You have not checked $name's key. ${widget.recovery ? 'Compare' : 'For anything sensitive, compare'} the safety number first: it shows "
        'that nobody, not even Agora, put another key in between.'),
      // Open at once when there is a reason to compare.
      ExpansionTile(key: ValueKey(k.needsAck), initiallyExpanded: k.needsAck, title: Text('Safety number with $name'),
        children: [
          VaultCode(vaultSafetyNumber(widget.myPublicKey, k.publicKey), label: 'Safety number'),
          HelpText('Call $name or meet them, and read it to each other. $name sees the same number when choosing you under '
            'Share. If the numbers differ, do not $go. Do not send the number by message.'),
          if (!k.verified) VaultButton('We compared it and it matches', busy: busy, primary: false,
            onPressed: k.inconsistent ? null : () => _verify(k.fingerprint)),
        ]),
      ...feedback,
    ]);
  }
}
