import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/parts.dart';
import '../vault_api.dart';
import '../vault_content.dart';
import '../vault_crypto.dart' show commitLegacy;
import '../vault_files.dart';
import '../vault_problem.dart';
import '../vault_ui.dart';
import 'entries.dart';

/// Outside time services besides Agora's own record: confirmed, on their way, or none used.
String _outside(SealTime t) {
  final others = [for (final m in t.methods.entries) if (m.key != 'local_chain') m.value];
  if (others.contains('complete')) return 'A time service that Agora does not run has confirmed it too.';
  if (others.contains('pending')) return 'An outside time service has been asked to confirm it; that can take a day.';
  return "No outside time service has confirmed it, so for now the time rests on Agora's own record.";
}

/// What the time stamp proves, in plain words, and the file needed to prove it later.
class EntryProofScreen extends StatefulWidget {
  const EntryProofScreen({super.key, required this.row});

  final VaultRow row;

  @override
  State<EntryProofScreen> createState() => _EntryProofScreenState();
}

class _EntryProofScreenState extends State<EntryProofScreen> with VaultAction {
  Future<void> _save() => act(() async {
    final e = widget.row.entry;
    final seal = await AgoraScope.of(context).features.vault.proof(e.id);
    final text = makeProof(sha256: e.sha256, commitAlg: e.commitAlg, salt: widget.row.meta.salt, seal: seal);
    final day = (e.createdAt ?? e.timestamp!.at).toUtc().toIso8601String().substring(0, 10);
    return await VaultFiles.instance.save('agora-proof-$day.json', utf8.encode(text)) ? 'Proof file saved.' : null;
  });

  @override
  Widget build(BuildContext context) {
    final e = widget.row.entry;
    final t = e.timestamp;
    const inset = EdgeInsets.fromLTRB(16, 8, 16, 8);
    return Scaffold(
      appBar: AppBar(title: const Text('Time stamp and proof')),
      body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: t == null ? const [
        Padding(padding: inset, child: Text('This entry is waiting for its time stamp. That normally takes a few minutes; '
          'the stamp will show the time it was made, not the time you saved the entry.')),
      ] : [
        Padding(padding: inset, child: Text('Stamped ${whenText(t.at)}. It shows that this exact content existed by then '
          'and has not changed since. ${_outside(t)}')),
        const Padding(padding: inset, child: Text('It does not show who had the idea first, and it is not a patent.')),
        if (e.commitAlg == commitLegacy) const Padding(padding: inset, child: Text('This is an older entry: anyone who can '
          'see its stamp could test a guess of short content against it.')),
        const Padding(padding: inset, child: Text('To prove it later you need two things: the proof file, and the original '
          'content exactly as it is now (open the entry and choose "Save a copy"). Keep both outside Agora. If you delete '
          'the entry without them, nobody can prove anything with the stamp.')),
        ...feedback,
        VaultButton('Save proof file', busy: busy, working: 'Preparing…', onPressed: _save),
      ]));
  }
}

/// Anyone can check content against a proof file. The files stay here; the stamp's number and hash are looked up.
class ProofCheckScreen extends StatefulWidget {
  const ProofCheckScreen({super.key});

  @override
  State<ProofCheckScreen> createState() => _ProofCheckScreenState();
}

class _ProofCheckScreenState extends State<ProofCheckScreen> with VaultAction {
  String? _proof;
  PickedVaultFile? _content;
  ProofResult? _result;
  StampRecord? _record;

  Future<void> _check() => act(() async {
    _result = null;
    _record = null;
    final vault = AgoraScope.of(context).features.vault;
    final r = await checkProof(_proof!, await _content!.read());
    if (r.content && r.ref != null) {
      try {
        _record = await vault.checkStamp(r.ref!);
      } on Object {
        // Said as "unverified".
      }
    }
    _result = r;
    return null;
  });

  (String, VaultNoteKind) _words(ProofResult r) {
    if (!r.content) {
      return ('No match. This is not the content the proof was made for, or one of the files was changed.',
        VaultNoteKind.problem);
    }
    if (!r.stamp) {
      return ('The content matches, but the time record in the file is damaged or missing, so it proves no time.',
        VaultNoteKind.problem);
    }
    final record = _record;
    if (record == null) {
      return ("The content belongs to this file, but its date is unverified: Agora's record could not be asked just now. "
        'Anyone can write a file like this with any date, so try again before you rely on it.', VaultNoteKind.warning);
    }
    if (!record.recorded) {
      return ("The content belongs to this file, but Agora's record does not have this time stamp. Do not rely on its date: "
        'the file was changed or made up.', VaultNoteKind.problem);
    }
    return ("It matches, and Agora's record confirms the time: this content existed by ${whenText(record.at)}. "
      "${record.outside == 'complete' ? 'The record also has a confirmation from a time service that Agora does not run.'
        : "No outside time service has confirmed it yet, so the time rests on Agora's own record."}", VaultNoteKind.info);
  }

  @override
  Widget build(BuildContext context) {
    final r = _result;
    return Scaffold(
      appBar: AppBar(title: const Text('Check a proof file')),
      body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
        const HelpText('For a proof file you made, or one that someone gave you with the original content. '
          "Both files stay on this phone; only the stamp's number and hash are looked up in Agora's record."),
        ActionRow(title: const Text('Proof file'), subtitle: Text(_proof == null ? 'Not chosen' : 'Chosen'), actions: [
          OutlinedButton(key: const Key('pick-proof'), onPressed: busy ? null : () => act(() async {
            final text = await pickTextFile();
            if (text != null) { _proof = text; _result = null; }
            return null;
          }), child: const Text('Choose', semanticsLabel: 'Choose the proof file'))]),
        ActionRow(title: const Text('Original content'), subtitle: Text(_content?.name ?? 'Not chosen'), actions: [
          OutlinedButton(key: const Key('pick-content'), onPressed: busy ? null : () => act(() async {
            final f = await VaultFiles.instance.pick();
            if (f != null && f.size > 100 * 1000 * 1000) {
              throw const VaultProblem('That file is larger than anything the vault takes.');
            }
            if (f != null) { _content = f; _result = null; }
            return null;
          }), child: const Text('Choose', semanticsLabel: 'Choose the original content'))]),
        ...feedback,
        if (r != null) VaultNote(_words(r).$1, kind: _words(r).$2),
        VaultButton('Check', busy: busy, working: 'Checking…',
          onPressed: _proof == null || _content == null ? null : _check),
      ]));
  }
}
