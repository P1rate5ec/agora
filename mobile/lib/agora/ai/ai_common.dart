/// Pieces the AI screens share.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'ai_models.dart';

/// Like [friendlyError], but the AI routes send a plain sentence also when the allowance is used up (429) or the
/// AI is paused or unavailable (503); that sentence is shown.
String aiError(Object e) {
  if (e is AgoraApiException && const {400, 403, 404, 409, 422, 429, 503}.contains(e.statusCode)) {
    final m = e.message.trim();
    if (m.isNotEmpty && m.length <= 300 && !RegExp(r'^HTTP \d|/v\d|[{}\[\]<>_]|Exception').hasMatch(m)) {
      final s = '${m[0].toUpperCase()}${m.substring(1)}';
      return RegExp(r'[.!?]$').hasMatch(s) ? s : '$s.';
    }
  }
  return friendlyError(e);
}

/// "2026-12-25 14:30", in the phone's time zone.
String timeText(DateTime? t) {
  if (t == null) return '';
  final l = t.toLocal();
  return '${dayText(l)} ${l.hour.toString().padLeft(2, '0')}:${l.minute.toString().padLeft(2, '0')}';
}

/// Shows [child] only while the server says [feature] is on for this member. A notification can lead here before
/// that is known, or after the feature was switched off again.
class AiGate extends StatelessWidget {
  const AiGate({super.key, required this.feature, required this.title, required this.child});

  final String feature, title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final on = AgoraScope.of(context).launchFeatures;
    return ListenableBuilder(listenable: on, builder: (context, _) => on.isOn(feature) ? child
      : Scaffold(appBar: AppBar(title: Text(title)), body: const Center(child: SingleChildScrollView(
          padding: EdgeInsets.all(32), child: Text('This is not available yet.', textAlign: TextAlign.center)))));
  }
}

/// A scrolling page that keeps everything on it alive, so typed text survives scrolling.
class AiPage extends StatelessWidget {
  const AiPage({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(physics: const AlwaysScrollableScrollPhysics(),
    padding: const EdgeInsets.only(bottom: 32),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children));
}

/// Paragraph with the page's side margins.
class Para extends StatelessWidget {
  const Para(this.text, {super.key, this.style});

  final String text;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
    child: Text(text, style: style));
}

/// Buttons in a row that wraps.
class Buttons extends StatelessWidget {
  const Buttons(this.children, {super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
    child: Wrap(spacing: 8, runSpacing: 4, children: children));
}

/// Text written by AI, always marked.
class AiText extends StatelessWidget {
  const AiText(this.text, {super.key, this.label = 'AI'});

  final String text, label;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
    child: Card(margin: EdgeInsets.zero, color: Theme.of(context).colorScheme.secondaryContainer,
      child: Padding(padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: Theme.of(context).textTheme.labelSmall),
          SelectableText(text),
        ]))));
}

/// One part of a page with its own loading and retry.
class AiPart<T> extends StatefulWidget {
  const AiPart({super.key, required this.load, required this.builder, this.problem = 'Could not load this part.'});

  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final String problem;

  @override
  State<AiPart<T>> createState() => _AiPartState<T>();
}

class _AiPartState<T> extends State<AiPart<T>> {
  T? _data;
  Object? _error;
  bool _has = false;
  int _seq = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_seq == 0) unawaited(_load());
  }

  Future<void> _load() async {
    final seq = ++_seq;
    try {
      final data = await widget.load();
      if (mounted && seq == _seq) setState(() { _data = data; _has = true; _error = null; });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_error case final Object e) return PartProblem(text: widget.problem, error: e, onRetry: _load);
    if (!_has) {
      return const Padding(padding: EdgeInsets.all(16),
        child: Center(child: CircularProgressIndicator(semanticsLabel: 'Loading')));
    }
    return widget.builder(context, _data as T, _load);
  }
}

/// One action at a time, with its problem kept on the screen.
mixin AiBusy<W extends StatefulWidget> on State<W> {
  bool busy = false;
  String? problem;

  /// True when [run] finished.
  Future<bool> act(Future<void> Function() run, {String? done}) async {
    if (busy) return false;
    setState(() { busy = true; problem = null; });
    try {
      await run();
      if (mounted && done != null) {
        ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(done)));
      }
      return true;
    } catch (e) {
      if (mounted) setState(() => problem = aiError(e));
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget get problemLine => problem == null ? const SizedBox.shrink()
    : Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: ProblemText(problem!));
}

/// A row showing the current choice; a tap opens the list. Fits any width and text size.
class ChoiceRow extends StatelessWidget {
  const ChoiceRow({super.key, required this.label, required this.value, required this.options,
    required this.onChanged, this.none = 'Choose'});

  final String label, none;
  final String? value;
  final List<(String, String)> options;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) {
    final current = [for (final (v, text) in options) if (v == value) text].firstOrNull;
    return ListTile(title: Text(label), subtitle: Text(current ?? none),
      trailing: const Icon(Icons.arrow_drop_down), enabled: onChanged != null && options.isNotEmpty,
      onTap: () async {
        final picked = await showDialog<String>(context: context, builder: (c) => SimpleDialog(
          title: Text(label),
          children: [for (final (v, text) in options) ListTile(selected: v == value, title: Text(text),
            onTap: () => Navigator.pop(c, v))]));
        if (picked != null) onChanged?.call(picked);
      });
  }
}

/// Search people by name and tick them; ids never show.
class PeoplePicker extends StatefulWidget {
  const PeoplePicker({super.key, required this.label, required this.search, required this.picked,
    required this.onChanged, this.max = 5});

  final String label;
  final Future<List<Named>> Function(String q) search;
  final List<Named> picked;
  final ValueChanged<List<Named>> onChanged;
  final int max;

  @override
  State<PeoplePicker> createState() => _PeoplePickerState();
}

class _PeoplePickerState extends State<PeoplePicker> {
  final _q = TextEditingController();
  List<Named>? _found;
  String? _problem;
  Timer? _wait;
  int _seq = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_seq == 0) unawaited(_search());
  }

  @override
  void dispose() {
    _wait?.cancel();
    _q.dispose();
    super.dispose();
  }

  Future<void> _search() async {
    final seq = ++_seq;
    try {
      final found = await widget.search(_q.text.trim());
      if (mounted && seq == _seq) setState(() { _found = found; _problem = null; });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _problem = aiError(e));
    }
  }

  void _toggle(Named p, bool on) => widget.onChanged([
    for (final x in widget.picked) if (x.id != p.id) x, if (on) p]);

  @override
  Widget build(BuildContext context) {
    final picked = {for (final p in widget.picked) p.id};
    final rows = [...widget.picked, for (final p in _found ?? const <Named>[]) if (!picked.contains(p.id)) p];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SectionTitle(widget.label),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(controller: _q, maxLength: 100,
        decoration: const InputDecoration(labelText: 'Search by name', counterText: ''),
        onChanged: (_) {
          _wait?.cancel();
          _wait = Timer(const Duration(milliseconds: 300), _search);
        })),
      if (_problem != null) Padding(padding: const EdgeInsets.all(16), child: ProblemText(_problem!)),
      if (_found != null && rows.isEmpty) const HelpText('Nobody found. You can ask people you are connected to or '
        'share a group with, who have turned AI on.'),
      for (final p in rows.take(20)) CheckboxListTile(value: picked.contains(p.id),
        title: Text(p.name), subtitle: p.note.isEmpty ? null : Text(p.note),
        onChanged: !picked.contains(p.id) && picked.length >= widget.max ? null : (v) => _toggle(p, v == true)),
    ]);
  }
}

/// How much of the AI allowance is used.
class UsageBars extends StatelessWidget {
  const UsageBars({super.key, required this.usage});

  final PlainUsage usage;

  Widget _bar(String label, int percent) => Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
    child: MergeSemantics(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('$label: $percent% of your allowance'),
      const SizedBox(height: 4),
      ExcludeSemantics(child: LinearProgressIndicator(value: (percent / 100).clamp(0, 1).toDouble())),
    ])));

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    Para(usage.text),
    _bar('Today', usage.todayPercent),
    _bar('This month', usage.monthPercent),
    HelpText('${usage.todayRequests} requests today.'
      '${usage.resetsAt == null ? '' : " Today's allowance resets ${timeText(usage.resetsAt)}."}'),
  ]);
}
