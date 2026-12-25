/// Surveys & polls: what to answer, what was answered, and my own group polls.
///
/// Surveys across Agora are paid: they are made and paid for on the website. The phone says so and links nowhere.
library;

import 'package:material_ui/material_ui.dart';

import '../widgets/empty_note.dart';
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/parts.dart';
import 'api/surveys_api.dart';
import 'survey_poll.dart';
import 'survey_take.dart';
import 'widgets.dart';

SurveysApi surveysApi(BuildContext context) => SurveysApi(AgoraScope.of(context).agora.http);

const surveysOnTheWeb = 'Surveys across Agora are paid. They are arranged on the Agora website.';

const surveyStatus = {'draft': 'Draft', 'live': 'Open', 'paused': 'Paused for review', 'closed': 'Closed',
  'in_review': 'Waiting for review', 'removed': 'Removed'};

class SurveysScreen extends StatelessWidget {
  const SurveysScreen({super.key, this.initialTab = 0});

  final int initialTab;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.surveys, title: 'Surveys & polls',
    child: DefaultTabController(length: 3, initialIndex: initialTab, child: Scaffold(
      appBar: AppBar(title: const Text('Surveys & polls'), bottom: const TabBar(isScrollable: true,
        tabAlignment: TabAlignment.start, tabs: [Tab(text: 'Answer'), Tab(text: 'Answered'), Tab(text: 'My polls')])),
      body: const TabBarView(children: [_AnswerTab(), _AnsweredTab(), _MineTab()]))));
}

class _AnswerTab extends StatefulWidget {
  const _AnswerTab();

  @override
  State<_AnswerTab> createState() => _AnswerTabState();
}

class _AnswerTabState extends State<_AnswerTab> with Busy<_AnswerTab> {
  @override
  Widget build(BuildContext context) {
    final api = surveysApi(context);
    return LoadList<(SurveyPrefs, List<Survey>)>(load: () async => (await api.prefs(), await api.available()),
      builder: (context, data, reload) {
        final (prefs, list) = data;
        Future<void> save({bool? optedIn, bool? sponsored}) async {
          await act(() => api.setPrefs(optedIn: optedIn, showSponsored: sponsored), doing: 'save that');
          await reload();
        }
        return [
          SwitchListTile(key: const Key('survey-opt-in'), contentPadding: EdgeInsets.zero, value: prefs.optedIn,
            title: const Text('Show me Agora-wide surveys'), onChanged: busy ? null : (v) => save(optedIn: v),
            subtitle: const Text('Off until you turn it on. Survey owners never learn who was shown theirs. '
              'Polls in your own groups always show here.')),
          if (prefs.optedIn) SwitchListTile(contentPadding: EdgeInsets.zero, value: prefs.showSponsored,
            title: const Text('Include sponsored surveys'), onChanged: busy ? null : (v) => save(sponsored: v)),
          if (list.isEmpty) const EmptyNote(glyph: 'vote', title: 'No surveys for you right now'),
          for (final s in list) OpenRow(title: s.title,
            lines: ['By ${s.by} · ${s.questionCount} question${s.questionCount == 1 ? '' : 's'}'
              '${s.closesAt == null ? '' : ' · closes ${dayText(s.closesAt)}'}'],
            tags: [Tag(s.isPoll ? 'Group poll' : 'Agora-wide'), if (s.sponsored) const Tag('Sponsored', strong: true)],
            onTap: () async {
              await push(context, TakeSurveyScreen(surveyId: s.id));
              await reload();
            }),
        ];
      });
  }
}

class _AnsweredTab extends StatelessWidget {
  const _AnsweredTab();

  @override
  Widget build(BuildContext context) {
    final api = surveysApi(context);
    return LoadList<List<Survey>>(load: api.answered, builder: (context, list, reload) => [
      if (list.isEmpty) const EmptyNote(glyph: 'vote', title: 'You have not answered any surveys yet'),
      for (final s in list) Box(children: [
        Text(s.title, style: Theme.of(context).textTheme.titleSmall),
        Muted('By ${s.by}${s.closesAt == null ? '' : ' · ${s.canWithdraw ? 'closes' : 'closed'} '
          '${dayText(s.closesAt)}'}'),
        if (s.sponsored) const Muted('Sponsored'),
        if (!s.canWithdraw) const Muted('Closed: answers can no longer be withdrawn.'),
        Buttons([
          if (s.canWithdraw) OutlinedButton(onPressed: () async {
            if (await confirmAndRun(context, title: 'Delete the answers you sent?', action: 'Withdraw', danger: true,
                run: () => api.withdrawAnswers(s.id))) {
              await reload();
            }
          }, child: Text('Withdraw my answers', semanticsLabel: 'Withdraw my answers to ${s.title}')),
          TextButton(onPressed: () => push(context, TakeSurveyScreen(surveyId: s.id)),
            child: Text('Discussion', semanticsLabel: 'Discussion of ${s.title}')),
        ]),
      ]),
    ]);
  }
}

class _MineTab extends StatelessWidget {
  const _MineTab();

  @override
  Widget build(BuildContext context) => LoadList<List<Survey>>(load: surveysApi(context).mine,
    builder: (context, list, reload) => [
      Buttons([FilledButton.icon(icon: const Icon(Icons.add), label: const Text('New group poll'), onPressed: () async {
        await push(context, const PollEditorScreen());
        await reload();
      })]),
      const Muted('Polls in your groups are free.'),
      const Muted(surveysOnTheWeb),
      if (list.isEmpty) const EmptyNote(glyph: 'vote', title: 'You have not made a poll yet'),
      for (final s in list) OpenRow(title: s.title.isEmpty ? 'Untitled draft' : s.title,
        lines: ['${s.isPoll ? 'Group poll' : 'Agora-wide survey'} · ${s.questionCount} question'
          '${s.questionCount == 1 ? '' : 's'}'],
        tags: [Tag(surveyStatus[s.status] ?? s.status)],
        onTap: () async {
          await push(context, ManageSurveyScreen(surveyId: s.id));
          await reload();
        }),
    ]);
}
