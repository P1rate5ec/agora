import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'api.dart';
import 'files.dart';
import 'models.dart';
import 'proof.dart';
import 'widgets.dart';

/// The result of comparing a file with a proof, in words.
class ProofChecks extends StatelessWidget {
  const ProofChecks(this.result, {super.key});
  final ProofResult result;

  static const _tone = {CheckState.ok: Tone.ok, CheckState.bad: Tone.bad, CheckState.unknown: Tone.quiet};
  static const _glyph = {CheckState.ok: 'done', CheckState.bad: 'mistake', CheckState.unknown: 'question'};
  static const _word = {CheckState.ok: 'Good', CheckState.bad: 'Problem', CheckState.unknown: 'Not sure'};

  @override
  Widget build(BuildContext context) {
    final head = switch (result.verdict) { CheckState.ok => 'The file matches the seal',
      CheckState.bad => 'This does not check out', CheckState.unknown => 'Not fully checked' };
    return Semantics(liveRegion: true, child: Panel(children: [
      StateLine(head, tone: _tone[result.verdict]!, glyph: _glyph[result.verdict]!),
      if (result.verdict == CheckState.ok) Text('This exact content was sealed on Agora on ${day(result.sealedAt)}. '
        'That shows it existed by then. It does not show who made it or who owns it.'),
      for (final c in result.checks) StateLine('${_word[c.state]}: ${c.text}', tone: _tone[c.state]!, glyph: _glyph[c.state]!),
    ]));
  }
}

/// Checks a file against a proof, entirely on the phone. With [sealId] the proof of that seal is used; without it the
/// member chooses a downloaded proof file (this part also works without a connection).
class CheckProofView extends StatefulWidget {
  const CheckProofView({super.key, this.sealId});
  final String? sealId;

  @override
  State<CheckProofView> createState() => _CheckProofViewState();
}

class _CheckProofViewState extends State<CheckProofView> {
  List<ProofFile>? _proofs;
  String? _proofName, _problem;
  List<String>? _keys;
  HashedFile? _file;
  ProofResult? _result;
  final _code = TextEditingController();
  late final IpApi _api;
  bool _started = false;
  int _run = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _api = ipApi(context);
    _load();
  }

  Future<void> _load() async {
    try {
      _keys = await _api.sealKeys();
    } catch (_) {
      _keys = null;  // offline: the checks say so
    }
    final id = widget.sealId;
    if (id != null) {
      try {
        _proofs = [ProofFile(await _api.sealProof(id))];
        _proofName = 'This seal';
        _problem = null;
      } catch (e) {
        _problem = 'The proof could not be loaded. ${friendlyError(e)}';
      }
    }
    if (mounted) await _check();
  }

  @override
  void dispose() {
    _file?.file.discard();
    _code.dispose();
    super.dispose();
  }

  Future<void> _pickProof() async {
    final f = await ipFiles.pick();
    if (f == null || !mounted) return;
    setState(() { _proofs = null; _result = null; _problem = null; });
    try {
      if (f.size > 5 * 1000 * 1000) throw const FormatException('This file is too large to be an Agora proof.');
      final list = readProofs(utf8.decode(await f.readAll()));
      if (mounted) setState(() { _proofs = list; _proofName = f.name; });
    } catch (e) {
      if (mounted) {
        setState(() => _problem = e is FormatException && e.message.contains('proof') ? e.message
          : 'This is not a proof file. Choose the .json file you downloaded from Agora.');
      }
    } finally {
      await f.discard();
    }
    await _check();
  }

  bool get _needsCode => _proofs?.any((p) => p.commitAlg == blindedAlg && p.salt.isEmpty) ?? false;

  Future<void> _check() async {
    final run = ++_run;
    final proofs = _proofs;
    final result = proofs == null || (_file == null && !_needsCode) ? null
      : await checkProofs(proofs, _file?.sha256, _keys, _code.text);
    if (mounted && run == _run) setState(() => _result = result);
  }

  @override
  Widget build(BuildContext context) => Body([
    padded(const Text('The file is read here, on your phone. Nothing is uploaded.')),
    if (widget.sealId == null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        OutlinedButton.icon(key: const Key('pick-proof'), onPressed: _pickProof, icon: const Icon(Icons.description_outlined),
          label: Text(_proofs == null ? 'Choose the proof file' : 'Choose another proof')),
        Text(_proofs == null ? 'The .json file someone downloaded from a seal or a record.' : '$_proofName: read'),
      ])),
    if (_problem != null) padded(ProblemText(_problem!)),
    FilePick(label: 'the original file', value: _file, hint: 'Exactly the file that was sealed, not a newer version.',
      onChanged: (f) { _file = f; setState(() => _result = null); _check(); }),
    if (_needsCode) padded(TextField(key: const Key('proof-code'), controller: _code, autocorrect: false, enableSuggestions: false,
      onChanged: (_) => _check(), decoration: const InputDecoration(labelText: 'Secret code',
        helperText: 'This seal is private and the code is not in the file. Ask the person who sealed it.', helperMaxLines: 4))),
    if (_result != null) ProofChecks(_result!)
    else if (_proofs != null && _file == null && !_needsCode) padded(const Text('Now choose the original file.')),
  ]);
}

class CheckProofScreen extends StatelessWidget {
  const CheckProofScreen({super.key, this.sealId});
  final String? sealId;

  @override
  Widget build(BuildContext context) => IpGate(module: 'seal', title: 'Check a file', builder: (context) => Scaffold(
    appBar: AppBar(title: const Text('Check a file')), body: CheckProofView(sealId: sealId)));
}
