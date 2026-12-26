/// Writing and correcting a thank-you: who (from connections or by name), the words, what for, a link.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'assists_client.dart';

const _pickable = {'other': 'Something else', 'paper': 'A paper', 'project': 'A project'};

typedef Person = ({String id, String name});

/// Picks a member: connections first, or a search by name. No ids to type.
class PersonPicker extends StatefulWidget {
  const PersonPicker({super.key, required this.onPick});

  final ValueChanged<Person> onPick;

  @override
  State<PersonPicker> createState() => _PersonPickerState();
}

class _PersonPickerState extends State<PersonPicker> {
  Timer? _wait;
  List<Person> _people = const [];
  String _note = 'Search by name (3 letters or more).';
  int _run = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _search(''));
  }

  @override
  void dispose() {
    _wait?.cancel();
    super.dispose();
  }

  Future<void> _search(String q) async {
    if (!mounted) return;
    final api = AgoraScope.of(context).agora;
    final run = ++_run;
    try {
      final people = q.length < 3
        ? [for (final c in await api.groupAdmin.connections()) (id: c.userId, name: c.displayName)]
        : [for (final h in await api.care.search(q, type: 'people', limit: 8)) (id: h.id, name: h.title)];
      if (!mounted || run != _run) return;
      setState(() {
        _people = people.take(8).toList();
        _note = q.length >= 3 ? (people.isEmpty ? 'No one by that name.' : 'Choose a person.')
          : people.isEmpty ? 'Search by name (3 letters or more).' : 'Your connections, or search by name.';
      });
    } catch (e) {
      if (mounted && run == _run) setState(() { _people = const []; _note = friendlyError(e); });
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    TextField(key: const Key('assist-person'), decoration: const InputDecoration(labelText: 'Who helped you'),
      onChanged: (v) {
        _wait?.cancel();
        _wait = Timer(const Duration(milliseconds: 350), () => _search(v.trim()));
      }),
    Semantics(liveRegion: true, child: HelpText(_note, padding: const EdgeInsets.symmetric(vertical: 4))),
    Wrap(spacing: 8, children: [for (final p in _people)
      ActionChip(label: Text(p.name), onPressed: () => widget.onPick(p))]),
  ]);
}

/// Write a new thank-you, or correct [existing] (still unanswered). Calls [onDone] once the server took it.
class AssistForm extends StatefulWidget {
  const AssistForm({super.key, this.to, this.existing, required this.onDone});

  final Person? to;
  final Assist? existing;
  final VoidCallback onDone;

  @override
  State<AssistForm> createState() => _AssistFormState();
}

class _AssistFormState extends State<AssistForm> {
  late final _text = TextEditingController(text: widget.existing?.text ?? '');
  late final _link = TextEditingController(text: widget.existing?.link ?? '');
  late String _kind = widget.existing?.kind ?? 'other';
  late Person? _to = widget.to;
  String? _problem;
  bool _busy = false;

  @override
  void dispose() {
    _text.dispose();
    _link.dispose();
    super.dispose();
  }

  String get _length {
    final n = _text.text.trim().length;
    if (n < assistMinText) return '${assistMinText - n} more characters needed';
    if (n > assistMaxText) return '${n - assistMaxText} characters too many';
    return '$n of $assistMaxText characters';
  }

  Future<void> _send() async {
    final text = _text.text.trim();
    final old = widget.existing;
    if (old == null && _to == null) return setState(() => _problem = 'Choose who helped you.');
    if (text.length < assistMinText || text.length > assistMaxText) {
      return setState(() => _problem = 'Write between $assistMinText and $assistMaxText characters.');
    }
    setState(() { _busy = true; _problem = null; });
    final api = AssistsClient(AgoraScope.of(context).features.http);
    try {
      if (old == null) {
        await api.give(receiverId: _to!.id, text: text, kind: _kind, link: _link.text.trim());
      } else {
        await api.edit(old.id, text: text, kind: _kind, link: _link.text.trim());
      }
      if (mounted) widget.onDone();
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = friendlyError(e); });
    }
  }

  @override
  Widget build(BuildContext context) {
    final kinds = {..._pickable, if (!_pickable.containsKey(_kind)) _kind: assistKindLabel(_kind)};
    return ListView(padding: const EdgeInsets.all(16), children: [
      if (widget.existing == null)
        if (_to == null) PersonPicker(onPick: (p) => setState(() => _to = p))
        else Align(alignment: AlignmentDirectional.centerStart, child: InputChip(label: Text('To ${_to!.name}'),
          deleteButtonTooltipMessage: 'Choose someone else', onDeleted: () => setState(() => _to = null))),
      const SizedBox(height: 12),
      TextField(key: const Key('assist-text'), controller: _text, maxLines: 6, minLines: 4,
        onChanged: (_) => setState(() {}),
        decoration: const InputDecoration(labelText: 'What they did, and what it unblocked', alignLabelWithHint: true)),
      Semantics(liveRegion: true, child: HelpText(_length, padding: const EdgeInsets.symmetric(vertical: 4))),
      const HelpText('Name the thing they did and what you could do afterwards. Leave out anything they or others '
        'would not want public.', padding: EdgeInsets.only(bottom: 8)),
      Wrap(spacing: 8, children: [for (final k in kinds.entries) ChoiceChip(label: Text(k.value),
        selected: _kind == k.key, onSelected: (_) => setState(() => _kind = k.key))]),
      TextField(key: const Key('assist-link'), controller: _link, keyboardType: TextInputType.url,
        decoration: const InputDecoration(labelText: 'Link or DOI (optional)')),
      const SizedBox(height: 12),
      if (_problem != null) ProblemText(_problem!),
      FilledButton(key: const Key('assist-send'), onPressed: _busy ? null : _send,
        child: Text(_busy ? 'Sending…' : widget.existing == null ? 'Send thank-you' : 'Save changes')),
      const HelpText('It is signed with your name and sealed. They accept or decline it; you can correct or withdraw '
        'it until they do.', padding: EdgeInsets.only(top: 8)),
    ]);
  }
}
