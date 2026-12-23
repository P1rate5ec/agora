import 'package:material_ui/material_ui.dart';

import '../api/matching.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// "Recognised by co-authors" on the privacy screen, in the web's words. Applies at once, like the other switches.
/// Nothing while it loads and when the server does not offer the choice.
class RecognitionSection extends StatefulWidget {
  const RecognitionSection({super.key, this.optional = false});

  /// In onboarding: a failed read shows nothing (the setting is always in Privacy).
  final bool optional;

  @override
  State<RecognitionSection> createState() => _RecognitionSectionState();
}

class _RecognitionSectionState extends State<RecognitionSection> {
  CoauthorRecognition? _now;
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
      final r = await AgoraScope.of(context).agora.matching.recognition();
      if (mounted) setState(() => _now = r);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _set(bool on) async {
    final before = _now;
    setState(() { _busy = true; _problem = null; _now = CoauthorRecognition(enabled: true, recognised: on); });
    try {
      await AgoraScope.of(context).agora.matching.setRecognition(on);
      if (mounted) {
        showAgoraSnack(context, on ? 'Your co-authors can recognise you again.'
          : 'Saved. Suggestions no longer link you to your co-authors.');
      }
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
      const SectionTitle('Recognised by co-authors'),
      if (_error != null) PartProblem(text: 'This setting could not be loaded.', error: _error!, onRetry: _load)
      else ...[
        SwitchListTile(key: const Key('privacy-recognition'), value: now!.recognised,
          title: const Text('Let my co-authors recognise me'),
          subtitle: const Text('On: a match card may say that you share a co-author, and people you have published '
            'with can find you under "People you already publish with".'),
          onChanged: _busy ? null : _set),
        if (_problem != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: ProblemText(_problem!)),
        const HelpText('Off: suggestions never say either of these about you, in both directions. Your co-author list '
          'is erased from matching, and your own suggestions stop using co-authors too.'),
        const HelpText('What stays: your papers still shape whose work looks similar to yours, so someone who knows '
          'them well may guess. Conflict of interest checks, such as for peer review, still look at co-authors.'),
      ],
    ]);
  }
}
