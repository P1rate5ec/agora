/// Small pieces of the secure-messages screens (web: components/securemsg/bits.tsx).
library;

import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart' show AgoraApiException;
import '../../theme.dart' show AgoraColors;
import '../../widgets/agora_glyph.dart';
import '../../widgets/parts.dart';
import '../base.dart' show SecureError;
import '../client.dart';
import '../errors.dart';
import '../kdf.dart';
import '../safety.dart' show groupedFingerprint;

export '../../widgets/parts.dart' show ActionRow, HelpText, ProblemText, SectionTitle, agoWords, confirmAndRun, dayText;

Color warnColor(BuildContext c) => Theme.of(c).extension<AgoraColors>()?.warning ?? Theme.of(c).colorScheme.error;
Color okColor(BuildContext c) => Theme.of(c).extension<AgoraColors>()?.green ?? Theme.of(c).colorScheme.primary;

String count(int n, String one, [String? many]) => '$n ${n == 1 ? one : many ?? '${one}s'}';

/// "14:05", in the phone's own time zone and the member's 12 or 24 hour setting.
String clockText(BuildContext c, int ms) =>
  TimeOfDay.fromDateTime(DateTime.fromMillisecondsSinceEpoch(ms)).format(c);
String dayOf(int ms) => dayText(DateTime.fromMillisecondsSinceEpoch(ms));

/// One action at a time, with its problem in plain words.
mixin SecureWork<T extends StatefulWidget> on State<T> {
  bool busy = false;
  SecureError? problem;

  /// True when [run] finished. A request to sign in again passes through (auth/reauth.dart).
  Future<bool> work(Future<void> Function() run) async {
    if (busy) return false;
    setState(() { busy = true; problem = null; });
    try {
      await run();
      return true;
    } on Object catch (e) {
      if (e is AgoraApiException && e.code == 'reauth_required') rethrow;
      if (mounted) setState(() => problem = toSecureError(e));
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }
}

/// Asks first; a failure shows in the same question.
Future<bool> askThen(BuildContext context, {required String title, String? body, required String action, bool danger = false,
    required Future<void> Function() run}) =>
  confirmAndRun(context, title: title, body: body, action: action, danger: danger, run: run, problem: secureProblem);

/// Covers what is under it while Agora is not in front, so the app switcher's picture shows no message.
class PrivacyCover extends StatefulWidget {
  const PrivacyCover({super.key, required this.child});

  final Widget child;

  @override
  State<PrivacyCover> createState() => _PrivacyCoverState();
}

class _PrivacyCoverState extends State<PrivacyCover> with WidgetsBindingObserver {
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
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final cover = state != AppLifecycleState.resumed;
    if (cover != _covered) setState(() => _covered = cover);
  }

  @override
  Widget build(BuildContext context) => Stack(fit: StackFit.expand, children: [
    widget.child,
    if (_covered) ColoredBox(key: const Key('secure-cover'), color: Theme.of(context).scaffoldBackgroundColor,
      child: const Center(child: AgoraGlyph('key', size: 48))),
  ]);
}

/// A screen about one open device. It rebuilds with it, is covered in the app switcher, and shows nothing once the
/// device is closed or erased.
class SecurePage extends StatelessWidget {
  const SecurePage({super.key, required this.device, required this.title, required this.body, this.actions, this.fab});

  final SecureDevice device;
  final WidgetBuilder title, body;
  final List<Widget>? actions;
  final Widget? fab;

  @override
  Widget build(BuildContext context) => PrivacyCover(child: ListenableBuilder(listenable: device, builder: (context, _) =>
    device.isGone ? Scaffold(appBar: AppBar(title: const Text('Secure messages')),
        body: const Center(child: Padding(padding: EdgeInsets.all(24),
          child: Text('Secure messages are closed on this phone. Go back and open them again.', textAlign: TextAlign.center))))
      : Scaffold(appBar: AppBar(title: title(context), actions: actions), floatingActionButton: fab,
          body: SafeArea(top: false, child: body(context)))));
}

Future<T?> openPage<T>(BuildContext context, Widget page) =>
  Navigator.of(context).push<T>(MaterialPageRoute<T>(builder: (_) => page));

/// A short page of text and controls: all of it is there at once, so nothing typed is lost by scrolling.
class PageColumn extends StatelessWidget {
  const PageColumn({super.key, required this.children, this.padding = const EdgeInsets.all(16)});

  final List<Widget> children;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(padding: padding,
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children));
}

/// Something to look at first. [strong] for what could be an attack.
class NoticeBox extends StatelessWidget {
  const NoticeBox({super.key, required this.title, this.glyph = 'caution', this.strong = false, this.children = const []});

  final String title, glyph;
  final bool strong;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final color = strong ? Theme.of(context).colorScheme.error : warnColor(context);
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 8, 12, 4), padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(border: Border.all(color: color, width: strong ? 2 : 1), borderRadius: BorderRadius.circular(12)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          ExcludeSemantics(child: AgoraGlyph(glyph, color: color, size: 22)),
          const SizedBox(width: 8),
          Expanded(child: Semantics(header: true, liveRegion: true,
            child: Text(title, style: Theme.of(context).textTheme.titleSmall))),
        ]),
        ...children,
      ]));
  }
}

/// Buttons that wrap instead of running off a narrow screen.
class Buttons extends StatelessWidget {
  const Buttons(this.children, {super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: children);
}

/// A key fingerprint in groups of four, to compare by eye.
class FingerprintText extends StatelessWidget {
  const FingerprintText(this.fpr, {super.key, this.label = 'Fingerprint'});

  final String fpr, label;

  @override
  Widget build(BuildContext context) => Semantics(label: '$label: ${groupedFingerprint(fpr)}', excludeSemantics: true,
    child: Text(groupedFingerprint(fpr), style: const TextStyle(fontFamily: 'monospace', fontFamilyFallback: ['Menlo', 'Courier'])));
}

/// Sixty digits in twelve groups of five.
class SafetyNumber extends StatelessWidget {
  const SafetyNumber(this.value, {super.key});

  final String value;

  @override
  Widget build(BuildContext context) => Semantics(label: 'Safety number: $value', excludeSemantics: true,
    child: Wrap(spacing: 14, runSpacing: 6, children: [for (final g in value.split(' ')) Text(g, style: Theme.of(context).textTheme.titleMedium
      ?.copyWith(fontFamily: 'monospace', fontFamilyFallback: const ['Menlo', 'Courier'], letterSpacing: 1))]));
}

const compareText = 'Open this conversation on both sides and read the digits to each other, in person or on a call where you know '
  'the voice. Do not send them in a chat: whoever could change the keys could change that too.';

/// A new passphrase, typed twice, with a strength guide and "make one for me".
class NewPassphrase extends ChangeNotifier {
  final first = TextEditingController(), again = TextEditingController();

  String get value => first.text;

  /// What is wrong with it, or null.
  String? get problem => value.length < minPassphrase ? 'Use a passphrase of at least $minPassphrase characters.'
    : strengthOf(value) == Strength.weak ? 'This passphrase is easy to guess. Add more words.'
    : value != again.text ? 'The passphrases do not match.' : null;

  void set(String v) {
    first.text = v;
    again.text = v;
  }

  @override
  void dispose() {
    first.dispose();
    again.dispose();
    super.dispose();
  }
}

const _strength = {Strength.short: 'At least $minPassphrase characters', Strength.weak: 'Easy to guess: add more words',
  Strength.fair: 'Fair: one or two more words make it strong', Strength.strong: 'Strong'};

class PassphraseFields extends StatefulWidget {
  const PassphraseFields({super.key, required this.pass, required this.label});

  final NewPassphrase pass;
  final String label;

  @override
  State<PassphraseFields> createState() => _PassphraseFieldsState();
}

class _PassphraseFieldsState extends State<PassphraseFields> {
  bool _show = false;

  @override
  Widget build(BuildContext context) {
    final p = widget.pass;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 12, children: [
      SecretField(key: const Key('pass-1'), controller: p.first, label: widget.label, show: _show, onChanged: () => setState(() {}),
        help: p.value.isEmpty ? 'Several unrelated words work well. Do not reuse your Agora password.' : _strength[strengthOf(p.value)]),
      SecretField(key: const Key('pass-2'), controller: p.again, label: 'Passphrase again', show: _show),
      Buttons([
        TextButton(onPressed: () => setState(() {
          p.set(suggestPassphrase());
          _show = true;
        }), child: const Text('Make one for me')),
        TextButton(onPressed: () => setState(() => _show = !_show), child: Text(_show ? 'Hide' : 'Show')),
      ]),
      if (_show && p.value.isNotEmpty) const Text('Write it down or keep it in a password manager now. Nobody can recover it for you.'),
    ]);
  }
}

/// A passphrase field: the keyboard does not learn from it.
class SecretField extends StatelessWidget {
  const SecretField({super.key, required this.controller, required this.label, this.show = false, this.help, this.onChanged});

  final TextEditingController controller;
  final String label;
  final bool show;
  final String? help;
  final VoidCallback? onChanged;

  @override
  Widget build(BuildContext context) => TextField(controller: controller, obscureText: !show, autocorrect: false,
    enableSuggestions: false, enableIMEPersonalizedLearning: false, onChanged: (_) => onChanged?.call(),
    decoration: InputDecoration(labelText: label, helperText: help, helperMaxLines: 3));
}
