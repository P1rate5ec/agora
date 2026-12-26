import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart' show Json;
import '../../services.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_keys.dart';
import '../vault_problem.dart';
import '../vault_recovery.dart';
import '../vault_ui.dart';

/// A contact asks for their piece: approve only after speaking to them and typing the 25-digit safety code they read out.
class ApproveRecoveryScreen extends StatefulWidget {
  const ApproveRecoveryScreen({super.key, required this.keys, required this.request});

  final VaultKeys keys;
  final IncomingRequest request;

  @override
  State<ApproveRecoveryScreen> createState() => _ApproveRecoveryScreenState();
}

class _ApproveRecoveryScreenState extends State<ApproveRecoveryScreen> with VaultAction {
  final _code = TextEditingController();
  bool _spoke = false;

  /// Locked once: the same piece sent again after a lost answer is not a second answer.
  Json? _piece;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  String get _name => widget.request.name.isEmpty ? 'A connection' : widget.request.name;

  Future<void> _approve() => act(() async {
    final r = widget.request;
    final vault = AgoraScope.of(context).features.vault;
    final typed = _code.text.replaceAll(RegExp(r'\D'), '');
    if (typed != (await safetyCode(r.tempPublicKey)).replaceAll(' ', '')) {
      throw const VaultProblem('The safety code does not match. Do not approve: someone else may be trying to get in.');
    }
    final mine = [?await widget.keys.local(), ...await widget.keys.earlier()];
    if (mine.isEmpty) {
      throw const VaultProblem('Your vault key is not on this phone. Open this on the device that has your vault.');
    }
    await vault.approve(r.id, _piece ??= await rewrapShare(r.myEnvelope, mine, r.tempPublicKey, r.ownerId));
    if (mounted) Navigator.pop(context, "Thanks. Your piece was sent to $_name's new device.");
    return null;
  });

  Future<void> _decline() async {
    final vault = AgoraScope.of(context).features.vault;
    if (await confirmAndRun(context, title: "Decline $_name's request?", action: 'Decline', danger: true,
        run: () => vault.decline(widget.request.id)) && mounted) {
      Navigator.pop(context, 'Declined.');
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Recovery request')),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: Text(
        '$_name asks for help getting back into their vault (asked ${whenText(widget.request.createdAt)}).')),
      VaultNote(kind: VaultNoteKind.warning, 'Only approve after you have called $_name or met them in person and they told '
        'you the safety code themselves. Never approve because of a message, email or post alone: if their account was '
        'taken over, that could be the attacker.'),
      CheckboxListTile(controlAffinity: ListTileControlAffinity.leading,
        title: Text('I spoke to $_name by phone, video or in person'),
        value: _spoke, onChanged: (v) => setState(() => _spoke = v ?? false)),
      if (_spoke) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: TextField(controller: _code,
        keyboardType: TextInputType.number, autocorrect: false, enableSuggestions: false,
        decoration: InputDecoration(labelText: 'Safety code (25 digits)', helperMaxLines: 3,
          helperText: 'The code $_name read to you.'))),
      ...feedback,
      if (_spoke) VaultButton('Approve', busy: busy, working: 'Approving…', onPressed: _approve),
      VaultButton('Decline', busy: busy, primary: false, onPressed: _decline),
    ]));
}
