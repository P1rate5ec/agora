import 'package:material_ui/material_ui.dart';

import '../api/matching.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// "What you have in common" and "Recognised by co-authors" on the privacy screen, in the web's words. Each applies at
/// once, like the other switches; nothing while it loads and when the server does not offer the choice.
class OverlapSection extends StatelessWidget {
  const OverlapSection({super.key, this.optional = false});

  final bool optional;

  @override
  Widget build(BuildContext context) => _MatchingSwitch(optional: optional,
    id: 'overlap',
    title: 'What you have in common',
    label: 'Show suggested people what we have in common',
    hint: 'On: when we suggest you to someone, the card names the fields, methods and topics that you both list.',
    savedOn: 'Suggested people can see what you have in common.',
    savedOff: 'Saved. Match cards no longer name what you have in common.',
    help: const ['Off: the card only says that your research profiles are similar, unless you made those fields public.',
      "Only items from Agora's own list are named, never words you typed yourself, and nothing you keep for followers "
        'or just for you. Someone who adds an item to their own profile can find out that you list it too.'],
    load: (m) async { final r = await m.overlap(); return (enabled: r.enabled, on: r.shown); },
    save: (m, on) => m.setOverlap(on));
}

class RecognitionSection extends StatelessWidget {
  const RecognitionSection({super.key, this.optional = false});

  /// In onboarding: a failed read shows nothing (the setting is always in Privacy).
  final bool optional;

  @override
  Widget build(BuildContext context) => _MatchingSwitch(optional: optional,
    id: 'recognition',
    title: 'Recognised by co-authors',
    label: 'Let my co-authors recognise me',
    hint: 'On: a match card may say that you share a co-author, and people you have published '
      'with can find you under "People you already publish with".',
    savedOn: 'Your co-authors can recognise you again.',
    savedOff: 'Saved. Suggestions no longer link you to your co-authors.',
    help: const ['Off: suggestions never say either of these about you, in both directions. Your co-author list '
        'is erased from matching, and your own suggestions stop using co-authors too.',
      'What stays: your papers still shape whose work looks similar to yours, so someone who knows '
        'them well may guess. Conflict of interest checks, such as for peer review, still look at co-authors.'],
    load: (m) async { final r = await m.recognition(); return (enabled: r.enabled, on: r.recognised); },
    save: (m, on) => m.setRecognition(on));
}

typedef _Choice = ({bool enabled, bool on});

class _MatchingSwitch extends StatefulWidget {
  const _MatchingSwitch({required this.optional, required this.id, required this.title, required this.label,
    required this.hint, required this.savedOn, required this.savedOff, required this.help, required this.load,
    required this.save});

  final bool optional;
  final String id, title, label, hint, savedOn, savedOff;
  final List<String> help;
  final Future<_Choice> Function(MatchingClient) load;
  final Future<void> Function(MatchingClient, bool) save;

  @override
  State<_MatchingSwitch> createState() => _MatchingSwitchState();
}

class _MatchingSwitchState extends State<_MatchingSwitch> {
  _Choice? _now;
  Object? _error;
  String? _problem;
  bool _busy = false;
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _load();
  }

  Future<void> _load() async {
    setState(() => _error = null);
    try {
      final r = await widget.load(AgoraScope.of(context).agora.matching);
      if (mounted) setState(() => _now = r);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _set(bool on) async {
    final before = _now;
    setState(() { _busy = true; _problem = null; _now = (enabled: true, on: on); });
    try {
      await widget.save(AgoraScope.of(context).agora.matching, on);
      if (mounted) showAgoraSnack(context, on ? widget.savedOn : widget.savedOff);
    } catch (e) {
      if (mounted) {
        setState(() {
          _now = before;
          _problem = 'Could not change this. Your earlier choice still applies. ${friendlyError(e)}';
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final now = _now;
    if ((_error == null || widget.optional) && !(now?.enabled ?? false)) return const SizedBox.shrink();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SectionTitle(widget.title),
      if (_error != null) PartProblem(text: 'This setting could not be loaded.', error: _error!, onRetry: _load)
      else ...[
        SwitchListTile(key: Key('privacy-${widget.id}'), value: now!.on,
          title: Text(widget.label), subtitle: Text(widget.hint), onChanged: _busy ? null : _set),
        if (_problem != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: ProblemText(_problem!)),
        for (final h in widget.help) HelpText(h),
      ],
    ]);
  }
}
