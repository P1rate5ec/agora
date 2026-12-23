import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/json_http.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// Share an update: the member's own post, on their own feed, about what a group is working on. The group's chat
/// is private, so the screen says to share only what the group is happy to make public.
class ShareUpdateScreen extends StatefulWidget {
  const ShareUpdateScreen({super.key, required this.group});

  final AgoraGroup group;

  @override
  State<ShareUpdateScreen> createState() => _ShareUpdateScreenState();
}

class _ShareUpdateScreenState extends State<ShareUpdateScreen> {
  final _text = TextEditingController();
  String _visibility = 'public';
  String? _problem;
  bool _busy = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  static String _words(Object e) {
    if (e is AgoraApiException) {
      if (e.message.contains('not allowed')) {
        return "This text can't be posted. Remove anything that breaks the community rules and try again.";
      }
      if (e.code != null && e.code!.contains('feed')) return 'Connect your feed on the Home tab first, then post.';
      if (e.statusCode == 403) return 'Only members of this group can share an update from it.';
    }
    return friendlyError(e);
  }

  Future<void> _post() async {
    final text = _text.text.trim();
    setState(() => _problem = text.isEmpty ? 'Write the update first.' : null);
    if (text.isEmpty) return;
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.groupAdmin.shareUpdate(widget.group.id, text, visibility: _visibility);
      if (!mounted) return;
      showAgoraSnack(context, 'Posted to your feed');
      Navigator.pop(context);
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = _words(e); });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Share an update'), actions: [
      TextButton(key: const Key('share-post'), onPressed: _busy ? null : _post,
        child: Text(_busy ? 'Posting…' : 'Post'))]),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 16), children: [
      HelpText('A post on your own feed, under your name, about what ${widget.group.name} is working on.'),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(key: const Key('share-text'),
        controller: _text, maxLength: 2000, minLines: 4, maxLines: 10,
        decoration: const InputDecoration(labelText: 'Update', helperMaxLines: 4,
          helperText: 'The group\'s chat is private: share only what the group is happy to make public.'))),
      const SectionTitle('Who can see it'),
      RadioGroup<String>(groupValue: _visibility, onChanged: (v) => setState(() => _visibility = v ?? _visibility),
        child: const Column(children: [
          RadioListTile<String>(value: 'public', title: Text('Everyone')),
          RadioListTile<String>(key: Key('share-unlisted'), value: 'unlisted', title: Text('Only with the link')),
        ])),
      if (_problem != null) Padding(padding: const EdgeInsets.all(16), child: ProblemText(_problem!)),
    ]));
}
