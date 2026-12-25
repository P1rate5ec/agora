import 'package:material_ui/material_ui.dart';

import '../api/questions.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'questions_widgets.dart';
import '../theme.dart';

/// Addresses the server refuses (kept in step with the questions module's `RESERVED`).
const reservedCommunitySlugs = {'agora', 'admin', 'admins', 'staff', 'mod', 'mods', 'moderator',
  'moderators', 'official', 'help', 'support', 'security', 'all', 'home', 'popular', 'new', 'everyone',
  'system', 'null', 'undefined'};

/// Letters and digits of any script with hyphens between them; a vowel sign never comes first.
final _slugPattern = RegExp(r'^[\p{L}\p{Nd}](?:[\p{L}\p{M}\p{Nd}-]*[\p{L}\p{M}\p{Nd}])?$', unicode: true);
final _cjkOnly = RegExp(r'^[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3]+$', unicode: true);

/// Why an address is not allowed, or null when it is: 3-40 lower-case letters or digits of any script with single
/// hyphens, 2 being enough in Chinese, Japanese and Korean. The server has the last word (questions/scripts.py).
String? communitySlugError(String raw) {
  final s = raw.trim();
  if (s.isEmpty) return 'Choose an address';
  final short = _cjkOnly.hasMatch(s) ? 2 : 3;
  if (s.runes.length < short || s.runes.length > 40 || s != s.toLowerCase() || s.contains('--')
      || !_slugPattern.hasMatch(s)) {
    return '3 to 40 lower-case letters, digits or single hyphens';
  }
  if (reservedCommunitySlugs.contains(s)) return 'That address is reserved';
  return null;
}

String? communityNameError(String raw) {
  final n = raw.trim();
  if (n.length < 3) return 'At least 3 characters';
  if (n.length > 80) return 'At most 80 characters';
  return null;
}

/// "Request a community": a form, plus the member's requests still in review (or turned down, with
/// staff's note). Agora staff review every community before it goes live.
class RequestCommunityScreen extends StatefulWidget {
  const RequestCommunityScreen({super.key});

  static const maxFields = 3;

  @override
  State<RequestCommunityScreen> createState() => _RequestCommunityScreenState();
}

class _RequestCommunityScreenState extends State<RequestCommunityScreen> {
  final _slug = TextEditingController();
  final _name = TextEditingController();
  final _description = TextEditingController();
  final _rules = TextEditingController();
  final _fieldInput = TextEditingController();
  final List<String> _fields = [];
  List<QuestionField> _suggested = const [];
  List<QuestionCommunity> _requests = const [];
  bool _tried = false;
  bool _sending = false;
  bool _started = false;

  QuestionsClient get _api => AgoraScope.of(context).agora.questions;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _load();
  }

  @override
  void dispose() {
    for (final c in [_slug, _name, _description, _rules, _fieldInput]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final c = await _api.communities();
      if (mounted) setState(() { _requests = c.requests; _suggested = c.fields; });
    } catch (_) {
      // The form works without the list.
    }
  }

  void _addField(String raw) {
    final f = raw.trim();
    _fieldInput.clear();
    if (f.isEmpty || f.length > 60 || _fields.length >= RequestCommunityScreen.maxFields) return;
    if (_fields.any((x) => x.toLowerCase() == f.toLowerCase())) return;
    setState(() => _fields.add(f));
  }

  Future<void> _submit() async {
    setState(() => _tried = true);
    if (communitySlugError(_slug.text) != null || communityNameError(_name.text) != null || _sending) return;
    setState(() => _sending = true);
    try {
      await _api.requestCommunity(slug: _slug.text.trim(), name: _name.text.trim(),
        description: _description.text.trim(), rules: _rules.text.trim(), fields: _fields);
      if (!mounted) return;
      showAgoraSnack(context, 'Sent. Agora staff will review a/${_slug.text.trim()}.');
      for (final c in [_slug, _name, _description, _rules]) {
        c.clear();
      }
      setState(() { _fields.clear(); _tried = false; });
      await _load();
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Widget _request(QuestionCommunity c) {
    final status = switch (c.status) {
      'pending' => 'Waiting for review',
      'rejected' => 'Not approved',
      'suspended' => 'Suspended',
      _ => c.status,
    };
    final note = c.reviewNote?.trim() ?? '';
    return ListTile(key: Key('community-request-${c.slug}'), contentPadding: EdgeInsets.zero,
      title: Text('${c.label} · ${c.name}'),
      subtitle: Text(note.isEmpty ? status : '$status: $note'));
  }

  @override
  Widget build(BuildContext context) {
    final muted = TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant, fontSize: AgoraBrand.readingSize);
    final slugErr = _tried ? communitySlugError(_slug.text) : null;
    final nameErr = _tried ? communityNameError(_name.text) : null;
    final suggestions = [for (final f in _suggested)
      if (!_fields.any((x) => x.toLowerCase() == f.name.toLowerCase())) f];
    return Scaffold(
      appBar: AppBar(title: const Text('Request a community'), actions: [
        TextButton(key: const Key('community-request-submit'), onPressed: _sending ? null : _submit,
          child: const Text('Send')),
      ]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Text('Agora staff review every community before it goes live. Until then only you can see '
          'your request. You become its owner and can add admins once it is approved.', style: muted),
        const SizedBox(height: 12),
        TextField(key: const Key('community-slug'), controller: _slug, maxLength: 40,
          autocorrect: false, onChanged: (_) => setState(() {}),
          decoration: InputDecoration(labelText: 'Address', prefixText: 'a/', errorText: slugErr,
            helperText: 'Lower-case letters, digits and single hyphens')),
        TextField(key: const Key('community-name'), controller: _name, maxLength: 80,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(labelText: 'Name', errorText: nameErr)),
        TextField(key: const Key('community-description'), controller: _description, maxLength: 500,
          minLines: 2, maxLines: 5, decoration: const InputDecoration(labelText: 'What it is about')),
        TextField(key: const Key('community-rules'), controller: _rules, maxLength: 5000,
          minLines: 3, maxLines: 10, decoration: const InputDecoration(labelText: 'Rules (optional)',
            hintText: 'One rule per line')),
        Text('Fields (up to ${RequestCommunityScreen.maxFields})', style: muted),
        Wrap(spacing: 6, runSpacing: 4, children: [
          for (final f in _fields) InputChip(label: Text(f),
            onDeleted: () => setState(() => _fields.remove(f))),
          if (_fields.length < RequestCommunityScreen.maxFields)
            for (final f in suggestions.take(8)) ActionChip(label: Text(f.name),
              onPressed: () => _addField(f.name)),
        ]),
        if (_fields.length < RequestCommunityScreen.maxFields) TextField(key: const Key('community-field'),
          controller: _fieldInput, maxLength: 60, onSubmitted: _addField,
          decoration: const InputDecoration(hintText: 'Add a field, then press enter')),
        if (_requests.isNotEmpty) ...[
          const Divider(height: 32),
          const Text('Your requests', style: TextStyle(fontWeight: FontWeight.w600)),
          for (final c in _requests) _request(c),
        ],
      ]));
  }
}
