import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'second_opinion_api.dart';
import 'second_opinion_detail.dart';
import 'second_opinion_expert.dart';

/// Second Opinion: a question goes to teammates first, then to verified experts. A person answers, not an AI.
class SecondOpinionScreen extends StatefulWidget {
  const SecondOpinionScreen({super.key, this.initialTab = 0});

  final int initialTab;

  @override
  State<SecondOpinionScreen> createState() => _SecondOpinionScreenState();
}

class _SecondOpinionScreenState extends State<SecondOpinionScreen> {
  int _version = 0;

  Future<void> _ask() async {
    await askSecondOpinion(context);
    if (mounted) setState(() => _version++);
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.secondOpinion;
    return ToolTabs(title: 'Second Opinion', initial: widget.initialTab,
      button: FloatingActionButton.extended(icon: const Icon(Icons.help_outline), label: const Text('Ask'), onPressed: _ask),
      tabs: [
        ('My questions', _Opinions(key: ValueKey('mine$_version'), load: api.mine, empty: EmptyNote(
          title: 'No questions yet', text: 'Stuck on something? Ask a teammate or a verified expert.',
          action: FilledButton(onPressed: _ask, child: const Text('Ask a question'))))),
        ('For you', _Opinions(load: api.inbox, empty: const EmptyNote(title: 'Nothing waiting for you',
          text: "Teammates' questions show here. To also be asked as an expert, set up your expert profile."))),
        ('Expert profile', const ExpertProfileTab()),
      ]);
  }
}

class _Opinions extends StatelessWidget {
  const _Opinions({super.key, required this.load, required this.empty});

  final Future<(List<Opinion>, bool)> Function(int offset) load;
  final Widget empty;

  @override
  Widget build(BuildContext context) => PagedList<Opinion>(load: load, idOf: (e) => e.id, empty: empty,
    item: (context, e, reload) {
      final waiting = e.can('claim') || e.can('answer') || e.can('accept');
      return Panel(onTap: () async {
        await openScreen<void>(context, OpinionScreen(opinionId: e.id));
        if (context.mounted) await reload();
      }, title: e.question.length > 160 ? '${e.question.substring(0, 160)}…' : e.question, children: [
        Tags([Tag(opinionState(e.state), strong: waiting), if (e.confidential) const Tag('Confidential')]),
        Quiet([if (e.role == 'candidate' && e.state != 'closed')
          e.step == 'team' ? 'A teammate is asking' : 'Asked as a verified expert',
          if (e.createdAt != null) agoWords(e.createdAt)].join(' · ')),
      ]);
    });
}

/// The Second Opinion button of other screens: the form, then the question that was sent.
Future<void> askSecondOpinion(BuildContext context, {String contextKind = 'other', String? contextId,
    String? groupId, String question = ''}) async {
  final sent = await openScreen<Object?>(context, AskOpinionScreen(contextKind: contextKind, contextId: contextId,
    groupId: groupId, question: question));
  if (sent is! Opinion || !context.mounted) return;
  showAgoraSnack(context, sent.state == 'expired' ? 'No one was available for this question right now.'
    : 'Sent. You will be notified when someone takes it.');
  await openScreen<void>(context, OpinionScreen(opinionId: sent.id));
}

const _limits = {0: 'No rush (experts have a day)', 60: 'Within 1 hour', 240: 'Within 4 hours', 4320: 'Within 3 days',
  10080: 'Within a week'};

class AskOpinionScreen extends StatefulWidget {
  const AskOpinionScreen({super.key, this.contextKind = 'other', this.contextId, this.groupId, this.question = ''});

  final String contextKind;
  final String? contextId;
  final String? groupId;
  final String question;

  @override
  State<AskOpinionScreen> createState() => _AskOpinionScreenState();
}

class _AskOpinionScreenState extends State<AskOpinionScreen> {
  late final _question = TextEditingController(text: widget.question);
  final _institution = TextEditingController();
  String _group = '';
  int _limit = 0;
  bool _confidential = true;
  List<AgoraGroup> _groups = const [];
  bool _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked || widget.groupId != null) return;
    _asked = true;
    // Only adds a choice: without it all groups are asked.
    unawaited(AgoraScope.of(context).agora.myGroups().then((g) { if (mounted) setState(() => _groups = g); },
      onError: (_) {}));
  }

  @override
  void dispose() {
    _question.dispose();
    _institution.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Ask for a second opinion', action: 'Send question',
    check: () => _question.text.trim().isEmpty ? 'Write your question first.' : null,
    dirty: () => _question.text.trim() != widget.question.trim(),
    run: () => AgoraScope.of(context).features.secondOpinion.ask(question: _question.text.trim(),
      contextKind: widget.contextKind, contextId: widget.contextId,
      groupId: widget.groupId ?? (_group.isEmpty ? null : _group), deadlineMinutes: _limit == 0 ? null : _limit,
      confidential: _confidential,
      excludeInstitutions: [if (_institution.text.trim().isNotEmpty) _institution.text.trim()]),
    children: [
      const Text('A person answers, not an AI. Teammates are asked first, then verified experts. It is free.'),
      Field(label: 'Your question', controller: _question, maxLength: 8000, lines: 5),
      if (_groups.isNotEmpty) Choice<String>(label: 'Ask teammates from', value: _group,
        options: {'': 'All my groups', for (final g in _groups) g.id: g.name}, onChanged: (v) => setState(() => _group = v)),
      Choice<int>(label: 'When do you need it?', value: _limit, options: _limits,
        onChanged: (v) => setState(() => _limit = v)),
      SwitchListTile(contentPadding: EdgeInsets.zero, value: _confidential, title: const Text('Keep it confidential'),
        subtitle: const Text('People see only that you have a question until they promise to keep it private.'),
        onChanged: (v) => setState(() => _confidential = v)),
      Field(label: 'Do not ask experts at (optional)', controller: _institution, maxLength: 300,
        helper: "For example a competing lab's institution. Your co-authors and your own institution are left out "
          'already.'),
    ]);
}
