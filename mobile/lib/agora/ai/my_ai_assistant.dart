/// The parts of My AI that exist once the assistant is set up: briefs, drafts, people, notes, and its log.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../screens/profile.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';
import 'approvals_screen.dart';
import 'prescreen_screen.dart';

class SetUpAssistant extends StatefulWidget {
  const SetUpAssistant({super.key, required this.onDone});

  final VoidCallback onDone;

  @override
  State<SetUpAssistant> createState() => _SetUpAssistantState();
}

class _SetUpAssistantState extends State<SetUpAssistant> with AiBusy {
  final _name = TextEditingController();

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    const SectionTitle('Set up your assistant'),
    const Para('It writes briefs and drafts for you; you approve anything it would send.'),
    Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(controller: _name, maxLength: 80,
      decoration: const InputDecoration(labelText: 'Name (optional)'))),
    problemLine,
    Buttons([FilledButton(key: const Key('set-up-assistant'),
      onPressed: busy ? null : () async {
        if (await act(() => aiOf(context).setUpAssistant(_name.text.trim()))) widget.onDone();
      },
      child: Text(busy ? 'Working…' : 'Set up my assistant'))]),
  ]);
}

class AssistantParts extends StatelessWidget {
  const AssistantParts({super.key, required this.name, required this.onChanged, this.briefId, this.prescreenId});

  final String name;
  final String? briefId, prescreenId;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    _Briefs(openId: briefId),
    _DraftForm(onDone: onChanged),
    const _Suggestions(),
    PrescreenPart(openId: prescreenId),
    _Manage(name: name, onDone: onChanged),
  ]);
}

class _Briefs extends StatefulWidget {
  const _Briefs({this.openId});

  final String? openId;

  @override
  State<_Briefs> createState() => _BriefsState();
}

class _BriefsState extends State<_Briefs> with AiBusy {
  late String? _shown = widget.openId;
  Brief? _empty;
  int _version = 0;

  Future<void> _write(String period) => act(() async {
    final b = await aiOf(context).writeBrief(period);
    if (mounted) {
      setState(() {
        _shown = b.id;
        _empty = b.id == null ? b : null;
        _version++;
      });
    }
  });

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Catch-up briefs'),
      const Para('A summary of what happened in your groups that allow AI. Only you see it.'),
      Buttons([
        FilledButton(key: const Key('brief-daily'), onPressed: busy ? null : () => _write('daily'),
          child: const Text('Brief: last day')),
        FilledButton(key: const Key('brief-weekly'), onPressed: busy ? null : () => _write('weekly'),
          child: const Text('Brief: last week')),
      ]),
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Writing'),
      problemLine,
      if (_empty case final Brief b) AiText(b.text),
      if (_shown case final String id) AiPart<Brief>(key: ValueKey('brief-$id'), load: () => ai.brief(id),
        problem: 'Could not open that brief.',
        builder: (context, b, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          AiText(b.text, label: 'AI · ${b.title}'),
          Buttons([
            TextButton(onPressed: () => setState(() => _shown = null), child: const Text('Close')),
            TextButton(onPressed: () async {
              if (await confirmAndRun(context, title: 'Delete this brief?', action: 'Delete', danger: true,
                  problem: aiError, run: () => ai.deleteBrief(id)) && mounted) {
                setState(() { _shown = null; _version++; });
              }
            }, child: const Text('Delete brief')),
          ]),
        ])),
      AiPart<List<Brief>>(key: ValueKey('briefs-$_version'), load: ai.briefs,
        builder: (context, rows, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (rows.isEmpty) const HelpText('No briefs yet.'),
          for (final b in rows) if (b.id case final String id) ListTile(title: Text(b.title),
            subtitle: Text(timeText(b.createdAt)), selected: _shown == id,
            onTap: () => setState(() { _shown = id; _empty = null; })),
        ])),
    ]);
  }
}

class _DraftForm extends StatefulWidget {
  const _DraftForm({required this.onDone});

  final VoidCallback onDone;

  @override
  State<_DraftForm> createState() => _DraftFormState();
}

class _DraftFormState extends State<_DraftForm> with AiBusy {
  String _kind = 'post';
  String? _group, _person;
  final _topic = TextEditingController();
  final _what = TextEditingController();
  bool _written = false;

  @override
  void dispose() {
    _topic.dispose();
    _what.dispose();
    super.dispose();
  }

  Future<void> _draft() => act(() async {
    final post = _kind == 'post';
    await aiOf(context).draft(kind: _kind, instructions: _what.text.trim(), groupId: post ? _group : null,
      topic: post ? _topic.text.trim() : null, personId: post ? null : _person);
    if (mounted) setState(() { _what.clear(); _written = true; });
  });

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    final post = _kind == 'post';
    final ready = post ? _group != null : _person != null;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Ask for a draft'),
      const Para('It writes; you read, change and approve it before anything is sent.'),
      ChoiceRow(label: 'Kind of draft', value: _kind,
        options: const [('post', 'Group post'), ('intro_note', 'Intro note')],
        onChanged: (v) => setState(() => _kind = v)),
      if (post) ...[
        AiPart<List<Named>>(key: const ValueKey('draft-groups'), load: ai.draftGroups,
          problem: 'Could not load your groups.',
          builder: (context, groups, _) => ChoiceRow(label: 'Group', value: _group,
            none: groups.isEmpty ? 'No group of yours allows AI drafts' : 'Choose a group',
            options: [for (final g in groups) (g.id, g.name)], onChanged: (v) => setState(() => _group = v))),
        Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(controller: _topic,
          maxLength: 200, decoration: const InputDecoration(labelText: 'Topic (optional)'))),
      ] else AiPart<List<Named>>(key: const ValueKey('draft-people'), load: ai.connections,
        problem: 'Could not load your connections.',
        builder: (context, people, _) => ChoiceRow(label: 'To', value: _person,
          none: people.isEmpty ? 'You have no connections yet' : 'Choose a person',
          options: [for (final p in people) (p.id, p.name)], onChanged: (v) => setState(() => _person = v))),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(key: const Key('draft-what'),
        controller: _what, minLines: 2, maxLines: 6, maxLength: 4000,
        decoration: const InputDecoration(labelText: 'What should it say?'))),
      problemLine,
      Buttons([
        FilledButton(key: const Key('draft-it'), onPressed: busy || !ready ? null : _draft,
          child: Text(busy ? 'Writing…' : 'Draft it')),
      ]),
      if (_written) Semantics(liveRegion: true, child: ListTile(key: const Key('draft-waiting'),
        title: const Text('The draft is waiting for you'), subtitle: const Text('Read it in AI drafts'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () async {
          await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const ApprovalsScreen()));
          widget.onDone();
        })),
    ]);
  }
}

class _Suggestions extends StatefulWidget {
  const _Suggestions();

  @override
  State<_Suggestions> createState() => _SuggestionsState();
}

class _SuggestionsState extends State<_Suggestions> {
  bool _asked = false;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    const SectionTitle('People it suggests'),
    const Para('From your profile and what you work on. Nothing is sent to them.'),
    if (!_asked) Buttons([OutlinedButton(onPressed: () => setState(() => _asked = true),
      child: const Text('Suggest people'))])
    else AiPart<List<Named>>(load: aiOf(context).suggestions,
      builder: (context, rows, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (rows.isEmpty) const HelpText('No suggestions right now.'),
        for (final p in rows) ListTile(title: Text(p.name), subtitle: Text(p.note),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => ProfileScreen(userId: p.id)))),
      ])),
  ]);
}

class _Manage extends StatefulWidget {
  const _Manage({required this.name, required this.onDone});

  final String name;
  final VoidCallback onDone;

  @override
  State<_Manage> createState() => _ManageState();
}

class _ManageState extends State<_Manage> with AiBusy {
  late final _name = TextEditingController(text: widget.name);

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExpansionTile(title: Text('${widget.name}: rename or remove'), children: [
    Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(controller: _name, maxLength: 80,
      decoration: const InputDecoration(labelText: 'Name'))),
    problemLine,
    Buttons([
      OutlinedButton(onPressed: busy ? null : () async {
        final name = _name.text.trim();
        if (name.isEmpty) return;
        if (await act(() => aiOf(context).renameAssistant(name), done: 'Renamed.')) widget.onDone();
      }, child: const Text('Save name')),
      TextButton(onPressed: () async {
        final ai = aiOf(context);
        if (await confirmAndRun(context, title: 'Remove your assistant?',
            body: 'What it remembers and its waiting drafts are removed with it.', action: 'Remove', danger: true,
            problem: aiError, run: ai.removeAssistant)) {
          widget.onDone();
        }
      }, child: const Text('Remove my assistant')),
    ]),
  ]);
}

/// What the member's AI did; message text is never kept in this log.
class ActivityPart extends StatefulWidget {
  const ActivityPart({super.key});

  @override
  State<ActivityPart> createState() => _ActivityPartState();
}

class _ActivityPartState extends State<ActivityPart> {
  bool _open = false;

  @override
  Widget build(BuildContext context) => ExpansionTile(title: const Text('What your AI did'),
    subtitle: const Text('Every action is logged. Message text is never kept in this log.'),
    onExpansionChanged: (v) => setState(() => _open = _open || v),
    children: [
      if (_open) AiPart<List<Activity>>(load: aiOf(context).activity,
        builder: (context, rows, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (rows.isEmpty) const HelpText('Nothing yet.'),
          for (final r in rows.take(50)) ListTile(
            title: Text('${r.label}${r.agent == null ? '' : ' (${r.agent})'}'
              '${r.group == null ? '' : ' in ${r.group}'}'),
            subtitle: Text(timeText(r.at))),
        ])),
    ]);
}
