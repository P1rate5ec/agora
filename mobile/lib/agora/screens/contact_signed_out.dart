import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';

/// "Can't sign in?" on the sign-in screen: one message to Agora's support, answered by e-mail
/// (`POST /v1/support/contact`; signed out, only getting into an account can be helped with here).
class SignedOutContactScreen extends StatefulWidget {
  const SignedOutContactScreen({super.key});

  @override
  State<SignedOutContactScreen> createState() => _SignedOutContactScreenState();
}

class _SignedOutContactScreenState extends State<SignedOutContactScreen> {
  final _email = TextEditingController(), _subject = TextEditingController(), _body = TextEditingController();
  Map<String, String> _wrong = const {};
  String? _problem;
  bool _busy = false, _sent = false;

  @override
  void dispose() {
    _email.dispose();
    _subject.dispose();
    _body.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final email = _email.text.trim(), subject = _subject.text.trim(), body = _body.text.trim();
    // Same limits as the server (support/router.py SignedOutIn), said in plain words first.
    final wrong = {
      if (!RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$').hasMatch(email)) 'email': 'Enter the e-mail address to reply to.',
      if (subject.length < 3) 'subject': 'Add a short subject.',
      if (body.length < 10) 'body': 'Tell us a little more, at least a sentence.',
    };
    setState(() { _wrong = wrong; _problem = null; });
    if (wrong.isNotEmpty) return;
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.care.contactSignedOut(email: email, subject: subject, body: body);
      if (mounted) setState(() => _sent = true);
    } catch (e) {
      // 401 here never means "your session has ended": there is none.
      final signIn = e is AgoraApiException && e.statusCode == 401;
      if (mounted) setState(() => _problem = signIn ? "This couldn't be sent. Try again later." : friendlyError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text("Can't sign in?")),
    body: SafeArea(child: _sent
      ? ListView(padding: const EdgeInsets.all(24), children: [
          Semantics(liveRegion: true, child: const Text(
            "Thanks. We've got your message and will reply by e-mail.", textAlign: TextAlign.center)),
          const SizedBox(height: 24),
          FilledButton(key: const Key('contact-done'), onPressed: () => Navigator.pop(context),
            child: const Text('Back to sign in')),
        ])
      : ListView(padding: const EdgeInsets.all(16), children: [
          const Text("You're signed out, so we can only help with getting into your account here. For anything else, "
            'sign in first and use Help and support in Settings.'),
          const SizedBox(height: 16),
          AutofillGroup(child: TextField(key: const Key('contact-email'), controller: _email, maxLength: 254,
            keyboardType: TextInputType.emailAddress, autocorrect: false, autofillHints: const [AutofillHints.email],
            textInputAction: TextInputAction.next,
            decoration: InputDecoration(labelText: 'E-mail we can reply to', counterText: '',
              helperText: 'Used only to answer this message.', errorText: _wrong['email']))),
          const SizedBox(height: 12),
          TextField(key: const Key('contact-subject'), controller: _subject, maxLength: 200,
            textInputAction: TextInputAction.next,
            decoration: InputDecoration(labelText: 'Subject', counterText: '',
              hintText: "For example: I lost my phone and can't sign in", errorText: _wrong['subject'])),
          const SizedBox(height: 12),
          TextField(key: const Key('contact-body'), controller: _body, maxLength: 5000, minLines: 5, maxLines: 10,
            decoration: InputDecoration(labelText: 'What happened?', alignLabelWithHint: true, helperMaxLines: 4,
              helperText: "Please don't include passwords or recovery codes. We will never ask for them.",
              errorText: _wrong['body'])),
          if (_problem case final p?) Padding(padding: const EdgeInsets.only(top: 12), child: ProblemText(p)),
          const SizedBox(height: 16),
          FilledButton(key: const Key('contact-send'), onPressed: _busy ? null : _send,
            child: Text(_busy ? 'Sending…' : 'Send')),
        ])));
}
