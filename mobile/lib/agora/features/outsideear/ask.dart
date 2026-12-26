import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../api/agora_client.dart';
import '../../api/care.dart';
import '../../services.dart';
import '../../widgets/errors.dart';
import '../private/common.dart';
import 'client.dart';
import 'identifying.dart';
import 'safety.dart';
import 'words.dart';

const _min = 20, _max = 4000, _maxKept = 20;

/// Ask for advice. Nothing leaves the phone before "Send", and a question with identifying details or without anyone
/// to keep out needs a second, explicit yes.
class EarAskScreen extends StatefulWidget {
  const EarAskScreen({super.key, required this.resources});

  final EarResources resources;

  @override
  State<EarAskScreen> createState() => _EarAskScreenState();
}

class _EarAskScreenState extends State<EarAskScreen> with Busy {
  final _text = TextEditingController();
  final _who = TextEditingController();
  final _topics = <String>{};
  final _people = <(String, String)>[];
  final _others = <String>[];
  List<SearchHit>? _found;
  bool _looking = false, _verified = true, _penName = false, _checking = false, _sent = false;
  String? _searchProblem;
  String _myName = '';
  bool _asked = false;

  AgoraClient get _api => AgoraScope.of(context).agora;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    unawaited(_loadName());
  }

  /// The writer's own name, so that the check can point it out. Without it the check still runs.
  Future<void> _loadName() async {
    try {
      final me = await _api.myProfile();
      if (mounted) setState(() => _myName = me.displayName);
    } catch (_) {
      // The rest of the check does not need it.
    }
  }

  @override
  void dispose() {
    _text.dispose();
    _who.dispose();
    super.dispose();
  }

  void _edit([VoidCallback? change]) => setState(() { change?.call(); _checking = false; });

  List<String> get _parties {
    final typed = _who.text.trim();
    return [..._others, if (typed.isNotEmpty && !_others.contains(typed)) typed];
  }

  List<String> get _known => [_myName, for (final (_, n) in _people) n, ..._parties];

  Future<void> _look() async {
    final typed = _who.text.trim();
    if (typed.isEmpty) return;
    setState(() { _looking = true; _searchProblem = null; });
    try {
      // Too short for the member search, or an address: it can only be added as written.
      final hits = typed.length < 2 || typed.contains('@') ? <SearchHit>[]
        : await _api.care.search(typed, type: 'people', limit: 6);
      if (!mounted) return;
      setState(() => _found = [for (final h in hits)
        if (h.type == 'people' && !_people.any((p) => p.$1 == h.id)) h]);
    } catch (e) {
      if (mounted) setState(() { _found = []; _searchProblem = friendlyError(e); });
    } finally {
      if (mounted) setState(() => _looking = false);
    }
  }

  void _clearSearch() {
    _who.clear();
    _found = null;
    _searchProblem = null;
  }

  Future<void> _review() async {
    if (_topics.isEmpty) return setState(() => problem = 'Choose at least one topic.');
    if (_text.text.trim().length < _min) {
      return setState(() => problem = 'Write a little more (at least $_min characters).');
    }
    final flagged = findIdentifying(_text.text, _known).isNotEmpty;
    if (flagged || (_people.isEmpty && _parties.isEmpty)) {
      return setState(() { problem = null; _checking = true; });
    }
    await _send();
  }

  Future<void> _send() async {
    final sent = await run(() => OutsideEarClient(_api.http).ask(situation: _text.text.trim(),
      topics: _topics.join(', '), namedParties: _parties.take(_maxKept).toList(),
      namedPeople: [for (final (id, _) in _people) id], verifiedOnly: _verified, usePenName: _penName),
      words: earError);
    if (!sent || !mounted) return;
    _sent = true;
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Sent. We will tell you when someone answers.')));
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.resources;
    final flags = _checking ? findIdentifying(_text.text, _known).length : 0;
    final nobody = _people.isEmpty && _parties.isEmpty;
    final typed = _who.text.trim();
    return FeatureGate(module: 'outsideear', title: 'Ask a question', child: KeepTyped(
      typed: () => !_sent && (_text.text.trim().isNotEmpty || !nobody),
      child: Scaffold(appBar: AppBar(title: const Text('Ask a question')), body: SafeArea(child: PageBody(children: [
        SafetyPanel(crisis: r.crisis, framing: r.framing),
        Section(title: 'What is it about', children: [
          for (final t in r.topics) CheckboxListTile(contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading, title: Text(t), value: _topics.contains(t),
            onChanged: (v) => _edit(() => v == true ? _topics.add(t) : _topics.remove(t))),
        ]),
        Section(title: 'Who must not see this', children: [
          const Hint('Your supervisor, anyone involved, people close to them, and your institution’s web address (like uni.edu). Advisers tied to them are left out. Nobody is told, and no adviser ever sees this list.'),
          PrivateField(controller: _who, label: 'Name, email or institution web address',
            keyboard: TextInputType.visiblePassword, onChanged: (_) => _edit(() => _found = null)),
          OutlinedButton(onPressed: typed.isEmpty || _looking ? null : _look,
            child: Text(_looking ? 'Looking…' : 'Find')),
          Problem(_searchProblem),
          if (_found case final found?) ...[
            for (final h in found) Padding(padding: const EdgeInsets.only(top: 8),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(h.title, style: const TextStyle(fontWeight: FontWeight.bold)),
                if (h.snippet.isNotEmpty) Hint(h.snippet),
                OutlinedButton(onPressed: _people.length >= _maxKept ? null : () => _edit(() {
                  _people.add((h.id, h.title));
                  _clearSearch();
                }), child: Text('Keep out', semanticsLabel: 'Keep ${h.title} out')),
              ])),
            const SizedBox(height: 8),
            Text('${found.isEmpty ? 'No member found.' : 'None of these?'} Keep out anyone called or linked to “$typed”.'),
            Buttons([OutlinedButton(onPressed: () => _edit(() {
              if (typed.isNotEmpty && _others.length < _maxKept && !_others.contains(typed)) _others.add(typed);
              _clearSearch();
            }), child: const Text('Add as written'))]),
          ],
          if (_people.isNotEmpty || _others.isNotEmpty) Buttons([
            for (final p in _people) InputChip(label: Text(p.$2), deleteButtonTooltipMessage: 'Remove ${p.$2}',
              onDeleted: () => _edit(() => _people.remove(p))),
            for (final o in _others) InputChip(label: Text(o), deleteButtonTooltipMessage: 'Remove $o',
              onDeleted: () => _edit(() => _others.remove(o))),
          ]),
          const Hint('People you have blocked are left out already, with everyone tied to them.'),
        ]),
        Section(title: 'What is happening', children: [
          PrivateField(controller: _text, label: 'Your question', lines: 6, max: _max,
            help: 'Advisers read this word for word. Leave out names, places, dates, paper titles, and anything only your lab would know.',
            onChanged: (_) => _edit()),
          IdentifyingHelper(controller: _text, known: _known, onChanged: _edit),
        ]),
        Section(title: 'Name shown to the adviser who answers', children: [
          RadioGroup<bool>(groupValue: _penName, onChanged: (v) => _edit(() => _penName = v ?? false),
            child: const Column(children: [
              RadioListTile<bool>(contentPadding: EdgeInsets.zero, value: false, title: Text('One-time name'),
                subtitle: Text('Made up for this conversation and never used again. The safest choice.')),
              RadioListTile<bool>(contentPadding: EdgeInsets.zero, value: true, title: Text('My pen name'),
                subtitle: Text('The same pen name you use elsewhere on Agora, with its badges. Anyone who has seen it before can connect the two.')),
            ])),
          SwitchListTile(contentPadding: EdgeInsets.zero, value: _verified,
            onChanged: (v) => _edit(() => _verified = v),
            title: const Text('Only advisers whose seniority Agora has checked'),
            subtitle: const Text('Checked by our staff, or ten years of publications on a verified ORCID iD. Turned off, people who only say they are senior can answer too; they are marked.')),
        ]),
        if (_checking) Section(title: 'Check before sending', children: [
          if (nobody) const Para('You have not named anyone to keep out. We can only avoid people we know about: your supervisor could be offered this question.'),
          if (flags > 0) Para('${flags == 1 ? 'One detail' : '$flags details'} above could identify you or someone else. Advisers will see ${flags == 1 ? 'it' : 'them'} as written.'),
          Buttons([
            FilledButton(onPressed: () => setState(() => _checking = false), child: const Text('Go back and change it')),
            OutlinedButton(onPressed: busy ? null : _send, child: Text(busy ? 'Sending…' : 'Send it anyway')),
          ]),
        ]) else Padding(padding: const EdgeInsets.symmetric(vertical: 8),
          child: FilledButton(onPressed: busy ? null : _review, child: Text(busy ? 'Sending…' : 'Send'))),
        Problem(problem),
        const Hint('You can ask three questions a week. The check above cannot see everything: read your text once as if you were your supervisor.'),
      ])))));
  }
}
