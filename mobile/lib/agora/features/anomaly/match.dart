import 'package:material_ui/material_ui.dart';

import '../../screens/profile.dart';
import '../../screens/requests.dart';
import '../../services.dart';
import '../../widgets/parts.dart';
import '../private/common.dart';
import 'client.dart';
import 'entry.dart';
import 'words.dart';

/// One match: what is the same, the two consent steps, and leaving.
class AnomalyMatchScreen extends StatelessWidget {
  const AnomalyMatchScreen({super.key, required this.id});

  final String id;

  @override
  Widget build(BuildContext context) {
    final drawer = AnomalyClient(AgoraScope.of(context).agora.http);
    return LoadedPage<AnomalyMatch>(
      module: 'anomaly', title: 'A similar result',
      load: () => drawer.match(id),
      builder: (context, m, reload) => [
        Section(title: 'What the two results have in common', children: [
          Bullets([for (final s in m.same) ?sameLabels[s]]),
          Hint('Compared with your entry ${m.myEntryLabel ?? '(deleted)'}. A computer compared them, so this can be a coincidence. Neither of you sees the other’s entry.'),
          if (m.myEntryLabel != null) Buttons([OutlinedButton(
            onPressed: () => push(context, AnomalyEntryScreen(id: m.myEntryId), reload),
            child: const Text('Open my entry'))]),
        ]),
        _Step(key: ValueKey('${m.status} ${m.myConsent} ${m.myNameShared}'), m: m, drawer: drawer, reload: reload),
        if (m.status == 'introduced' || m.status == 'connected') _Leave(m: m, drawer: drawer, reload: reload),
      ]);
  }
}

class _Step extends StatefulWidget {
  const _Step({super.key, required this.m, required this.drawer, required this.reload});

  final AnomalyMatch m;
  final AnomalyClient drawer;
  final Future<void> Function() reload;

  @override
  State<_Step> createState() => _StepState();
}

class _StepState extends State<_Step> with Busy {
  Future<void> _do(Future<void> Function() call) async {
    if (await run(call)) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.m;
    final until = m.endsOn == null ? '' : dayWords(m.endsOn);
    Widget yes(String label) => FilledButton(onPressed: busy ? null : () => _do(() => widget.drawer.consent(m.id, true)),
      child: Text(label));
    final (String title, List<Widget> body) = switch (m.status) {
      _ when m.needsMe => ('Do you want to be introduced?', [
        const Para('If you both say yes, you see each other’s pen name. No real names yet, and nothing from your entry. If you say no, they are not told.'),
        Buttons([yes('Yes, introduce us'), OutlinedButton(
          onPressed: busy ? null : () => _do(() => widget.drawer.consent(m.id, false)), child: const Text('No thanks'))]),
        Hint('You can answer until $until.'),
      ]),
      'declined' => ('You said no', [
        Para('The other person is not told. You can still change your mind until $until.'),
        Buttons([yes('Yes, introduce us after all')]),
      ]),
      'pending' => ('You said yes', [
        Para('We ask the other person too, and tell you if they say yes. If you hear nothing by $until, it did not work out. We do not say why.'),
        Buttons([OutlinedButton(onPressed: busy ? null : () => _do(() => widget.drawer.consent(m.id, false)),
          child: const Text('Take back my yes'))]),
      ]),
      'introduced' => ('Meet ${m.penName.isEmpty ? 'a member without a pen name' : m.penName}', [
        Para('You both said yes.${m.theirLoggedOn == null ? '' : ' They logged their result on ${dayWords(m.theirLoggedOn)}.'}'),
        if (m.myNameShared) ...[
          const Para('You offered to share your name. Once they do too, you see each other’s name and a connect request is sent for you.'),
          Buttons([OutlinedButton(onPressed: busy ? null : () => _do(() => widget.drawer.shareName(m.id, false)),
            child: const Text('Take back my offer'))]),
        ] else ...[
          const Para('To talk, you both share your real name. Your name is shown only if they share theirs too, and then a connect request is sent for you.'),
          Buttons([FilledButton(onPressed: busy ? null : () => _do(() => widget.drawer.shareName(m.id, true)),
            child: const Text('Share my name'))]),
        ],
        Hint('Open until $until.'),
      ]),
      'connected' when m.personId != null => ('This is ${m.personName}', [
        Para(switch (m.request) {
          'connected' => 'You are connected. You can message each other.',
          'pending' => 'A connect request is on its way between you.',
          _ => 'You both shared your name. Send a connect request from their profile to talk.',
        }),
        Buttons([
          FilledButton(onPressed: () => push(context, ProfileScreen(userId: m.personId), widget.reload),
            child: const Text('Open their profile')),
          if (m.request == 'pending') OutlinedButton(
            onPressed: () => push(context, const RequestsPage(), widget.reload), child: const Text('See requests')),
        ]),
      ]),
      _ => ('This match has ended', [
        const Para('Your entry stays in the drawer. We keep comparing it if you left that on.')]),
    };
    return Semantics(liveRegion: true, child: Section(title: title, children: [...body, Problem(problem)]));
  }
}

class _Leave extends StatelessWidget {
  const _Leave({required this.m, required this.drawer, required this.reload});

  final AnomalyMatch m;
  final AnomalyClient drawer;
  final Future<void> Function() reload;

  Future<void> _report(BuildContext context) async {
    final r = await showDialog<(String, String)>(context: context, builder: (_) => const ReportDialog());
    if (r == null || !context.mounted) return;
    var text = 'Thanks. Our moderators will review this report.';
    try {
      await drawer.report(m.id, r.$1, r.$2.length > 500 ? r.$2.substring(0, 500) : r.$2);
    } catch (e) {
      text = 'The report was not sent. ${serverWords(e)}';
    }
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  @override
  Widget build(BuildContext context) => Buttons([
    OutlinedButton(onPressed: () async {
      final done = await confirmAndRun(context, title: 'End this match?',
        body: 'Neither of you can open the other’s details here after that.', action: 'End it', danger: true,
        run: () => drawer.end(m.id), problem: serverWords);
      if (done) await reload();
    }, child: const Text('End this match')),
    TextButton(onPressed: () => _report(context), child: const Text('Report')),
  ]);
}
