import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart' show showAgoraSnack;
import '../widgets/parts.dart';
import 'api.dart';
import 'files.dart';
import 'proof.dart';
import 'seal_detail.dart';
import 'widgets.dart';

const maxStoredBytes = 700000;

/// Seal a file or a text. Fingerprint and secret code are made on the phone, as the web does.
class NewSealScreen extends StatefulWidget {
  const NewSealScreen({super.key});

  @override
  State<NewSealScreen> createState() => _NewSealScreenState();
}

class _NewSealScreenState extends State<NewSealScreen> {
  String _what = 'file', _codeWith = 'agora', _rule = 'none';
  HashedFile? _file;
  final _text = TextEditingController(), _title = TextEditingController(), _note = TextEditingController();
  final _needed = TextEditingController(), _days = TextEditingController(text: '90');
  bool _keep = false, _busy = false;
  DateTime? _date;
  List<Person> _approvers = [], _recipients = [];
  String? _problem;
  /// Set after sealing when only the member keeps the code.
  ({Json seal, String code, bool saved})? _made;

  @override
  void dispose() {
    _file?.file.discard();
    for (final c in [_text, _title, _note, _needed, _days]) {
      c.dispose();
    }
    super.dispose();
  }

  int get _size => _what == 'file' ? _file?.file.size ?? 0 : utf8.encode(_text.text).length;

  Json? _policy() {
    if (_rule == 'none') return null;
    final to = [for (final p in _recipients) p.id];
    if (_rule == 'quiet') return {'type': 'inactivity', 'inactive_days': int.tryParse(_days.text.trim()) ?? 0, 'recipients': to};
    final notBefore = _date?.toUtc().toIso8601String();
    if (_rule == 'date') return {'type': 'all_of', 'not_before': notBefore, 'recipients': to};
    final k = int.tryParse(_needed.text.trim()) ?? _approvers.length;
    return {'type': k < _approvers.length ? 'k_of_n' : 'all_of', 'approvers': [for (final p in _approvers) p.id], 'k': k,
      'not_before': notBefore, 'recipients': to};
  }

  String? _check() {
    if (_what == 'file' ? _file == null : _text.text.trim().isEmpty) {
      return _what == 'file' ? 'Choose the file you want to seal.' : 'Write the text you want to seal.';
    }
    if (_keep && _size > maxStoredBytes) {
      return 'Agora keeps at most ${sizeLabel(maxStoredBytes)}. Turn "Keep the content with Agora" off for this one.';
    }
    if (_rule == 'date' && _date == null) return 'Choose the day it opens.';
    if (_rule == 'people' && _approvers.isEmpty) return 'Choose at least one person who has to approve.';
    if (_rule == 'quiet' && _recipients.isEmpty) return 'Choose at least one person who can open it if you go quiet.';
    if (_rule == 'date' && _recipients.isEmpty) return 'Choose at least one person who can open it.';
    final k = int.tryParse(_needed.text.trim());
    if (_rule == 'people' && _needed.text.trim().isNotEmpty && (k == null || k < 1 || k > _approvers.length)) {
      return 'Enough approvals must be between 1 and ${_approvers.length}.';
    }
    final days = int.tryParse(_days.text.trim());
    if (_rule == 'quiet' && (days == null || days < 14 || days > 3650)) return 'Choose between 14 and 3,650 days.';
    return null;
  }

  Future<void> _submit() async {
    final problem = _check();
    setState(() => _problem = problem);
    if (problem != null) return;
    final api = ipApi(context);
    final text = _text.text.trim();
    final title = _title.text.trim().isNotEmpty ? _title.text.trim()
      : _what == 'file' ? _file!.file.name : text.substring(0, text.length > 60 ? 60 : text.length);
    final note = _note.text.trim();
    final base = <String, Object?>{'title': title, if (note.isNotEmpty) 'note': note,
      'kind': _what == 'file' ? 'document' : 'idea',
      'meta': {'filename': _what == 'file' ? _file!.file.name : 'sealed-text.txt'}, 'release_policy': _policy()};
    setState(() => _busy = true);
    try {
      Json seal;
      String? mine;
      if (_keep) {
        final bytes = _what == 'file' ? await _file!.file.readAll() : utf8.encode(_text.text);
        // The file could have changed since it was chosen; only what was asked for is sent.
        if (bytes.length > maxStoredBytes) throw const FormatException('too large');
        seal = await api.createStoredSeal({...base, 'payload_b64': base64Encode(bytes)});
      } else {
        final code = newCode();
        seal = await api.createHashSeal({...base, 'sha256': blind(_what == 'file' ? _file!.sha256 : textSha256(_text.text), code),
          'commit_alg': blindedAlg, if (_codeWith == 'agora') 'salt': code});
        if (_codeWith == 'me') mine = code;
      }
      if (!mounted) return;
      if (mine != null) {
        setState(() { _busy = false; _made = (seal: seal, code: mine!, saved: false); });
      } else {
        showAgoraSnack(context, 'Sealed');
        _open(seal);
      }
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = friendlyError(e); });
    }
  }

  void _open(Json seal) => Navigator.of(context).pushReplacement(
    MaterialPageRoute<void>(builder: (_) => SealScreen(sealId: str(seal['seal_id']))));

  Future<void> _saveCode() async {
    final made = _made!;
    final api = ipApi(context);
    await act(context, () async {
      final proof = await api.sealProof(str(made.seal['seal_id']));
      final shared = await ipFiles.shareJson(fileName(str(made.seal['title']), '-proof-with-code.json'),
        {...proof, 'blinding': {'commit_alg': blindedAlg, 'salt': made.code}});
      if (mounted && shared) setState(() => _made = (seal: made.seal, code: made.code, saved: true));
    });
  }

  Future<void> _pickDate() async {
    final tomorrow = DateUtils.dateOnly(DateTime.now()).add(const Duration(days: 1));
    final picked = await showDatePicker(context: context, initialDate: _date ?? tomorrow, firstDate: tomorrow,
      lastDate: DateTime(tomorrow.year + 50));
    if (picked != null && mounted) setState(() => _date = picked);
  }

  @override
  Widget build(BuildContext context) => IpGate(module: 'seal', title: 'New seal', builder: (context) {
    final made = _made;
    if (made != null) {
      return PopScope(canPop: made.saved, child: Scaffold(appBar: AppBar(title: const Text('Save your secret code')),
        body: Body([
          padded(const Text('Sealed. You chose to keep the secret code yourself. It is inside this proof file. Agora does '
            'not have it, so without this file nobody, you included, can show what was sealed.')),
          padded(FilledButton(key: const Key('save-code'), onPressed: _saveCode, child: const Text('Share proof and code'))),
          padded(OutlinedButton(key: const Key('saved-continue'), onPressed: made.saved ? () => _open(made.seal) : null,
            child: const Text('I saved it, continue'))),
        ])));
    }
    void clear() => setState(() => _problem = null);
    return Scaffold(appBar: AppBar(title: const Text('New seal')), body: Body([
      Choices(legend: 'What do you want to seal?', value: _what, onChanged: (v) => setState(() { _what = v; _problem = null; }),
        options: const [('file', 'A file', 'Any kind. Later you need exactly this file to show the match.'),
          ('text', 'A short text', 'An idea or a note. You get a copy to keep.')]),
      if (_what == 'file') FilePick(label: 'the file', value: _file, onChanged: (f) => setState(() { _file = f; _problem = null; }),
        hint: _keep ? 'The file is sent to Agora and stored encrypted, because you chose to keep a copy there.' : null)
      else ...[
        padded(TextField(key: const Key('seal-text'), controller: _text, maxLines: 6, minLines: 3, onChanged: (_) => clear(),
          decoration: InputDecoration(labelText: 'Text', helperMaxLines: 5, helperText: _keep
            ? 'The text is sent to Agora and stored encrypted.'
            : 'Stays on this phone. Copy or share it now; Agora cannot give it back.'))),
        if (!_keep) padded(Align(alignment: AlignmentDirectional.centerStart, child: TextButton(
          onPressed: _text.text.trim().isEmpty ? null : () => act(context, () => ipFiles.shareText('sealed-text.txt', _text.text)),
          child: const Text('Keep a copy of the text')))),
      ],
      padded(TextField(key: const Key('seal-title'), controller: _title, maxLength: 200, decoration: InputDecoration(
        labelText: 'Name', helperMaxLines: 4, helperText: _rule == 'none' ? 'Only you see it.'
          : 'The people in the rule see it too, so do not give the content away.'))),
      padded(TextField(controller: _note, maxLength: 2000, maxLines: null,
        decoration: const InputDecoration(labelText: 'Private note (optional)'))),
      SwitchListTile(key: const Key('seal-keep'), title: const Text('Keep the content with Agora'), value: _keep,
        subtitle: Text('Needed if someone else should be able to open it later. Stored encrypted with a key Agora holds, '
          'so it is not end-to-end encrypted. Up to ${sizeLabel(maxStoredBytes)}.'),
        onChanged: (v) => setState(() { _keep = v; _problem = null; })),
      if (!_keep) Choices(legend: 'Who keeps the secret code?', value: _codeWith, onChanged: (v) => setState(() => _codeWith = v),
        options: const [('agora', 'Agora keeps it for me', 'Simplest. It is added to your proof file each time you download it.'),
          ('me', 'Only I keep it', 'You save it once, right after sealing. If you lose it, the seal can never be matched to a file.')]),
      padded(small(context, 'Every seal is mixed with a secret code first. That way nobody can work out a short text or a '
        'known file from the seal by trying guesses.')),
      Choices(legend: 'Should others be able to open it later?', value: _rule,
        onChanged: (v) => setState(() { _rule = v; _problem = null; }), options: const [
          ('none', 'No, only me', null), ('date', 'On a certain day', null),
          ('people', 'When certain people approve', 'For example both sides of a comparison.'),
          ('quiet', 'If I go quiet', 'You check in now and then. If you stop, the people you choose can open it.')]),
      if (_rule == 'date' || _rule == 'people') ListTile(key: const Key('seal-date'), leading: const Icon(Icons.event_rounded),
        title: Text(_rule == 'date' ? 'Opens on' : 'Not before (optional)'), onTap: _pickDate,
        subtitle: Text(_date == null ? 'Choose a day' : dayText(_date))),
      if (_rule == 'people') PeoplePicker(label: 'Who has to approve', value: _approvers,
        exclude: {for (final p in _recipients) p.id},
        onChanged: (v) => setState(() { _approvers = v; _problem = null; }),
        hint: 'They are asked right away, and can open it once it is open.'),
      if (_rule == 'people' && _approvers.length > 1) padded(TextField(controller: _needed, keyboardType: TextInputType.number,
        decoration: InputDecoration(labelText: 'How many of them are enough',
          helperText: 'Leave empty for all ${_approvers.length}.'))),
      if (_rule == 'quiet') padded(TextField(key: const Key('seal-days'), controller: _days, keyboardType: TextInputType.number,
        decoration: const InputDecoration(labelText: 'Days without a check-in', helperMaxLines: 4,
          helperText: '14 to 3,650. You are warned a week before, and it opens at least 3 days after that warning.'))),
      if (_rule != 'none') PeoplePicker(label: _rule == 'people' ? 'Who else can open it (optional)' : 'Who can open it',
        value: _recipients, exclude: {for (final p in _approvers) p.id},
        onChanged: (v) => setState(() { _recipients = v; _problem = null; }), hint: 'They are not told until it opens.'),
      if (_rule != 'none' && !_keep) padded(const NextLine('Without a copy at Agora, they get the proof but not the content. '
        'You would have to send them the content yourself.')),
      if (_problem != null) padded(ProblemText(_problem!)),
      padded(FilledButton(key: const Key('seal-submit'), onPressed: _busy ? null : _submit,
        child: Text(_busy ? 'Sealing…' : 'Seal it'))),
      padded(small(context, 'A seal shows that this content existed at this time. It is not a patent and not legal advice.')),
    ]));
  });
}
