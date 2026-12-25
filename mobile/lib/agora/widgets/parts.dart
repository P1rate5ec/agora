import 'package:material_ui/material_ui.dart';

import 'errors.dart';
import 'linked_text.dart';

/// Small pieces shared by the settings, safety and group-management screens.

/// A heading above a block of rows (announced as a heading by screen readers).
class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(16, 20, 16, 4),
    child: Semantics(header: true, child: Text(text, style: Theme.of(context).textTheme.titleSmall)));
}

/// A quiet explanation under a heading or row.
class HelpText extends StatelessWidget {
  const HelpText(this.text, {super.key, this.padding = const EdgeInsets.fromLTRB(16, 4, 16, 8)});

  final String text;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => Padding(padding: padding, child: Text(text,
    style: Theme.of(context).textTheme.bodySmall?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)));
}

/// An error line that screen readers announce when it appears.
class ProblemText extends StatelessWidget {
  const ProblemText(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Semantics(liveRegion: true,
    child: Text(text, style: TextStyle(color: Theme.of(context).colorScheme.error)));
}

/// One part of a screen that could not load, with its own retry, so the rest stays usable.
class PartProblem extends StatelessWidget {
  const PartProblem({super.key, required this.text, required this.error, required this.onRetry});

  final String text;
  final Object error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => ActionRow(
    title: ProblemText(text),
    subtitle: Text(friendlyError(error)),
    actions: [TextButton(onPressed: onRetry, child: const Text('Try again'))]);
}

/// A row with buttons at its end. With large text there is no room beside the words, so they go underneath.
class ActionRow extends StatelessWidget {
  const ActionRow({super.key, required this.title, this.subtitle, this.leading, this.onTap, this.actions = const [],
    this.below = false});

  final Widget title;
  final Widget? subtitle;
  final Widget? leading;
  final VoidCallback? onTap;
  final List<Widget> actions;

  /// Always put the actions underneath (two or more buttons).
  final bool below;

  @override
  Widget build(BuildContext context) {
    final under = below || MediaQuery.textScalerOf(context).scale(10) > 13;
    if (!under || actions.isEmpty) {
      return ListTile(title: title, subtitle: subtitle, leading: leading, onTap: onTap,
        trailing: actions.isEmpty ? null : Row(mainAxisSize: MainAxisSize.min, children: actions));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ListTile(title: title, subtitle: subtitle, leading: leading, onTap: onTap),
      Padding(padding: EdgeInsetsDirectional.fromSTEB(leading == null ? 16 : 56, 0, 16, 8),
        child: Wrap(spacing: 8, runSpacing: 4, children: actions)),
    ]);
  }
}

/// Asks before [run], shows it working, and keeps the question open with a plain reason when it fails.
/// True once [run] finished. [problem] words the failure (default [friendlyError]).
Future<bool> confirmAndRun(BuildContext context, {required String title, String? body, required String action,
    String cancel = 'Cancel', bool danger = false, required Future<void> Function() run,
    String Function(Object e)? problem}) async =>
  await showDialog<bool>(context: context, builder: (_) => _ConfirmAndRun(title: title, body: body, action: action,
    cancel: cancel, danger: danger, run: run, problem: problem ?? friendlyError)) ?? false;

class _ConfirmAndRun extends StatefulWidget {
  const _ConfirmAndRun({required this.title, this.body, required this.action, required this.cancel,
    required this.danger, required this.run, required this.problem});

  final String title;
  final String? body;
  final String action;
  final String cancel;
  final bool danger;
  final Future<void> Function() run;
  final String Function(Object e) problem;

  @override
  State<_ConfirmAndRun> createState() => _ConfirmAndRunState();
}

class _ConfirmAndRunState extends State<_ConfirmAndRun> {
  bool _busy = false;
  String? _problem;

  Future<void> _run() async {
    setState(() { _busy = true; _problem = null; });
    try {
      await widget.run();
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = widget.problem(e); });
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return PopScope(canPop: !_busy, child: AlertDialog(
      title: Text(widget.title),
      content: widget.body == null && _problem == null ? null : SingleChildScrollView(child: Column(
        mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (widget.body != null) Text(widget.body!),
          if (_problem != null) Padding(padding: const EdgeInsets.only(top: 12), child: ProblemText(_problem!)),
        ])),
      actions: [
        TextButton(onPressed: _busy ? null : () => Navigator.pop(context, false), child: Text(widget.cancel)),
        FilledButton(key: const Key('confirm-run'), onPressed: _busy ? null : _run,
          style: widget.danger ? FilledButton.styleFrom(backgroundColor: colors.error,
            foregroundColor: colors.onError) : null,
          child: Text(_busy ? 'Working…' : widget.action)),
      ]));
  }
}

/// "3 days ago", in words a screen reader can say.
String agoWords(DateTime? t, {DateTime? now}) {
  if (t == null) return 'unknown';
  final d = (now ?? DateTime.now()).difference(t.toLocal());
  String n(int v, String unit) => '$v $unit${v == 1 ? '' : 's'} ago';
  if (d.inMinutes < 1) return 'just now';
  if (d.inHours < 1) return n(d.inMinutes, 'minute');
  if (d.inDays < 1) return n(d.inHours, 'hour');
  if (d.inDays < 60) return n(d.inDays, 'day');
  if (d.inDays < 730) return n(d.inDays ~/ 30, 'month');
  return n(d.inDays ~/ 365, 'year');
}

/// 2026-12-23, in the phone's own time zone.
String dayText(DateTime? d) {
  if (d == null) return '';
  final l = d.toLocal();
  return '${l.year}-${l.month.toString().padLeft(2, '0')}-${l.day.toString().padLeft(2, '0')}';
}

/// A tappable name or tag inside running content, with the 48 dp a finger needs around it. Plain when [onTap] is null.
class SmallTap extends StatelessWidget {
  const SmallTap({super.key, required this.child, this.onTap});

  final Widget child;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => onTap == null ? child : Semantics(button: true, child: InkWell(onTap: onTap,
    child: ConstrainedBox(constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
      child: Align(alignment: AlignmentDirectional.centerStart, widthFactor: 1, heightFactor: 1, child: child))));
}

/// Text to read and select, with room for the long press that selects it.
class ReadText extends StatelessWidget {
  const ReadText(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => ConstrainedBox(constraints: const BoxConstraints(minHeight: 48),
    child: LinkedText(text, selectable: true));
}

/// "Answer anonymously" above the buttons that send: the words are part of what is tapped and read out.
class AnonymousChoice extends StatelessWidget {
  const AnonymousChoice({super.key, required this.label, required this.value, required this.onChanged,
    required this.actions, this.note});

  final String label;
  final bool value;
  final ValueChanged<bool> onChanged;
  final List<Widget> actions;

  /// Said beside the buttons (how the post will go out).
  final String? note;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading, title: Text(label),
      value: value, onChanged: (v) => onChanged(v ?? false)),
    if (note case final note?) Padding(padding: const EdgeInsets.only(bottom: 4),
      child: Semantics(liveRegion: true, child: Text(note, key: const Key('anonymous-note')))),
    Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 4, children: actions),
  ]);
}

/// Words that fold away: a line to open, and what is behind it.
class MoreWords extends StatelessWidget {
  const MoreWords({super.key, required this.title, required this.text, this.child});

  final String title;
  final String text;
  final Widget? child;

  @override
  Widget build(BuildContext context) => Theme(data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
    child: ExpansionTile(tilePadding: EdgeInsets.zero, childrenPadding: const EdgeInsets.only(bottom: 8),
      expandedCrossAxisAlignment: CrossAxisAlignment.start, title: Text(title, style: Theme.of(context).textTheme.bodyMedium),
      children: [if (text.isNotEmpty) Text(text), ?child]));
}
