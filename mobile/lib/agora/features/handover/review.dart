import 'package:material_ui/material_ui.dart';

import '../../widgets/parts.dart';
import '../private/common.dart';
import 'client.dart';

String _source(String s) => switch (s) {
  'ai' => 'Written by AI', 'answers' => 'Built from your answers', _ => 'Your edits' };

/// The document: draft, check and edit, file with the group, earlier versions, withdraw or delete.
class HandoverReview extends StatefulWidget {
  const HandoverReview({super.key, required this.h, required this.ho, required this.onChange});

  final Handover h;
  final HandoverClient ho;
  final void Function(Handover) onChange;

  @override
  State<HandoverReview> createState() => _HandoverReviewState();
}

class _HandoverReviewState extends State<HandoverReview> with Busy {
  Future<void> _change(Future<Handover> Function() call) async {
    Handover? next;
    if (await run(() async => next = await call())) widget.onChange(next!);
  }

  Future<void> _withdraw() async {
    final h = widget.h;
    final done = await confirmAndRun(context, title: 'Remove the filed document from the group?', action: 'Yes, remove',
      danger: true, run: () => widget.ho.withdraw(h.groupId, h.id), problem: serverWords);
    if (done && mounted) await _change(() => widget.ho.get(h.id));
  }

  Future<void> _delete() async {
    final done = await confirmAndRun(context, title: 'Delete your answers and drafts for good?', action: 'Yes, delete',
      danger: true, run: () => widget.ho.remove(widget.h.id), problem: serverWords);
    if (done && mounted) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final h = widget.h;
    final answered = h.turns.any((t) => t.answer?.isNotEmpty ?? false);
    return Section(title: 'Document', children: [
      if (h.filedText != null) Semantics(liveRegion: true, child: Para(
        'Filed with ${h.groupName}${h.filedAt == null ? '' : ' on ${dayWords(h.filedAt)}'}.'
        '${h.filedVersion != h.version ? ' Your newer changes are private until you file them.' : ''}')),
      if (h.discarded) const Para('You discarded this handover. Nothing was shared.')
      else ...[
        if (h.draft != null) _Editor(key: ValueKey('v${h.version}'), h: h, ho: widget.ho, onChange: widget.onChange,
          redraft: busy ? null : () => _change(() => widget.ho.makeDraft(h.id)))
        else Para(answered ? 'Make a draft, then check and edit it.' : 'Answer at least one question to make a draft.'),
        if (h.aiNote != null) Para(h.aiNote!),
        Problem(problem),
        if (h.draft == null) Buttons([FilledButton(
          onPressed: busy || !answered ? null : () => _change(() => widget.ho.makeDraft(h.id)),
          child: Text(busy ? 'Writing…' : 'Make the draft'))]),
      ],
      if (h.filedText != null) More(title: 'What the group sees', children: [SelectableText(h.filedText!)]),
      if (h.versions.length > 1 && !h.discarded) More(title: 'Earlier versions', children: [
        for (final (v, source) in h.versions) if (v != h.version) ActionRow(
          title: Text('Version $v: ${_source(source)}'),
          actions: [TextButton(onPressed: busy ? null : () => _change(() => widget.ho.restore(h.id, v)),
            child: Text('Bring back', semanticsLabel: 'Bring back version $v'))]),
      ]),
      Buttons([
        if (h.filedText != null) TextButton(onPressed: _withdraw, child: const Text('Withdraw from the group'))
        else TextButton(onPressed: _delete, child: const Text('Delete my notes')),
      ]),
    ]);
  }
}

/// The editor for the current draft. Made anew for each version, so the text always starts from the server's.
class _Editor extends StatefulWidget {
  const _Editor({super.key, required this.h, required this.ho, required this.onChange, required this.redraft});

  final Handover h;
  final HandoverClient ho;
  final void Function(Handover) onChange;
  final VoidCallback? redraft;

  @override
  State<_Editor> createState() => _EditorState();
}

class _EditorState extends State<_Editor> with Busy {
  late final _text = TextEditingController(text: widget.h.draft);

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  bool get _unsaved => _text.text.trim() != (widget.h.draft ?? '').trim();

  Future<void> _save() async {
    Handover? next;
    if (await run(() async => next = await widget.ho.saveDraft(widget.h.id, _text.text, widget.h.version))) {
      widget.onChange(next!);
    }
  }

  Future<void> _file() async {
    Handover? next;
    final done = await confirmAndRun(context, title: 'Share this with everyone in ${widget.h.groupName}?',
      action: 'Yes, file it', problem: serverWords,
      run: () async => next = await widget.ho.file(widget.h.id, widget.h.version));
    if (done) widget.onChange(next!);
  }

  @override
  Widget build(BuildContext context) {
    final h = widget.h;
    final filedCurrent = h.filedVersion == h.version && !_unsaved;
    return KeepTyped(typed: () => _unsaved, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      PrivateField(controller: _text, label: 'Handover document', lines: 14, max: 50000, onChanged: (_) => setState(() {}),
        help: '${h.draftByAi ? 'AI helped write this. Check every line before you file it. ' : ''}'
          'Once filed, everyone in ${h.groupName} can read it. If you delete your account later it stays with the group without your name.'),
      Problem(problem),
      Buttons([
        OutlinedButton(onPressed: busy || !_unsaved || _text.text.trim().isEmpty ? null : _save,
          child: const Text('Save changes')),
        if (!filedCurrent && !_unsaved) FilledButton(onPressed: busy ? null : _file,
          child: Text(h.filedVersion == null ? 'File with the group' : 'File this version')),
        OutlinedButton(onPressed: _unsaved || busy ? null : widget.redraft, child: const Text('Make a new draft')),
        TextButton(onPressed: () => shareText(context, _text.text, subject: h.title), child: const Text('Share a copy')),
      ]),
      if (_unsaved) const Hint('Save your changes before filing.'),
    ]));
  }
}
