import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'feature_parts.dart';

/// The forms of the tools screens: a page that sends, one text, a choice, a report.

/// A page with fields and one button that sends them. It stays open, with the reason, when sending fails; it closes
/// with what [run] returns.
class FormPage extends StatefulWidget {
  const FormPage({super.key, required this.title, required this.action, required this.run, required this.children,
    this.busy = 'Sending…', this.check, this.dirty});

  final String title;
  final String action;
  final String busy;

  /// What is still missing, in words; null when it can be sent.
  final String? Function()? check;
  /// Whether there is something to lose: then going back asks first.
  final bool Function()? dirty;
  final Future<Object?> Function() run;
  final List<Widget> children;

  @override
  State<FormPage> createState() => _FormPageState();
}

class _FormPageState extends State<FormPage> {
  bool _busy = false;
  String? _problem;

  Future<void> _send() async {
    final missing = widget.check?.call();
    setState(() => _problem = missing);
    if (missing != null) return;
    FocusScope.of(context).unfocus();
    setState(() => _busy = true);
    try {
      final out = await widget.run();
      if (mounted) Navigator.pop(context, out);
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = friendlyError(e); });
    }
  }

  Future<void> _leave() async {
    if (_busy) return;
    final lose = widget.dirty?.call() ?? false;
    if (lose && !await confirmAndRun(context, title: 'Leave without sending?', body: 'What you wrote here is lost.',
        action: 'Leave', cancel: 'Keep writing', danger: true, run: () async {})) {
      return;
    }
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) => PopScope(canPop: !_busy && widget.dirty == null,
    onPopInvokedWithResult: (popped, _) { if (!popped) unawaited(_leave()); }, child: Scaffold(
    appBar: AppBar(title: Text(widget.title)),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(16), children: [
      ...widget.children,
      if (_problem != null) Padding(padding: const EdgeInsets.only(top: 12), child: ProblemText(_problem!)),
      const SizedBox(height: 12),
      FilledButton(key: const Key('form-send'), onPressed: _busy ? null : _send,
        child: Text(_busy ? widget.busy : widget.action)),
    ]))));
}

/// One text to write, then [run] with it. True once it was sent.
Future<bool> writeText(BuildContext context, {required String title, String? intro, required String label,
    required String action, required int maxLength, required Future<void> Function(String text) run, String initial = '',
    String? helper, String? hint, bool required = false}) async =>
  await openScreen<Object?>(context, _WritePage(title: title, intro: intro, label: label, action: action,
    maxLength: maxLength, run: run, initial: initial, helper: helper, hint: hint, required: required)) == true;

class _WritePage extends StatefulWidget {
  const _WritePage({required this.title, required this.intro, required this.label, required this.action,
    required this.maxLength, required this.run, required this.initial, required this.helper, required this.hint,
    required this.required});

  final String title, label, action, initial;
  final String? intro, helper, hint;
  final int maxLength;
  final bool required;
  final Future<void> Function(String text) run;

  @override
  State<_WritePage> createState() => _WritePageState();
}

class _WritePageState extends State<_WritePage> {
  late final _text = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: widget.title, action: widget.action,
    dirty: () => _text.text.trim() != widget.initial.trim(),
    check: () => widget.required && _text.text.trim().isEmpty ? 'Write something first.' : null,
    run: () async {
      await widget.run(_text.text.trim());
      return true;
    },
    children: [
      if (widget.intro != null) Padding(padding: const EdgeInsets.only(bottom: 16), child: Text(widget.intro!)),
      TextField(key: const Key('write-text'), controller: _text, maxLength: widget.maxLength, minLines: 4, maxLines: 12,
        decoration: InputDecoration(labelText: widget.label, hintText: widget.hint, helperText: widget.helper,
          helperMaxLines: 6)),
    ]);
}

/// Pick one of a list that is loaded first. Null when nothing was picked.
Future<T?> chooseOne<T extends Object>(BuildContext context, {required String title, String? intro,
    required Future<List<T>> Function() load, required String Function(T row) label, required String empty}) =>
  openScreen<T>(context, Scaffold(appBar: AppBar(title: Text(title)), body: AgoraLoader<List<T>>(load: load,
    builder: (context, rows, _) => rows.isEmpty ? emptyList(empty) : ListView(children: [
      if (intro != null) HelpText(intro, padding: const EdgeInsets.all(16)),
      for (final r in rows) ListTile(title: Text(label(r)), trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.pop(context, r)),
    ]))));

/// A drop-down of plain words.
class Choice<T> extends StatelessWidget {
  const Choice({super.key, required this.label, required this.value, required this.options, required this.onChanged,
    this.helper});

  final String label;
  final T value;
  final Map<T, String> options;
  final ValueChanged<T> onChanged;
  final String? helper;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 12),
    child: DropdownButtonFormField<T>(initialValue: value, isExpanded: true,
      decoration: InputDecoration(labelText: label, helperText: helper, helperMaxLines: 4),
      // One line each in the closed field; the open list shows them whole.
      selectedItemBuilder: (_) => [for (final t in options.values) Align(
        alignment: AlignmentDirectional.centerStart, child: Text(t, maxLines: 1, overflow: TextOverflow.ellipsis))],
      items: [for (final e in options.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
      onChanged: (v) {
        if (v is T) onChanged(v);
      }));
}

/// A text field with the space the forms use.
class Field extends StatelessWidget {
  const Field({super.key, required this.label, required this.controller, required this.maxLength, this.hint,
    this.helper, this.lines = 1, this.onChanged, this.keyboard});

  final TextInputType? keyboard;
  final String label;
  final TextEditingController controller;
  final int maxLength;
  final String? hint;
  final String? helper;
  final int lines;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 12), child: TextField(
    controller: controller, maxLength: maxLength, minLines: lines, maxLines: lines == 1 ? 1 : lines + 8,
    onChanged: onChanged, keyboardType: keyboard ?? (lines > 1 ? TextInputType.multiline : null),
    decoration: InputDecoration(labelText: label, hintText: hint, helperText: helper, alignLabelWithHint: lines > 1,
      helperMaxLines: 6, counterText: lines == 1 ? '' : null)));
}

/// "Julia, stochastic PDEs" -> two items, without repeats.
List<String> commaList(String text, {int max = 20}) => {
  for (final s in text.split(',')) if (s.trim().isNotEmpty) s.trim()}.take(max).toList();

/// Why something is reported (moderation's reasons), in words.
const reportReasonWords = {'spam': 'Spam', 'harassment': 'Harassment', 'hate': 'Hate', 'sexual': 'Sexual content',
  'violence': 'Violence', 'self_harm': 'Self-harm', 'impersonation': 'Pretending to be someone else', 'scam': 'Scam',
  'minor': 'A child may be at risk', 'other': 'Something else'};

/// Why, and a few words, then [send]. True once it was reported.
Future<bool> reportWith(BuildContext context, {required String title, required int maxDetails,
    required Future<void> Function(String reason, String details) send}) async {
  final sent = await openScreen<Object?>(context, _ReportPage(title: title, maxDetails: maxDetails, send: send)) == true;
  if (sent && context.mounted) showAgoraSnack(context, 'Reported. Moderators will look at it.');
  return sent;
}

class _ReportPage extends StatefulWidget {
  const _ReportPage({required this.title, required this.maxDetails, required this.send});

  final String title;
  final int maxDetails;
  final Future<void> Function(String reason, String details) send;

  @override
  State<_ReportPage> createState() => _ReportPageState();
}

class _ReportPageState extends State<_ReportPage> {
  final _details = TextEditingController();
  String _reason = 'spam';

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: widget.title, action: 'Send report',
    run: () async {
      await widget.send(_reason, _details.text.trim());
      return true;
    },
    children: [
      Choice<String>(label: 'What is wrong?', value: _reason, options: reportReasonWords,
        onChanged: (v) => setState(() => _reason = v)),
      Field(label: 'Details (optional)', controller: _details, maxLength: widget.maxDetails, lines: 3),
    ]);
}

