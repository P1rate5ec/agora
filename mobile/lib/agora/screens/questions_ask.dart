import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/questions.dart';
import '../services.dart';
import 'questions_community.dart';
import 'questions_detail.dart';
import 'questions_widgets.dart';
import '../theme.dart';

/// Ask a question (or edit one with [editing]) in an optional community. While the title is
/// typed, similar questions (`GET /similar?title=`) are shown so the member can open one instead.
class AskQuestionScreen extends StatefulWidget {
  const AskQuestionScreen({super.key, this.editing, this.initialCommunity});

  /// Edit mode: title, body, fields and tags change; community, audience and anonymity are fixed.
  final QuestionFull? editing;

  /// Pre-selected community (asking from a community's list).
  final QuestionCommunity? initialCommunity;

  static const maxFields = 3;
  static const maxTags = 5;
  static const minTitle = 10;

  @override
  State<AskQuestionScreen> createState() => _AskQuestionScreenState();
}

class _AskQuestionScreenState extends State<AskQuestionScreen> {
  late final _title = TextEditingController(text: widget.editing?.brief.title ?? '');
  late final _body = TextEditingController(text: widget.editing?.body ?? '');
  final _fieldInput = TextEditingController();
  final _tagInput = TextEditingController();
  late final List<String> _fields = [...?widget.editing?.brief.fields];
  late QuestionCommunity? _community = widget.editing == null ? widget.initialCommunity : null;
  QuestionCommunity? _rules; // the picked community with its rules, once loaded
  late final List<String> _tags = [...?widget.editing?.brief.tags];
  String _audience = 'members';
  bool _anonymous = false;
  bool _sending = false;
  List<QuestionCommunity> _communities = const []; // joined or run, approved
  List<QuestionField> _profileFields = const [];
  List<SimilarQuestion> _similar = const [];
  Timer? _debounce;
  int _similarSeq = 0;
  bool _started = false;

  bool get _editing => widget.editing != null;
  QuestionsClient get _api => AgoraScope.of(context).agora.questions;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    if (_editing) return;
    _api.communities().then((c) {
      if (mounted) setState(() { _communities = c.askable; _profileFields = c.fields; });
    }, onError: (Object _) {
      // The chips are a convenience; fields can still be typed and the question asked without a community.
    });
    if (_community != null) _pickCommunity(_community);
  }

  void _pickCommunity(QuestionCommunity? c) {
    setState(() { _community = c; _rules = null; });
    if (c == null) return;
    _api.community(c.slug).then((full) {
      if (mounted && _community?.slug == full.slug) setState(() => _rules = full);
    }, onError: (Object _) {
      // Rules are shown when they load; asking still works.
    });
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _title.dispose();
    _body.dispose();
    _fieldInput.dispose();
    _tagInput.dispose();
    super.dispose();
  }

  void _titleChanged(String text) {
    setState(() {}); // Post button enablement
    if (_editing) return;
    _debounce?.cancel();
    final t = text.trim();
    if (t.length < 4) {
      setState(() => _similar = const []);
      return;
    }
    _debounce = Timer(const Duration(milliseconds: 400), () async {
      final seq = ++_similarSeq;
      try {
        final items = await _api.similar(t);
        if (mounted && seq == _similarSeq) setState(() => _similar = items);
      } catch (_) {
        // Similar questions are a hint only.
      }
    });
  }

  bool _hasField(String name) => _fields.any((f) => f.toLowerCase() == name.toLowerCase());

  void _toggleField(String name, bool on) {
    setState(() {
      if (!on) {
        _fields.removeWhere((f) => f.toLowerCase() == name.toLowerCase());
      } else if (!_hasField(name) && _fields.length < AskQuestionScreen.maxFields) {
        _fields.add(name);
      }
    });
  }

  void _addTag(String raw) {
    final t = raw.trim().replaceAll(RegExp(r'^#+'), '');
    _tagInput.clear();
    if (t.isEmpty || t.length > 32 || _tags.contains(t) || _tags.length >= AskQuestionScreen.maxTags) return;
    setState(() => _tags.add(t));
  }

  Future<void> _submit() async {
    final title = _title.text.trim();
    if (title.length < AskQuestionScreen.minTitle || _sending) return;
    setState(() => _sending = true);
    try {
      if (_editing) {
        final q = await _api.edit(widget.editing!.id, title: title, body: _body.text.trim(),
          fields: _fields, tags: _tags);
        if (mounted) Navigator.of(context).pop(q);
      } else {
        final q = await _api.ask(title: title, body: _body.text.trim(), fields: _fields, tags: _tags,
          audience: _audience, anonymous: _anonymous, community: _community?.slug);
        if (mounted) {
          await Navigator.of(context).pushReplacement(MaterialPageRoute<bool>(
            builder: (_) => QuestionDetailScreen(questionId: q.id)));
        }
      }
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Widget _similarBox(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.symmetric(vertical: 8),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Padding(padding: EdgeInsets.symmetric(horizontal: 16),
        child: Text('Similar questions', style: TextStyle(fontWeight: FontWeight.w600))),
      for (final s in _similar) ListTile(dense: true,
        title: Text(s.title),
        subtitle: Text('${s.answerCount} ${s.answerCount == 1 ? 'answer' : 'answers'}'
          '${s.answered ? ' · solved' : ''}'),
        onTap: () => openQuestion(context, s.id)),
    ])));

  @override
  Widget build(BuildContext context) {
    final muted = TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant, fontSize: AgoraBrand.readingSize);
    final canPost = _title.text.trim().length >= AskQuestionScreen.minTitle && !_sending;
    final picked = _community;
    final options = [
      if (picked != null && !_communities.any((c) => c.slug == picked.slug)) picked,
      ..._communities,
    ];
    final suggestions = <String>{
      ...?_rules?.fields, ...?picked?.fields, for (final f in _profileFields) f.name,
    }.where((f) => !_hasField(f)).toList();
    final rules = _rules?.rules.trim() ?? '';
    return Scaffold(
      appBar: AppBar(title: Text(_editing ? 'Edit question' : 'Ask a question'), actions: [
        TextButton(key: const Key('ask-submit'), onPressed: canPost ? _submit : null,
          child: Text(_editing ? 'Save' : 'Post')),
      ]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(key: const Key('ask-title'), controller: _title, maxLength: 200,
          onChanged: _titleChanged,
          decoration: const InputDecoration(labelText: 'Title',
            hintText: 'What do you want to know? (at least 10 characters)')),
        if (_similar.isNotEmpty) _similarBox(context),
        const SizedBox(height: 8),
        TextField(key: const Key('ask-body'), controller: _body, maxLength: 10000,
          minLines: 4, maxLines: 12,
          decoration: const InputDecoration(labelText: 'Details (optional)')),
        const SizedBox(height: 8),
        if (_editing) ...[
          if (widget.editing!.brief.community != null)
            Text('In ${widget.editing!.brief.community!.label} (cannot be changed)', style: muted),
        ] else ...[
          Text('Community (optional)', style: muted),
          Wrap(spacing: 6, runSpacing: 4, children: [
            ChoiceChip(key: const Key('ask-community-none'), label: const Text('None'),
              selected: picked == null, onSelected: (_) => _pickCommunity(null)),
            for (final c in options) ChoiceChip(key: Key('ask-community-${c.slug}'), label: Text(c.label),
              selected: picked?.slug == c.slug, onSelected: (_) => _pickCommunity(c)),
          ]),
          if (_communities.isEmpty && picked == null) Text(
            'Join a community from the Questions list to ask there.', style: muted),
          if (picked != null && rules.isNotEmpty)
            CommunityRules(community: _rules!, initiallyExpanded: true),
        ],
        const SizedBox(height: 8),
        Text('Fields (up to ${AskQuestionScreen.maxFields})', style: muted),
        Wrap(spacing: 6, runSpacing: 4, children: [
          for (final f in _fields) InputChip(label: Text(f), onDeleted: () => _toggleField(f, false)),
          if (_fields.length < AskQuestionScreen.maxFields)
            for (final f in suggestions.take(12)) ActionChip(key: Key('ask-field-$f'), label: Text(f),
              onPressed: () => _toggleField(f, true)),
        ]),
        if (_fields.length < AskQuestionScreen.maxFields) TextField(key: const Key('ask-field'),
          controller: _fieldInput, maxLength: 60,
          decoration: const InputDecoration(hintText: 'Add a field, then press enter'),
          onSubmitted: (v) {
            final f = v.trim();
            _fieldInput.clear();
            if (f.isNotEmpty) _toggleField(f, true);
          }),
        const SizedBox(height: 8),
        Text('Tags (up to ${AskQuestionScreen.maxTags})', style: muted),
        Wrap(spacing: 6, children: [
          for (final t in _tags) InputChip(label: Text('#$t'),
            onDeleted: () => setState(() => _tags.remove(t))),
        ]),
        if (_tags.length < AskQuestionScreen.maxTags) TextField(key: const Key('ask-tag'),
          controller: _tagInput, maxLength: 32, onSubmitted: _addTag,
          decoration: const InputDecoration(hintText: 'Add a tag, then press enter')),
        if (!_editing) ...[
          const SizedBox(height: 12),
          Text('Who can see it', style: muted),
          const SizedBox(height: 4),
          SegmentedButton<String>(
            segments: const [
              ButtonSegment(value: 'members', label: Text('All members')),
              ButtonSegment(value: 'connections', label: Text('My connections')),
            ],
            selected: {_audience},
            onSelectionChanged: (s) => setState(() => _audience = s.first)),
          SwitchListTile(key: const Key('ask-anonymous'), contentPadding: EdgeInsets.zero,
            value: _anonymous, onChanged: (v) => setState(() => _anonymous = v),
            title: const Text('Ask anonymously'),
            subtitle: const Text('Your name is not shown to anyone. Moderators can still see '
              'who wrote it if it is reported.')),
          Text('Who can see it and anonymity cannot be changed after posting.', style: muted),
        ],
      ]));
  }
}
