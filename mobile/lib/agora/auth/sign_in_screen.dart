import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../screens/contact_signed_out.dart';
import '../services.dart';
import '../widgets/agora_mark.dart';
import '../widgets/errors.dart';
import 'oidc_browser.dart' show SignInCancelled;
import '../theme.dart';

/// Shown when Keycloak mode has no saved session. One button opens the
/// system browser (authorization code + PKCE, `agora-mobile` client).
class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key, required this.onSignedIn});

  final VoidCallback onSignedIn;

  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  bool _busy = false;
  String? _error;

  Future<void> _signIn() async {
    setState(() { _busy = true; _error = null; });
    try {
      await AgoraScope.of(context).tokens.signIn();
      if (mounted) widget.onSignedIn();
    } on SignInCancelled {
      // They closed the browser: nothing to explain.
    } catch (e) {
      if (mounted) setState(() => _error = "Sign-in didn't finish. ${friendlyError(e)}");
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final links = AgoraScope.of(context).links;
    unawaited(links.restored); // an invite opened before the app was last closed
    return Scaffold(body: SafeArea(child: Center(child: SingleChildScrollView(
    padding: const EdgeInsets.all(32),
    child: Column(mainAxisSize: MainAxisSize.min, children: [
      const AgoraMark(size: 72),
      const SizedBox(height: 12),
      Text('Agora', style: Theme.of(context).textTheme.displaySmall),
      const SizedBox(height: 8),
      const Text('Find people to think with.', textAlign: TextAlign.center),
      ListenableBuilder(listenable: links, builder: (context, _) {
        final waiting = links.invite != null ? 'Your invite is ready. Sign in or create an account to use it.'
          : links.cutShort ? 'That invite link is not complete. Open it again from the e-mail, or enter the code after '
              'you sign in.'
          : links.group != null ? 'Sign in to open the group you were invited to.' : null;
        return waiting == null ? const SizedBox.shrink() : Padding(padding: const EdgeInsets.only(top: 24),
          child: Semantics(liveRegion: true, child: Text(waiting, key: const Key('link-waiting'),
            textAlign: TextAlign.center)));
      }),
      const SizedBox(height: 32),
      FilledButton.icon(
        onPressed: _busy ? null : _signIn,
        icon: const Icon(Icons.login),
        label: const Text('Sign in or create an account')),
      const SizedBox(height: 12),
      const Text('You sign in once on the Agora login page; chat and feed use the same account.',
        textAlign: TextAlign.center, style: TextStyle(fontSize: AgoraBrand.readingSize)),
      if (_error != null) Padding(padding: const EdgeInsets.only(top: 16),
        child: Text(_error!, textAlign: TextAlign.center,
          style: TextStyle(color: Theme.of(context).colorScheme.error))),
      const SizedBox(height: 16),
      TextButton(key: const Key('cannot-sign-in'), onPressed: () => Navigator.of(context).push(
        MaterialPageRoute<void>(builder: (_) => const SignedOutContactScreen())), child: const Text("Can't sign in?")),
    ])))));
  }
}
