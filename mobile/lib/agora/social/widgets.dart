/// Small pieces shared by the Tickles, Settle It, Surveys and Business screens.
library;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/empty_note.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// A screen of a module: its contents exist only while `GET /v1/features` lists [feature], so nothing is
/// asked of a module that is off.
class ModuleGate extends StatelessWidget {
  const ModuleGate({super.key, required this.feature, required this.title, required this.child});

  final String feature;
  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final on = AgoraScope.of(context).launchFeatures;
    return ListenableBuilder(listenable: on, builder: (context, _) => on.isOn(feature) ? child
      : Scaffold(appBar: AppBar(title: Text(title)), body: const Center(child: Padding(padding: EdgeInsets.all(32),
          child: Text(unavailableText, textAlign: TextAlign.center)))));
  }
}

/// A scrolling page that keeps every child built (so typed text is never lost) and can be pulled to refresh.
class Body extends StatelessWidget {
  const Body(this.children, {super.key, this.bottom = 24});

  final List<Widget> children;
  final double bottom;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(physics: const AlwaysScrollableScrollPhysics(),
    padding: EdgeInsets.fromLTRB(16, 12, 16, bottom),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children));
}

class Heading extends StatelessWidget {
  const Heading(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 16, bottom: 8),
    child: Semantics(header: true, child: Text(text, style: Theme.of(context).textTheme.titleMedium)));
}

class Muted extends StatelessWidget {
  const Muted(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.symmetric(vertical: 2),
    child: Text(text, style: Theme.of(context).textTheme.bodySmall
      ?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)));
}

/// A plain statement set apart from the rest.
class Note extends StatelessWidget {
  const Note(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Card(margin: const EdgeInsets.symmetric(vertical: 6),
    child: Padding(padding: const EdgeInsets.all(12), child: Text(text)));
}

/// A card holding one item and its buttons.
class Box extends StatelessWidget {
  const Box({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Card(margin: const EdgeInsets.symmetric(vertical: 6),
    child: Padding(padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children)));
}

class Buttons extends StatelessWidget {
  const Buttons(this.children, {super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => children.isEmpty ? const SizedBox.shrink()
    : Padding(padding: const EdgeInsets.only(top: 8), child: Wrap(spacing: 8, runSpacing: 8, children: children));
}

/// One action at a time, with a plain reason when it fails. True when it worked.
mixin Busy<T extends StatefulWidget> on State<T> {
  bool busy = false;

  Future<bool> act(Future<void> Function() run, {String? doing, String? done}) async {
    if (busy) return false;
    setState(() => busy = true);
    try {
      await run();
      if (mounted && done != null) showAgoraSnack(context, done);
      return true;
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: doing);
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }
}

Future<void> push(BuildContext context, Widget screen) =>
  Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));

/// A link a member typed: shown in full and copied, not opened from the app.
class LinkText extends StatelessWidget {
  const LinkText(this.url, {super.key});

  final String url;

  @override
  Widget build(BuildContext context) => Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
    Expanded(child: Muted(url)),
    IconButton(tooltip: 'Copy link', icon: const Icon(Icons.copy_rounded, size: 20), onPressed: () async {
      await Clipboard.setData(ClipboardData(text: url));
      if (context.mounted) showAgoraSnack(context, 'Link copied');
    }),
  ]);
}

/// A labelled text box.
Widget field(TextEditingController c, String label, {int lines = 1, int? max, String? help, Key? key,
    ValueChanged<String>? onChanged, TextInputType? keyboard}) => Padding(
  padding: const EdgeInsets.symmetric(vertical: 6),
  child: TextField(key: key, controller: c, minLines: lines, maxLines: lines == 1 ? 1 : lines + 4, maxLength: max,
    onChanged: onChanged, keyboardType: keyboard,
    decoration: InputDecoration(labelText: label, helperText: help, helperMaxLines: 6,
      alignLabelWithHint: true, border: const OutlineInputBorder())));

/// A drop-down that fits a narrow screen at large text.
class Choice<V> extends StatelessWidget {
  const Choice({super.key, required this.label, required this.value, required this.options, required this.onChanged});

  final String label;
  final V? value;
  final Map<V, String> options;
  final ValueChanged<V?> onChanged;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.symmetric(vertical: 6),
    child: DropdownButtonFormField<V>(initialValue: value, isExpanded: true, itemHeight: null,
      decoration: InputDecoration(labelText: label, border: const OutlineInputBorder()),
      items: [for (final e in options.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
      selectedItemBuilder: (_) => [for (final e in options.values) Text(e, overflow: TextOverflow.ellipsis)],
      onChanged: onChanged));
}

/// Asks for some words. Null when cancelled.
Future<String?> askText(BuildContext context, {required String title, required String label, required String action,
    String initial = '', String? body, int max = 500, int min = 0}) => showDialog<String>(context: context,
  builder: (_) => _AskText(title: title, label: label, action: action, initial: initial, body: body,
    max: max, min: min));

class _AskText extends StatefulWidget {
  const _AskText({required this.title, required this.label, required this.action, required this.initial,
    required this.body, required this.max, required this.min});

  final String title, label, action, initial;
  final String? body;
  final int max, min;

  @override
  State<_AskText> createState() => _AskTextState();
}

class _AskTextState extends State<_AskText> {
  late final _text = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
      if (widget.body != null) Text(widget.body!),
      field(_text, widget.label, lines: 3, max: widget.max, key: const Key('ask-text'),
        onChanged: (_) => setState(() {})),
    ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(key: const Key('ask-send'),
        onPressed: _text.text.trim().length < widget.min ? null : () => Navigator.pop(context, _text.text.trim()),
        child: Text(widget.action)),
    ]);
}

/// Asks for one of the server's report reasons and optional details, then sends.
Future<void> reportDialog(BuildContext context, {required List<String> reasons,
    required Future<void> Function(String reason, String details) send}) async {
  final picked = await showDialog<(String, String)>(context: context, builder: (_) => _Report(reasons));
  if (picked == null || !context.mounted) return;
  try {
    await send(picked.$1, picked.$2);
    if (context.mounted) showAgoraSnack(context, 'Report sent to moderators');
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'send the report');
  }
}

class _Report extends StatefulWidget {
  const _Report(this.reasons);

  final List<String> reasons;

  @override
  State<_Report> createState() => _ReportState();
}

class _ReportState extends State<_Report> {
  final _details = TextEditingController();
  String _reason = 'other';

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Report'),
    content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
      Choice<String>(label: 'Reason', value: _reason,
        options: {for (final r in widget.reasons) r: _words(r)}, onChanged: (v) => _reason = v ?? _reason),
      field(_details, 'Details (optional)', lines: 3, max: 500),
    ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(key: const Key('report-send'),
        onPressed: () => Navigator.pop(context, (_reason, _details.text.trim())), child: const Text('Send report')),
    ]);

  static String _words(String r) => r == 'minor' ? 'A child may be at risk'
    : '${r[0].toUpperCase()}${r.substring(1).replaceAll('_', ' ')}';
}

/// "Your turn", "Open" and the like.
class Tag extends StatelessWidget {
  const Tag(this.text, {super.key, this.strong = false});

  final String text;
  final bool strong;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return DecoratedBox(decoration: BoxDecoration(borderRadius: BorderRadius.circular(6),
        color: strong ? c.primary : null, border: Border.all(color: strong ? c.primary : c.outline)),
      child: Padding(padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
        child: Text(text, style: Theme.of(context).textTheme.labelMedium
          ?.copyWith(color: strong ? c.onPrimary : c.onSurface))));
  }
}

/// A row that opens something: title, quiet lines and tags that wrap at any width.
class OpenRow extends StatelessWidget {
  const OpenRow({super.key, required this.title, required this.onTap, this.lines = const [], this.tags = const []});

  final String title;
  final VoidCallback onTap;
  final List<String> lines;
  final List<Widget> tags;

  @override
  Widget build(BuildContext context) => Card(margin: const EdgeInsets.symmetric(vertical: 6),
    child: Semantics(button: true, child: InkWell(onTap: onTap, child: Padding(padding: const EdgeInsets.all(12),
      child: ConstrainedBox(constraints: const BoxConstraints(minHeight: 32),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(title, style: Theme.of(context).textTheme.titleSmall),
          for (final l in lines) Muted(l),
          if (tags.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4),
            child: Wrap(spacing: 6, runSpacing: 4, children: tags)),
        ]))))));
}

/// A tab's own loading, error and empty states.
class LoadList<T> extends StatelessWidget {
  const LoadList({super.key, required this.load, required this.builder});

  final Future<T> Function() load;
  final List<Widget> Function(BuildContext context, T data, Future<void> Function() reload) builder;

  @override
  Widget build(BuildContext context) => AgoraLoader<T>(load: load,
    builder: (context, data, reload) => Body(builder(context, data, reload), bottom: 96));
}

/// "Couldn't load comments" with its own retry.
Widget partProblem(String text, Object error, VoidCallback retry) =>
  PartProblem(text: text, error: error, onRetry: retry);
