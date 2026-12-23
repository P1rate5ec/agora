import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/admission.dart';
import '../api/agora_models.dart' show TermsState;
import '../screens/support.dart' show agoraWebUrl, webPage;
import '../services.dart';
import 'errors.dart';
import 'parts.dart';

/// Asks a member, once per version, to accept the Terms and the Privacy policy (also members from before this was
/// recorded), in the web's words (web/src/components/TermsNotice.tsx). It blocks nothing: every screen, the data
/// export, account deletion and support stay usable, and "Not now" hides it until the app starts again.
class TermsNotice extends StatefulWidget {
  const TermsNotice({super.key, required this.terms, required this.onAccepted, required this.onLater,
    this.webBase = agoraWebUrl});

  final TermsState terms;
  final VoidCallback onAccepted;
  final VoidCallback onLater;
  final String webBase;

  /// Without a website in this build the pages cannot be read here, and nobody is asked to accept what they cannot
  /// read.
  static bool canShow(TermsState terms, {String webBase = agoraWebUrl}) =>
    terms.asks && webPage('/terms', base: webBase) != null;

  @override
  State<TermsNotice> createState() => _TermsNoticeState();
}

class _TermsNoticeState extends State<TermsNotice> {
  late TermsState _terms = widget.terms;
  bool _busy = false;
  String? _problem;

  Future<void> _accept() async {
    setState(() { _busy = true; _problem = null; });
    final api = AdmissionClient(AgoraScope.of(context).agora.http);
    try {
      await api.acceptTerms(_terms.version!);
      if (mounted) widget.onAccepted();
      return;
    } catch (e) {
      var terms = _terms;
      if (doorRefusal(e) == DoorRefusal.termsChanged) {
        // A newer version since the app started: what is accepted next is that one.
        try {
          terms = (await api.status()).terms;
        } catch (_) {
          // The next try answers the same.
        }
      }
      if (mounted) setState(() { _busy = false; _terms = terms; _problem = friendlyError(e); });
    }
  }

  Future<void> _open(String path) async {
    final url = webPage(path, base: widget.webBase)!;
    var ok = false;
    try {
      ok = await launchUrl(url, mode: LaunchMode.externalApplication);
    } catch (_) {
      // Said below.
    }
    if (!ok && mounted) setState(() => _problem = 'Could not open $url. You can open it in your browser.');
  }

  @override
  Widget build(BuildContext context) => Semantics(container: true, explicitChildNodes: true,
    label: 'Terms and Privacy policy', child: Material(color: Theme.of(context).colorScheme.surfaceContainerHighest,
      child: Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 4), child: Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(_terms.acceptedBefore ? 'There is a new version of the Terms and the Privacy policy to read and accept.'
            : 'Please read and accept the Terms and the Privacy policy.'),
          if (_problem != null) Padding(padding: const EdgeInsets.only(top: 8), child: ProblemText(_problem!)),
          Wrap(spacing: 8, children: [
            TextButton(key: const Key('terms-read'), onPressed: () => _open('/terms'), child: const Text('Terms')),
            TextButton(key: const Key('privacy-read'), onPressed: () => _open('/privacy'),
              child: const Text('Privacy policy')),
            FilledButton(key: const Key('terms-accept'), onPressed: _busy ? null : _accept,
              child: Text(_busy ? 'Saving' : 'I accept')),
            TextButton(key: const Key('terms-later'), onPressed: _busy ? null : widget.onLater,
              child: const Text('Not now')),
          ]),
        ]))));
}
