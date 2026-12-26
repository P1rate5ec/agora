/// The pieces of the IP registry's forms: who worked on it, claimed shares, licence and terms, who can see it, a new
/// file version. The request bodies are the web's (web/src/components/ipregistry).
library;

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/parts.dart';
import 'api.dart';
import 'models.dart';
import 'widgets.dart';

Widget personState(String state) => switch (state) {
  'confirmed' => const StateLine('Confirmed', tone: Tone.ok, glyph: 'done'),
  'waiting' => const StateLine('Asked, no answer yet', tone: Tone.quiet, glyph: 'wait'),
  _ => const StateLine('Name only', tone: Tone.quiet, glyph: 'person'),
};

/// People with an account (they are asked to confirm) and people without one (name only).
class ContributorsField extends StatelessWidget {
  const ContributorsField({super.key, required this.value, required this.onChanged, this.meId});

  final List<Named> value;
  final ValueChanged<List<Named>> onChanged;
  final String? meId;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    const SectionTitle('Who worked on it (optional)'),
    for (final r in value) Padding(key: ObjectKey(r), padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6), child: Row(children: [
      Expanded(child: TextFormField(initialValue: r.roles, maxLength: 300, onChanged: (v) => r.roles = v,
        decoration: InputDecoration(labelText: '${r.id != null && r.id == meId ? 'You' : r.name}: what they did',
          hintText: 'for example: data, analysis', counterText: ''))),
      IconButton(tooltip: 'Remove ${r.name}', icon: const Icon(Icons.close_rounded),
        onPressed: () => onChanged([for (final x in value) if (!identical(x, r)) x])),
    ])),
    PeoplePicker(label: 'Add a member', value: const [], exclude: {for (final r in value) if (r.id != null) r.id!},
      onChanged: (p) => onChanged([...value, for (final x in p) Named(id: x.id, name: x.name)]),
      hint: 'They are asked to confirm. Until then only the people on the page see their name.'),
    padded(TextButton.icon(icon: const Icon(Icons.badge_outlined), label: const Text('Add someone without an account'),
      onPressed: () async {
        final name = await askText(context, title: 'Someone without an account', label: 'Their name', action: 'Add',
          required: true, maxLength: 200);
        if (name != null && !value.any((r) => r.id == null && r.name.toLowerCase() == name.toLowerCase())) {
          onChanged([...value, Named(name: name)]);
        }
      })),
  ]);
}

/// Claimed shares in percent.
class SharesField extends StatefulWidget {
  const SharesField({super.key, required this.value, required this.onChanged, this.groupId});

  final List<ShareRow> value;
  final ValueChanged<List<ShareRow>> onChanged;
  final String? groupId;

  @override
  State<SharesField> createState() => _SharesFieldState();
}

class _SharesFieldState extends State<SharesField> {
  /// Bumped when the numbers change from outside the text fields.
  int _round = 0;

  void _even() {
    final rows = widget.value;
    final each = 10000 ~/ rows.length;
    for (var i = 0; i < rows.length; i++) {
      rows[i].percent = percent(i == 0 ? 10000 - each * (rows.length - 1) : each);
    }
    setState(() => _round++);
    widget.onChanged(rows);
  }

  @override
  Widget build(BuildContext context) {
    final rows = widget.value;
    final total = rows.fold(0, (n, r) => n + (bps(r.percent) ?? 0));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Claimed shares'),
      for (final (i, r) in rows.indexed) Padding(key: ValueKey('$_round ${r.id ?? r.name} $i'),
        padding: const EdgeInsets.symmetric(horizontal: 16), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Expanded(child: TextFormField(key: Key('share-$i'), initialValue: r.percent,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(labelText: '${r.name}: percent', suffixText: '%',
                helperText: r.id == null ? 'name only' : null),
              onChanged: (v) => setState(() { r.percent = v; widget.onChanged(rows); }))),
            if (rows.length > 1) IconButton(tooltip: 'Remove ${r.name}', icon: const Icon(Icons.close_rounded),
              onPressed: () => widget.onChanged([for (final x in rows) if (!identical(x, r)) x])),
          ]),
          TextFormField(initialValue: r.basis, maxLength: 300, onChanged: (v) => r.basis = v,
            decoration: InputDecoration(labelText: 'Why ${r.name} has a share (optional)', counterText: '')),
        ])),
      padded(Semantics(liveRegion: true, child: Text(
        'Together ${percent(total)}%${total == 10000 ? '' : ', it has to be 100%'}'))),
      if (rows.length > 1) padded(Align(alignment: AlignmentDirectional.centerStart,
        child: TextButton(onPressed: _even, child: const Text('Split evenly')))),
      PeoplePicker(label: 'Add an owner', value: const [], groupId: widget.groupId,
        exclude: {for (final r in rows) if (r.id != null) r.id!},
        onChanged: (p) => widget.onChanged([...rows, for (final x in p) ShareRow(id: x.id, name: x.name)]),
        hint: 'They are asked to confirm their share.'),
      padded(TextButton.icon(icon: const Icon(Icons.badge_outlined), label: const Text('Add an owner without an account'),
        onPressed: () async {
          final name = await askText(context, title: 'A person or institution without an account', label: 'Name',
            action: 'Add', required: true, maxLength: 200);
          if (name != null) widget.onChanged([...rows, ShareRow(name: name)]);
        })),
    ]);
  }
}

const _plainLicence = {'custom': 'My own words', 'research-only': 'Research only', 'commercial-field': 'Commercial, one field only'};

/// One-tap licences. Agora shows what each allows and does not recommend one. [options] values are the catalogue's
/// entries (maps) or plain names.
class LicenceField extends StatelessWidget {
  const LicenceField({super.key, required this.value, required this.options, required this.onChanged, required this.custom});

  final String value;
  final Json options;
  final ValueChanged<String> onChanged;
  final TextEditingController custom;

  String? _hint(String key, Object? l) {
    if (key == 'custom') return 'Write the terms yourself.';
    if (l is! Map) return null;
    final yes = [if (l['commercial'] == true) 'commercial use', if (l['derivatives'] == true) 'changes'];
    return '${str(l['summary'])}${yes.isEmpty ? '' : ' Allows ${yes.join(' and ')}.'}';
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    Choices(legend: 'What may others do with it?', value: value, onChanged: onChanged, options: [
      for (final e in options.entries) (e.key, _plainLicence[e.key] ?? (e.value is Map ? str(obj(e.value)['name']) : str(e.value)),
        _hint(e.key, e.value))]),
    if (value == 'custom') padded(TextField(key: const Key('licence-own'), controller: custom, minLines: 3, maxLines: 8,
      maxLength: 50000, decoration: const InputDecoration(labelText: 'Your terms', helperMaxLines: 4,
        helperText: 'Say who may use it, for what, and whether they must name you.'))),
    padded(small(context, 'These are templates and short summaries, not legal advice.')),
  ]);
}

/// Who can see it. Going public always shows the patent warning first. A title belongs to one group (or none), chosen
/// when it was made: [fixedGroup] then holds its id, or '' for none.
class VisibilityChoice {
  VisibilityChoice({this.visibility = 'private', this.groupId = '', this.understood = false});
  String visibility, groupId;
  bool understood;

  String? problem([String? was]) => visibility == 'group' && groupId.isEmpty ? 'Choose the group.'
    : visibility == 'public' && was != 'public' && !understood
      ? 'Read the note about patents and tick the box before making this public.' : null;
}

class VisibilityField extends StatefulWidget {
  const VisibilityField({super.key, required this.value, required this.warning, required this.onChanged, this.was,
    this.fixedGroup});

  final VisibilityChoice value;
  final String warning;
  final VoidCallback onChanged;
  final String? was, fixedGroup;

  @override
  State<VisibilityField> createState() => _VisibilityFieldState();
}

class _VisibilityFieldState extends State<VisibilityField> {
  Map<String, String> _groups = const {};
  bool _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked || widget.fixedGroup != null) return;
    _asked = true;
    ipApi(context).groups().then((all) {
      if (mounted) setState(() => _groups = {for (final g in all) g.id: g.name});
    }).catchError((Object _) {});  // only the group choice is then missing
  }

  @override
  Widget build(BuildContext context) {
    final v = widget.value;
    void changed(VoidCallback f) {
      setState(f);
      widget.onChanged();
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Choices(legend: 'Who can see it?', value: v.visibility,
        onChanged: (x) => changed(() { v.visibility = x; v.understood = false; }), options: [
          ('private', 'Only the people on it', null),
          if (widget.fixedGroup != '' && (widget.fixedGroup != null || _groups.isNotEmpty))
            ('group', widget.fixedGroup != null ? 'Its group' : 'A group', null),
          ('public', 'Every member of Agora', 'Counts as publishing.')]),
      if (v.visibility == 'group' && widget.fixedGroup == null) PickTile(label: 'Group', value: v.groupId,
        options: _groups, onChanged: (g) => changed(() => v.groupId = g)),
      if (v.visibility == 'public' && widget.was != 'public') PublishWarning(warning: widget.warning,
        understood: v.understood, onChanged: (x) => changed(() => v.understood = x)),
    ]);
  }
}

/// A form on its own screen: [children], the problem line, one button. [submit] returns a problem sentence, or null
/// when done (the screen then closes with true).
class FormScreen extends StatefulWidget {
  const FormScreen({super.key, required this.title, required this.action, required this.children, required this.submit});

  final String title, action;
  final List<Widget> Function(BuildContext context, VoidCallback changed) children;
  final Future<String?> Function() submit;

  @override
  State<FormScreen> createState() => _FormScreenState();
}

class _FormScreenState extends State<FormScreen> {
  String? _problem;
  bool _busy = false;

  Future<void> _send() async {
    setState(() { _busy = true; _problem = null; });
    String? problem;
    final ok = await act(context, () async => problem = await widget.submit());
    if (!mounted) return;
    setState(() { _busy = false; _problem = problem; });
    if (ok && problem == null) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text(widget.title)), body: Body([
    ...widget.children(context, () => setState(() => _problem = null)),
    if (_problem != null) padded(ProblemText(_problem!)),
    padded(FilledButton(key: const Key('form-submit'), onPressed: _busy ? null : _send,
      child: Text(_busy ? 'Working…' : widget.action))),
  ]));
}

/// A new file version of a record or title.
class NewVersionScreen extends StatefulWidget {
  const NewVersionScreen({super.key, required this.hint, required this.add});

  final String hint;
  final Future<void> Function(String sha256, String note) add;

  @override
  State<NewVersionScreen> createState() => _NewVersionScreenState();
}

class _NewVersionScreenState extends State<NewVersionScreen> {
  HashedFile? _file;
  final _note = TextEditingController();

  @override
  void dispose() {
    _file?.file.discard();
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormScreen(title: 'Add a new version', action: 'Add version',
    submit: () async {
      if (_file == null) return 'Choose the new file.';
      await widget.add(_file!.sha256, _note.text.trim());
      return null;
    },
    children: (context, changed) => [
      FilePick(label: 'the new file', value: _file, onChanged: (f) { _file = f; changed(); }),
      padded(TextField(controller: _note, maxLength: 1000, decoration: const InputDecoration(labelText: 'What is new (optional)'))),
      padded(small(context, widget.hint)),
    ]);
}

/// Versions, newest first.
class Versions extends StatelessWidget {
  const Versions(this.versions, {super.key});
  final List<Json> versions;

  @override
  Widget build(BuildContext context) => Panel(title: 'Versions', children: [
    for (final v in versions.reversed) Fact('Version ${v['version']}',
      '${day(v['at'])}${str(v['note']).isEmpty ? '' : ': ${v['note']}'}'),
  ]);
}

/// "What happened when", with the download of the timeline and all its proofs for the people on the item.
class TrailPanel extends StatelessWidget {
  const TrailPanel({super.key, required this.itemId, required this.canExport, required this.onExport});

  final String itemId;
  final bool canExport;
  final VoidCallback onExport;

  @override
  Widget build(BuildContext context) {
    final api = ipApi(context);
    return Panel(title: 'What happened when', children: [
      _Loaded(load: () => api.trail(itemId), builder: (context, t) => Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          for (final l in objList(t['trail'])) Padding(padding: const EdgeInsets.only(bottom: 6),
            child: Text('${trailText(l, t['people'])} · ${day(l['at'])}')),
          small(context, 'A time shows that a file existed unchanged by then. It does not show who made it or who owns it.'),
        ])),
      if (canExport) ButtonRow([OutlinedButton(onPressed: onExport, child: const Text('Share with all proofs'))]),
    ]);
  }
}

/// A part of a page that loads on its own and never blocks the rest.
class _Loaded extends StatefulWidget {
  const _Loaded({required this.load, required this.builder});
  final Future<Json> Function() load;
  final Widget Function(BuildContext, Json) builder;

  @override
  State<_Loaded> createState() => _LoadedState();
}

class _LoadedState extends State<_Loaded> {
  late Future<Json> _future = widget.load();

  @override
  Widget build(BuildContext context) => FutureBuilder<Json>(future: _future, builder: (context, s) {
    if (s.hasError) {
      return PartProblem(text: "The history couldn't load.", error: s.error!,
        onRetry: () => setState(() { _future = widget.load(); }));
    }
    if (!s.hasData) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading'));
    return widget.builder(context, s.data!);
  });
}

