import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../features/launch_features.dart';
import '../ip/widgets.dart' show PublishWarning;
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'idea_terms.dart';
import 'ideamarket_api.dart';
import 'ideamarket_words.dart';
import 'kit.dart';

/// Seal an idea, or edit the public part of [was]. It stays private unless the member asks to post it and has read the
/// note about patents. Before it goes out, the public part is compared with the sealed text. Closes with the idea's id.
class IdeaFormScreen extends StatefulWidget {
  const IdeaFormScreen({super.key, this.was});

  final Idea? was;

  @override
  State<IdeaFormScreen> createState() => _IdeaFormScreenState();
}

class _IdeaFormScreenState extends State<IdeaFormScreen> {
  late final _title = TextEditingController(text: widget.was?.title);
  late final _teaser = TextEditingController(text: widget.was?.teaser);
  late final _fields = TextEditingController(text: widget.was?.fields.join(', '));
  final _full = TextEditingController();
  late final _terms = TermsDraft(widget.was?.terms);

  /// Words of the sealed text found in the public part; empty when the server did not say which.
  String? _leak;
  bool _fine = false, _busy = false, _dirty = false;

  /// Post it on the market (a new idea only), and whether the note about patents was ticked.
  bool _post = false, _read = false;
  String? _problem;

  @override
  void dispose() {
    for (final c in [_title, _teaser, _fields, _full]) {
      c.dispose();
    }
    super.dispose();
  }

  void _changed() => setState(() { _dirty = true; _leak = _problem = null; _fine = false; });

  List<String> get _fieldList => {for (final f in _fields.text.split(',')) if (f.trim().isNotEmpty) f.trim()}.toList();

  /// Words others can read would be new: a new idea being posted, or changed words of one that is already out.
  bool get _goesPublic {
    final was = widget.was;
    if (was == null) return _post;
    return !was.private && (_title.text.trim() != was.title || _teaser.text.trim() != was.teaser
      || _fieldList.join(',') != was.fields.join(',') || _terms.note.trim() != (was.terms?.note ?? ''));
  }

  Future<void> _send() async {
    if (_busy) return;
    final was = widget.was;
    final title = _title.text.trim(), teaser = _teaser.text.trim(), full = _full.text;
    final fields = _fieldList;
    final public = _goesPublic;
    final terms = _terms.read();
    final wrong = title.length < 3 ? 'The title needs at least 3 characters.'
      : teaser.length < 10 ? 'The teaser needs at least 10 characters.'
      : was == null && full.trim().length < 20 ? 'The sealed idea needs at least 20 characters.'
      : fields.isEmpty ? 'Name at least one field, so that people who can judge or build it find it.'
      : fields.length > 12 ? 'Name at most 12 fields.' : terms is String ? terms
      : public && !_read ? 'Read the note about patents and tick the box first.' : null;
    if (wrong != null) return setState(() => _problem = wrong);
    final api = IdeaMarketApi(AgoraScope.of(context).agora.http);
    final body = terms as Json;
    setState(() { _busy = true; _problem = null; });
    try {
      if (!_fine) {
        final copied = await api.leakCheck([title, teaser, body['note'], fields.join(' ')].join('\n'),
          was == null ? full : was.fullText ?? '');
        if (copied != null) {
          if (mounted) setState(() => _leak = copied);
          return;
        }
      }
      final made = was == null
        ? await api.create(title: title, teaser: teaser, fullText: full, fields: fields, terms: body,
            confirmOverlap: _fine, publish: public, acknowledgeDisclosure: public)
        : await api.edit(was.id, title: title, teaser: teaser, fields: fields, terms: body, confirmOverlap: _fine,
            acknowledgeDisclosure: public);
      if (mounted) {
        _dirty = false;
        Navigator.pop(context, made.id);
      }
    } catch (e) {
      if (!mounted) return;
      // One public part on its own repeats the sealed text: the member decides.
      final leaks = e is AgoraApiException && e.statusCode == 409 && e.message.contains('repeats words');
      setState(() => leaks ? _leak = '' : _problem = friendlyError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _leave() async {
    final leave = await askFirst(context, title: 'Leave without saving?', yes: 'Leave', no: 'Stay', danger: true,
      body: (_, _) => const [Text('What you typed is not kept.')], run: () async {});
    if (!leave || !mounted) return;
    setState(() => _dirty = false);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) Navigator.pop(context);
    });
  }

  Widget _box(TextEditingController c, String label, {required int max, int lines = 1}) => TextField(controller: c,
    maxLength: max, minLines: lines, maxLines: lines == 1 ? 3 : lines + 6, onChanged: (_) => _changed(),
    textCapitalization: TextCapitalization.sentences,
    decoration: InputDecoration(labelText: label, alignLabelWithHint: true));

  @override
  Widget build(BuildContext context) {
    final edit = widget.was != null;
    final title = edit ? 'Edit your idea' : 'New idea';
    final onlyMe = edit ? widget.was!.private : !_post;
    return FeatureGate(feature: Feature.ideaMarket, title: title, child: PopScope(canPop: !_dirty && !_busy,
      onPopInvokedWithResult: (popped, _) {
        if (!popped && !_busy) _leave();
      },
      child: Scaffold(appBar: AppBar(title: Text(title)), body: SingleChildScrollView(
        padding: const EdgeInsets.only(top: 6, bottom: 32), child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            MoneySection(title: 'The public part', glyph: 'view', lead: '${onlyMe
                ? 'Only you can read this until you post it. Then every member can.' : 'Every member can read this.'} Say '
              'what the idea does and for whom, not how it works.', children: [
                _box(_title, 'Title', max: 200),
                _box(_teaser, 'Teaser (public)', max: 1000, lines: 3),
                _box(_fields, 'Fields, separated by commas', max: 600),
                Quiet('People who work in one of these fields can score the idea.${edit ? ' If you change this part, '
                  'earlier scores no longer count, and the people who gave them are asked to look again.' : ''}'),
              ]),
            MoneySection(title: 'The sealed part', glyph: 'key', children: edit
              ? const [Text('The sealed text cannot change: its seal shows what you wrote and when. For a new version, post '
                  'a new idea.')]
              : [
                  const Quiet('Kept encrypted. It is opened to a builder only after you have both signed the Idea '
                    'Agreement. You cannot change it after posting.'),
                  _box(_full, 'Full idea (sealed)', max: 50000, lines: 8),
                ]),
            MoneySection(title: 'Your terms', glyph: 'promise', lead: edit
              ? 'For new builders. Matches already open keep their own terms.'
              : 'Where a talk with a builder starts. Both of you can suggest changes before signing.',
              children: [TermsFields(_terms, changed: _changed)]),
            if (!edit) MoneySection(title: 'Who can see it?', glyph: 'private', children: [
              RadioGroup<bool>(groupValue: _post, onChanged: (v) => setState(() {
                _post = v ?? false; _read = false; _problem = null; _dirty = true;
              }), child: const Column(children: [
                RadioListTile<bool>(contentPadding: EdgeInsets.zero, value: false, title: Text('Only me'),
                  subtitle: Text('Sealed with the time. You can post it later.')),
                RadioListTile<bool>(contentPadding: EdgeInsets.zero, value: true, title: Text('Post it on the Idea Market'),
                  subtitle: Text('Every member sees the public part. Counts as publishing.')),
              ])),
            ]),
            MoneySection(children: [
              if (_goesPublic) PublishWarning(warning: widget.was?.publicWarning ?? publicWarning, understood: _read,
                onChanged: (v) => setState(() { _read = v; _problem = null; })),
              const Quiet(legalNotice),
              if (_leak case final String leak) Semantics(liveRegion: true, container: true, child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  ProblemText('The public part repeats words of your sealed idea${leak.isEmpty ? '.' : ': “$leak”'}'),
                  const Text('Reword it so that the teaser does not give the idea away.'),
                  CheckboxListTile(contentPadding: EdgeInsets.zero, value: _fine,
                    controlAffinity: ListTileControlAffinity.leading,
                    onChanged: (v) => setState(() => _fine = v ?? false),
                    title: const Text('These words may be public. Post it as it is.')),
                ])),
              if (_problem != null) ProblemText(_problem!),
              FilledButton(onPressed: _busy || (_leak != null && !_fine) ? null : _send,
                child: Text(_busy ? 'Checking…' : edit ? 'Save changes' : _post ? 'Seal and post'
                  : 'Seal and keep private')),
            ]),
          ])))));
  }
}
