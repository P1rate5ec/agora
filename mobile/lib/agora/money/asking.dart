import 'package:material_ui/material_ui.dart';

import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'kit.dart' show Quiet;

/// Runs [run] once per tap: it waits, and says so when it fails.
class RunButton extends StatefulWidget {
  const RunButton({super.key, required this.label, required this.run, this.primary = false, this.semanticLabel});

  final String label;
  final Future<void> Function()? run;
  final bool primary;
  final String? semanticLabel;

  @override
  State<RunButton> createState() => _RunButtonState();
}

class _RunButtonState extends State<RunButton> {
  bool _busy = false;

  Future<void> _go() async {
    if (_busy) return; // A second tap can come before the button is drawn as busy.
    setState(() => _busy = true);
    try {
      await widget.run!();
    } catch (e) {
      if (mounted) showAgoraError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final child = Text(_busy ? 'Working…' : widget.label, semanticsLabel: _busy ? null : widget.semanticLabel);
    final tap = _busy || widget.run == null ? null : _go;
    return widget.primary ? FilledButton(onPressed: tap, child: child) : OutlinedButton(onPressed: tap, child: child);
  }
}

/// Asks before [run], with a form or sums inside. Only [yes] runs it; it waits for the answer and stays open with a plain
/// reason when it fails. True once [run] finished. [ready]: the form inside is complete.
Future<bool> askFirst(BuildContext context, {required String title, required String yes, bool danger = false,
    String no = 'Not now', required List<Widget> Function(BuildContext context, StateSetter set) body,
    bool Function()? ready, required Future<void> Function() run}) async =>
  await showDialog<bool>(context: context, builder: (_) => _AskFirst(title: title, yes: yes, no: no, danger: danger,
    body: body, ready: ready, run: run)) ?? false;

class _AskFirst extends StatefulWidget {
  const _AskFirst({required this.title, required this.yes, required this.no, required this.danger, required this.body,
    required this.ready, required this.run});

  final String title, yes, no;
  final bool danger;
  final List<Widget> Function(BuildContext, StateSetter) body;
  final bool Function()? ready;
  final Future<void> Function() run;

  @override
  State<_AskFirst> createState() => _AskFirstState();
}

class _AskFirstState extends State<_AskFirst> {
  bool _busy = false;
  String? _problem;

  Future<void> _go() async {
    if (_busy) return; // A second tap can come before the button is drawn as busy.
    setState(() { _busy = true; _problem = null; });
    try {
      await widget.run();
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = friendlyError(e); });
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return PopScope(canPop: !_busy, child: AlertDialog(
      scrollable: true,
      insetPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 24),
      title: Text(widget.title),
      content: SizedBox(width: 480, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min, children: [
          for (final c in widget.body(context, setState)) Padding(padding: const EdgeInsets.only(bottom: 12), child: c),
          if (_problem != null) ProblemText(_problem!),
        ])),
      actions: [
        TextButton(onPressed: _busy ? null : () => Navigator.pop(context, false), child: Text(widget.no)),
        FilledButton(key: const Key('ask-yes'), onPressed: _busy || !(widget.ready?.call() ?? true) ? null : _go,
          style: widget.danger
            ? FilledButton.styleFrom(backgroundColor: colors.error, foregroundColor: colors.onError) : null,
          child: Text(_busy ? 'Working…' : widget.yes)),
      ]));
  }
}

/// A text box for [askFirst] forms.
class WordsField extends StatelessWidget {
  const WordsField({super.key, required this.label, required this.onChanged, this.help, this.max = 2000, this.lines = 3,
    this.initial});

  final String label;
  final String? help;
  final int max;
  final int lines;
  final String? initial;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    TextFormField(initialValue: initial, minLines: lines, maxLines: lines + 5, maxLength: max, onChanged: onChanged,
      textCapitalization: TextCapitalization.sentences,
      decoration: InputDecoration(labelText: label, alignLabelWithHint: true)),
    if (help != null) Quiet(help!, top: 4),
  ]);
}
