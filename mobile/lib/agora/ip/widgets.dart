/// Small pieces shared by the Seals, IP registry, Clean Title and ledger screens.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/empty_note.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api.dart';
import 'files.dart';
import 'proof.dart';

Future<T?> push<T>(BuildContext context, Widget screen) =>
  Navigator.of(context).push(MaterialPageRoute<T>(builder: (_) => screen));

/// A screen of one of these modules: only its content once `GET /v1/features` lists [module]. A notification or an old
/// screen never loads anything from a switched-off feature.
class IpGate extends StatelessWidget {
  const IpGate({super.key, required this.module, required this.title, required this.builder});

  final String module, title;
  final WidgetBuilder builder;

  @override
  Widget build(BuildContext context) {
    final on = AgoraScope.of(context).launchFeatures;
    return ListenableBuilder(listenable: on, builder: (context, _) => on.isOn(module) ? builder(context)
      : Scaffold(appBar: AppBar(title: Text(title)), body: const Center(child: Padding(padding: EdgeInsets.all(32),
          child: Text(unavailableText, textAlign: TextAlign.center)))));
  }
}

enum Tone { ok, warn, bad, quiet }

/// A state in words, with an icon: never colour alone.
class StateLine extends StatelessWidget {
  const StateLine(this.text, {super.key, required this.tone, required this.glyph});

  final String text, glyph;
  final Tone tone;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final color = switch (tone) { Tone.bad => colors.error, Tone.quiet => colors.onSurfaceVariant, _ => colors.primary };
    return Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(crossAxisAlignment: CrossAxisAlignment.start,
      children: [AgoraGlyph(glyph, size: 20, color: color), const SizedBox(width: 8),
        Expanded(child: Text(text, style: TextStyle(color: color, fontWeight: FontWeight.w600)))]));
  }
}

/// "What happens next".
class NextLine extends StatelessWidget {
  const NextLine(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) => Container(width: double.infinity, margin: const EdgeInsets.symmetric(vertical: 8),
    padding: const EdgeInsets.all(12), decoration: BoxDecoration(borderRadius: BorderRadius.circular(10),
      color: Theme.of(context).colorScheme.surfaceContainerHighest), child: Text(text));
}

/// A card with a heading (announced as one).
class Panel extends StatelessWidget {
  const Panel({super.key, this.title, required this.children});
  final String? title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Card(margin: const EdgeInsets.fromLTRB(12, 6, 12, 6), child: Padding(
    padding: const EdgeInsets.all(16), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (title != null) Padding(padding: const EdgeInsets.only(bottom: 8), child: Semantics(header: true,
        child: Text(title!, style: Theme.of(context).textTheme.titleMedium))),
      ...children,
    ])));
}

/// A label above its value (never side by side: large text).
class Fact extends StatelessWidget {
  const Fact(this.label, this.value, {super.key});
  final String label, value;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(bottom: 8), child: MergeSemantics(
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(label, style: Theme.of(context).textTheme.labelMedium?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)),
      Text(value)])));
}

Widget small(BuildContext context, String text) => Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Text(text,
  style: Theme.of(context).textTheme.bodySmall?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)));

/// Buttons that wrap under each other when the text is large.
class ButtonRow extends StatelessWidget {
  const ButtonRow(this.children, {super.key});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 8),
    child: Wrap(spacing: 8, runSpacing: 8, children: children));
}

/// The list every one of these screens scrolls: everything is built, so screen readers and tests reach all of it.
class Body extends StatelessWidget {
  const Body(this.children, {super.key});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(physics: const AlwaysScrollableScrollPhysics(),
    padding: const EdgeInsets.only(top: 6, bottom: 96),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children));
}

Widget padded(Widget child) => Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6), child: child);

/// Runs an action, shows a message, and says why when it fails. True when it worked.
Future<bool> act(BuildContext context, Future<void> Function() run, {String? done, String? doing}) async {
  try {
    await run();
    if (done != null && context.mounted) showAgoraSnack(context, done);
    return true;
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: doing);
    return false;
  }
}

/// Asks for a line of text; null when cancelled.
Future<String?> askText(BuildContext context, {required String title, required String label, required String action,
    bool required = false, int maxLength = 300}) =>
  showDialog<String>(context: context, builder: (_) => _AskText(title, label, action, required, maxLength));

class _AskText extends StatefulWidget {
  const _AskText(this.title, this.label, this.action, this.needed, this.maxLength);
  final String title, label, action;
  final bool needed;
  final int maxLength;

  @override
  State<_AskText> createState() => _AskTextState();
}

class _AskTextState extends State<_AskText> {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(scrollable: true, title: Text(widget.title),
    content: TextField(key: const Key('ask-text'), controller: _text, maxLines: null, maxLength: widget.maxLength,
      onChanged: (_) => setState(() {}), decoration: InputDecoration(labelText: widget.label)),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(key: const Key('ask-ok'), onPressed: widget.needed && _text.text.trim().isEmpty ? null
        : () => Navigator.pop(context, _text.text.trim()), child: Text(widget.action)),
    ]);
}

/// One of a few choices, shown as a row that opens a list (large text never overflows).
class PickTile extends StatelessWidget {
  const PickTile({super.key, required this.label, required this.value, required this.options, required this.onChanged,
    this.empty = 'Choose…'});

  final String label, empty;
  final String? value;
  final Map<String, String> options;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) => ListTile(title: Text(label), subtitle: Text(options[value] ?? empty),
    trailing: const Icon(Icons.expand_more_rounded), enabled: onChanged != null && options.isNotEmpty,
    onTap: () async {
      final picked = await showDialog<String>(context: context, builder: (c) => SimpleDialog(title: Text(label), children: [
        for (final e in options.entries) SimpleDialogOption(onPressed: () => Navigator.pop(c, e.key),
          child: Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text(e.value,
            style: e.key == value ? const TextStyle(fontWeight: FontWeight.bold) : null)))]));
      if (picked != null) onChanged?.call(picked);
    });
}

/// Large radio choices with a line of explanation each.
class Choices extends StatelessWidget {
  const Choices({super.key, required this.legend, required this.value, required this.options, required this.onChanged});

  final String legend, value;
  final List<(String, String, String?)> options;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    SectionTitle(legend),
    RadioGroup<String>(groupValue: value, onChanged: (v) => onChanged(v ?? value), child: Column(children: [
      for (final (key, label, hint) in options) RadioListTile<String>(key: Key('choice-$key'), value: key,
        title: Text(label), subtitle: hint == null ? null : Text(hint))])),
  ]);
}

/// The same warning as the web before anything becomes public, with a box that must be ticked.
class PublishWarning extends StatelessWidget {
  const PublishWarning({super.key, required this.warning, required this.understood, required this.onChanged});

  final String warning;
  final bool understood;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Container(margin: const EdgeInsets.all(12), decoration: BoxDecoration(
        border: Border.all(color: c.error), borderRadius: BorderRadius.circular(10)),
      padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('Before you make this public', style: TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 6), Text(warning),
        CheckboxListTile(key: const Key('publish-understood'), contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading, title: const Text('I understand, make it public'),
          value: understood, onChanged: (v) => onChanged(v ?? false)),
      ]));
  }
}

/// A file chosen on this phone and, once read, its fingerprint.
class HashedFile {
  const HashedFile(this.file, this.sha256);
  final PickedFile file;
  final String sha256;
}

/// Picks a file and works out its fingerprint here, piece by piece. The file itself goes nowhere.
class FilePick extends StatefulWidget {
  const FilePick({super.key, required this.label, required this.value, required this.onChanged, this.hint});

  final String label;
  final String? hint;
  final HashedFile? value;
  final ValueChanged<HashedFile?> onChanged;

  @override
  State<FilePick> createState() => _FilePickState();
}

class _FilePickState extends State<FilePick> {
  double? _share;
  String? _problem;
  int _run = 0;

  Future<void> _pick() async {
    final mine = ++_run;
    try {
      final f = await ipFiles.pick();
      if (f == null || !mounted || mine != _run) {
        await f?.discard();
        return;
      }
      // The one chosen before is no longer read (a new pick of the same name may sit on the same path).
      final old = widget.value?.file;
      if (old != null && old.path != f.path) unawaited(old.discard());
      widget.onChanged(null);
      setState(() { _share = 0; _problem = null; });
      var shown = 0.0;
      final sum = await sha256OfStream(f.open(), onBytes: (done) {
        final s = f.size > 0 ? done / f.size : 0.0;
        if (mounted && mine == _run && s - shown >= 0.02) setState(() => _share = shown = s);
      });
      if (!mounted || mine != _run) return;
      setState(() => _share = null);
      widget.onChanged(HashedFile(f, sum));
    } catch (_) {
      if (mounted && mine == _run) setState(() { _share = null; _problem = 'This file could not be read. Choose it again.'; });
    }
  }

  @override
  Widget build(BuildContext context) {
    final v = widget.value;
    return Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8), child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        OutlinedButton.icon(key: Key('pick-${widget.label}'), onPressed: _share == null ? _pick : null,
          icon: const Icon(Icons.attach_file_rounded),
          label: Text(v == null ? 'Choose: ${widget.label}' : 'Choose another: ${widget.label}')),
        Semantics(liveRegion: true, child: _share != null
          ? Padding(padding: const EdgeInsets.only(top: 6), child: Text('Reading the file on this phone, ${(_share! * 100).round()}%'))
          : v == null ? const SizedBox.shrink()
          : Padding(padding: const EdgeInsets.only(top: 6), child: Text('${v.file.name} (${sizeLabel(v.file.size)}): fingerprint ready'))),
        if (_problem != null) ProblemText(_problem!),
        small(context, widget.hint ?? 'Your phone works out a fingerprint of the file. The file stays on this phone; only the fingerprint is sent.'),
      ]));
  }
}

/// Choose people by name (connections, and a group's members). Nobody types an id.
class PeoplePicker extends StatelessWidget {
  const PeoplePicker({super.key, required this.label, required this.value, required this.onChanged, this.groupId,
    this.exclude = const {}, this.hint, this.max = 20});

  final String label;
  final String? hint, groupId;
  final List<Person> value;
  final ValueChanged<List<Person>> onChanged;
  final Set<String> exclude;
  final int max;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    for (final p in value) ListTile(leading: const AgoraGlyph('person'), title: Text(p.name), trailing: IconButton(
      tooltip: 'Remove ${p.name}', icon: const Icon(Icons.close_rounded),
      onPressed: () => onChanged([for (final x in value) if (x.id != p.id) x]))),
    if (value.length < max) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Align(
      alignment: AlignmentDirectional.centerStart, child: TextButton.icon(key: Key('people-$label'),
        icon: const Icon(Icons.person_add_alt_rounded), label: Text(label), onPressed: () async {
          final p = await pickPerson(context, groupId: groupId, exclude: {...exclude, ...value.map((p) => p.id)});
          if (p != null) onChanged([...value, p]);
        }))),
    if (hint != null) padded(small(context, hint!)),
  ]);
}

Future<Person?> pickPerson(BuildContext context, {String? groupId, Set<String> exclude = const {}}) {
  final api = ipApi(context);
  return push<Person>(context, Scaffold(appBar: AppBar(title: const Text('Choose a person')),
    body: AgoraLoader<List<Person>>(load: () => api.people(groupId: groupId), builder: (context, all, _) {
      final free = all.where((p) => !exclude.contains(p.id)).toList();
      return free.isEmpty ? emptyList('Nobody left to add. You can name people you are connected with.')
        : ListView(children: [for (final p in free) ListTile(leading: const AgoraGlyph('person'), title: Text(p.name),
            onTap: () => Navigator.pop(context, p))]);
    })));
}

/// Whether one of these modules is on for this member right now.
bool ipFeatureOn(BuildContext context, String module) => AgoraScope.of(context).launchFeatures.isOn(module);
