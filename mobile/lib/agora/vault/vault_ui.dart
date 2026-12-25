import 'package:material_ui/material_ui.dart';

import '../widgets/parts.dart';
import 'vault_problem.dart';

/// What the vault promises, in the words every client uses until an outside review is done.
const vaultPromise = 'Encrypted on your device; not independently reviewed yet. '
  'Agora stores your vault locked and cannot bring back a lost key. This relies on this app being genuine.';

/// "2026-12-23 14:05", in the phone's own time zone.
String whenText(DateTime? t) {
  if (t == null) return 'an unknown time';
  final l = t.toLocal();
  return '${dayText(t)} ${l.hour.toString().padLeft(2, '0')}:${l.minute.toString().padLeft(2, '0')}';
}

/// Runs one action at a time and keeps what went wrong, or what was done, for [feedback].
mixin VaultAction<T extends StatefulWidget> on State<T> {
  bool busy = false;
  String? problem;
  String? note;

  /// [action] may return a line that says what was done.
  Future<void> act(Future<String?> Function() action) async {
    if (busy) return;
    setState(() { busy = true; problem = null; note = null; });
    String? done, wrong;
    try {
      done = await action();
    } on Object catch (e) {
      wrong = vaultProblemText(e);
    }
    if (mounted) setState(() { busy = false; note = done; problem = wrong; });
  }

  List<Widget> get feedback => [
    if (problem != null) VaultNote(problem!, kind: VaultNoteKind.problem),
    if (note != null) VaultNote(note!),
  ];
}

enum VaultNoteKind { info, warning, problem }

/// A framed message; screen readers announce it when it appears.
class VaultNote extends StatelessWidget {
  const VaultNote(this.text, {super.key, this.title, this.kind = VaultNoteKind.info, this.actions = const []});

  final String text;
  final String? title;
  final VaultNoteKind kind;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final color = kind == VaultNoteKind.problem ? colors.error : colors.primary;
    return Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: Semantics(container: true, liveRegion: true,
      child: DecoratedBox(
        decoration: BoxDecoration(borderRadius: BorderRadius.circular(12),
          border: Border.all(color: kind == VaultNoteKind.info ? colors.outlineVariant : color)),
        child: Padding(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (title != null) Padding(padding: const EdgeInsets.only(bottom: 4), child: Text(title!,
            style: theme.textTheme.titleSmall?.copyWith(color: kind == VaultNoteKind.problem ? color : null))),
          Text(text, style: title == null && kind == VaultNoteKind.problem ? TextStyle(color: color) : null),
          if (actions.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8),
            child: Wrap(spacing: 8, runSpacing: 4, children: actions)),
        ])))));
  }
}

/// A field for a passphrase, hidden unless the member looks.
class PassphraseField extends StatefulWidget {
  const PassphraseField({super.key, required this.controller, required this.label, this.help});

  final TextEditingController controller;
  final String label;
  final String? help;

  @override
  State<PassphraseField> createState() => _PassphraseFieldState();
}

class _PassphraseFieldState extends State<PassphraseField> {
  bool _hidden = true;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: TextField(
    controller: widget.controller, obscureText: _hidden, autocorrect: false, enableSuggestions: false,
    decoration: InputDecoration(labelText: widget.label, helperText: widget.help, helperMaxLines: 4,
      suffixIcon: IconButton(tooltip: _hidden ? 'Show passphrase' : 'Hide passphrase',
        icon: Icon(_hidden ? Icons.visibility_outlined : Icons.visibility_off_outlined),
        onPressed: () => setState(() => _hidden = !_hidden)))));
}

/// The main button of a form, with its working state.
class VaultButton extends StatelessWidget {
  const VaultButton(this.label, {super.key, required this.busy, required this.onPressed, this.working = 'Working…',
    this.primary = true});

  final String label;
  final String working;
  final bool busy;
  final bool primary;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final press = busy ? null : onPressed;
    final child = Text(busy ? working : label, textAlign: TextAlign.center);
    return Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: Align(
      alignment: AlignmentDirectional.centerStart,
      child: primary ? FilledButton(onPressed: press, child: child) : OutlinedButton(onPressed: press, child: child)));
  }
}

/// Numbers and keys to compare or copy down: larger, in groups, read out whole.
class VaultCode extends StatelessWidget {
  const VaultCode(this.text, {super.key, required this.label});

  final String text;

  /// What a screen reader calls it.
  final String label;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 8), child: Semantics(
    label: '$label: $text', excludeSemantics: true,
    child: Text(text, style: Theme.of(context).textTheme.titleMedium?.copyWith(fontFamily: 'JetBrains Mono'))));
}

/// Hides [child] while the app is not in front: the picture in the list of recent apps must not show it. What is typed in
/// it, and the keyboard, stay.
class VaultCover extends StatefulWidget {
  const VaultCover({super.key, required this.child});

  final Widget child;

  @override
  State<VaultCover> createState() => _VaultCoverState();
}

class _VaultCoverState extends State<VaultCover> with WidgetsBindingObserver {
  bool _covered = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
    setState(() => _covered = state != AppLifecycleState.resumed);

  @override
  Widget build(BuildContext context) => Visibility(visible: !_covered, maintainState: true, maintainAnimation: true,
    maintainSize: true, maintainFocusability: true, child: widget.child);
}

/// Pushes [screen] and returns what it was closed with.
Future<T?> openVault<T>(BuildContext context, Widget screen) =>
  Navigator.of(context).push(MaterialPageRoute<T>(builder: (_) => screen));

/// Says [text] at once, in place of an older message still on screen.
void sayInVault(BuildContext context, String text) {
  final messenger = ScaffoldMessenger.maybeOf(context);
  messenger?.removeCurrentSnackBar();
  messenger?.showSnackBar(SnackBar(content: Text(text)));
}
