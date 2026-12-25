import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../api/reputation.dart';
import '../auth/reauth.dart';
import '../features/feature_forms.dart' show Choice;
import '../features/feature_parts.dart';
import '../push/push.dart' show AgoraTab;
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/cosmic_badge.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// The member's own rank: where they are, where Radiants come from, confirmed help, awards and the ladder. Calm on
/// purpose, as on the web: no streaks, no leaderboard, no comparing with others.
class ReputationScreen extends StatelessWidget {
  const ReputationScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: const Text('Reputation')),
    body: AgoraLoader<MyReputation>(load: AgoraScope.of(context).agora.reputation.me,
      builder: (context, d, reload) => ListView(padding: const EdgeInsets.only(top: 6, bottom: 32), children: [
        const HelpText("Radiants come from other members' upvotes and awards. Nothing here is for sale."),
        _Hero(d),
        _Sources(d.radiants),
        const SectionTitle('Help and awards'),
        const HelpText('Votes are counted in the totals above; this list shows confirmed help and awards.'),
        if (d.recent.isEmpty) EmptyNote(title: 'Nothing here yet',
          text: 'Help someone and have it accepted, or receive an award.',
          action: TextButton(onPressed: () => AgoraScope.of(context).push.openTab(AgoraTab.questions),
            child: const Text('Answer a question'))),
        for (final c in d.recent) MergeSemantics(child: ListTile(title: Text(creditWords(c.source)),
          subtitle: Text([agoWords(c.createdAt), if (c.reversal) 'taken back'
            else if (c.amount < c.requested) 'limit reached: ${c.requested - c.amount} not counted'].join(' · ')),
          trailing: Text(c.amount > 0 ? '+${c.amount}' : '${c.amount}'))),
        const SectionTitle('Awards'),
        HelpText('You have ${d.awardsLeft} of 3 peer awards left to give this week. You choose which awards show on '
          'your profile.'),
        if (d.awards.isEmpty) const HelpText('No awards yet. Members and group staff can give you one for help that '
          'mattered.'),
        for (final a in d.awards) if (!a.revoked) SwitchListTile(key: Key('award-${a.id}'),
          secondary: const AgoraGlyph('seal'), title: Text(a.name),
          subtitle: Text([if (a.note.isNotEmpty) a.note, agoWords(a.createdAt),
            a.visible ? 'on your profile' : 'hidden'].join(' · ')),
          value: a.visible, onChanged: (v) async {
            await act(context, () => AgoraScope.of(context).agora.reputation.showAward(a.id, v), doing: 'save');
            await reload();
          }),
        const SectionTitle('The cosmic ladder'),
        for (final n in [d.rank.step, d.rank.step + 1, d.rank.step + 2]) if (n <= 25) _Step(step: n, here: d.rank.step),
        ListTile(key: const Key('whole-ladder'), title: const Text('See the whole ladder'),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => openScreen<void>(context, LadderScreen(step: d.rank.step))),
        const Divider(),
        const RankPrivacy(),
      ])));
}

class _Hero extends StatelessWidget {
  const _Hero(this.d);

  final MyReputation d;

  @override
  Widget build(BuildContext context) {
    final r = d.rank, t = Theme.of(context).textTheme;
    return Panel(children: [
      Center(child: Padding(padding: const EdgeInsets.all(8), child: CosmicBadge(step: r.step, size: 112, label: ''))),
      Text('Your rank · step ${r.step} of ${r.steps}', textAlign: TextAlign.center),
      Semantics(header: true, child: Text(r.name, textAlign: TextAlign.center, style: t.headlineSmall)),
      Text([countOf(r.radiants, 'Radiant', 'Radiants'), if (r.parsecs > 0) countOf(r.parsecs, 'parsec', 'parsecs')]
        .join(' · '), textAlign: TextAlign.center),
      const SizedBox(height: 12),
      if (r.nextAt case final next?) ...[
        LinearProgressIndicator(value: r.progress, semanticsLabel: 'Progress to ${r.nextName}'),
        const SizedBox(height: 6),
        Text('${next - r.radiants} Radiants to ${r.nextName}'),
      ] else const Text('The top of the ladder.', textAlign: TextAlign.center),
      Quiet('${d.months > 0 ? 'Active in ${countOf(d.months, 'month', 'months')}. ' : ''}Downvotes can lower '
        'Radiants, but your badge keeps the highest step you reached.'),
      if (d.fields.isNotEmpty) Quiet('Fields you helped: '
        '${[for (final (f, share) in d.fields) '$f ${(share * 100).round()}%'].join(', ')}'),
      if (d.underReview) const Notice('Under review: hidden from others for now.'),
    ]);
  }
}

class _Sources extends StatelessWidget {
  const _Sources(this.r);

  final Radiants r;

  @override
  Widget build(BuildContext context) => Panel(title: 'Where Radiants come from', children: [
    for (final (label, n, help) in [
      ('Posts', r.post, 'Upvotes minus downvotes on your questions and Home posts'),
      ('Comments', r.comment, 'Upvotes minus downvotes on your answers and replies'),
      ('Awards received', r.received, 'Awards other members and group staff gave you'),
      ('Awards given', r.given, 'A thank-you for recognising others'),
      ('Confirmed help', r.help, 'Help someone else confirmed, like an accepted assist'),
    ]) MergeSemantics(child: Padding(padding: const EdgeInsets.only(top: 8), child: Row(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(label), Quiet(help)])),
        const SizedBox(width: 12),
        Text('$n', style: Theme.of(context).textTheme.titleMedium),
      ]))),
  ]);
}

class _Step extends StatelessWidget {
  const _Step({required this.step, required this.here, this.needs});

  final int step, here;
  final int? needs;

  @override
  Widget build(BuildContext context) => MergeSemantics(child: ListTile(leading: CosmicBadge(step: step, label: ''),
    selected: step == here, title: Text(rankName(step)),
    subtitle: Text([if (step == here) 'You are here', if (needs != null) countOf(needs!, 'Radiant', 'Radiants')
      else if (step != here) 'Step $step'].join(' · '))));
}

/// All 25 steps with what each needs.
class LadderScreen extends StatelessWidget {
  const LadderScreen({super.key, required this.step});

  final int step;

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: const Text('The cosmic ladder')),
    body: AgoraLoader<List<int>>(load: AgoraScope.of(context).agora.reputation.ladder,
      builder: (context, needs, _) => ListView(padding: const EdgeInsets.only(bottom: 32), children: [
        const HelpText('Each tier is a bigger thing in space; each level adds an orbit ring. Your badge keeps the '
          'highest step you reached.'),
        for (var n = 1; n <= 25; n++) _Step(step: n, here: step, needs: n <= needs.length ? needs[n - 1] : null),
      ])));
}

/// Who sees the rank and Radiants, and the member's own copy of them. Also on Settings > Privacy.
class RankPrivacy extends StatefulWidget {
  const RankPrivacy({super.key});

  @override
  State<RankPrivacy> createState() => _RankPrivacyState();
}

class _RankPrivacyState extends State<RankPrivacy> {
  String? _level;
  Object? _error;
  bool _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    _load();
  }

  Future<void> _load() async {
    if (_error != null) setState(() => _error = null);
    try {
      final level = await AgoraScope.of(context).agora.reputation.visibility();
      if (mounted) setState(() => _level = level);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _set(String level) async {
    final before = _level;
    setState(() => _level = level);
    final ok = await act(context, () => AgoraScope.of(context).agora.reputation.setVisibility(level),
      done: 'Rank visibility saved.', doing: 'save');
    if (!ok && mounted) setState(() => _level = before);
  }

  Future<void> _export() async {
    final box = context.findRenderObject() as RenderBox?;
    final origin = box == null ? null : box.localToGlobal(Offset.zero) & box.size;
    await act(context, () async {
      final data = await withRecentSignIn(context, AgoraScope.of(context).agora.reputation.export,
        why: 'download your reputation data');
      if (data == null) return;
      const name = 'agora-reputation.json';
      await SharePlus.instance.share(ShareParams(fileNameOverrides: const [name], sharePositionOrigin: origin, files: [
        XFile.fromData(Uint8List.fromList(utf8.encode(const JsonEncoder.withIndent('  ').convert(data))),
          mimeType: 'application/json', name: name)]));
    }, doing: 'prepare the file');
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    const SectionTitle('Who sees your rank'),
    const HelpText('Your rank badge shows next to your name, and your post and comment Radiants show on your profile, '
      'to signed-in members. Who voted for what and your history are never shown to anyone.'),
    if (_error case final e?) PartProblem(text: "Couldn't load this setting", error: e, onRetry: _load)
    else if (_level case final level?) Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8), child: Choice<String>(
      key: ValueKey('rank-visibility-$level'), label: 'Who sees your rank and Radiants', value: level,
      options: {...rankVisibility, if (!rankVisibility.containsKey(level)) level: level}, onChanged: _set)),
    ListTile(key: const Key('reputation-export'), title: const Text('Download my reputation data'),
      leading: const AgoraGlyph('record'), onTap: _export),
  ]);
}

/// The rank on a profile: badge, name, Radiants and shown awards. Nothing when it is hidden or cannot be read.
class RankCard extends StatefulWidget {
  const RankCard({super.key, required this.userId, this.own = false});

  final String userId;
  final bool own;

  @override
  State<RankCard> createState() => _RankCardState();
}

class _RankCardState extends State<RankCard> {
  Future<PublicRank?>? _rank;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _rank ??= AgoraScope.of(context).agora.reputation.of(widget.userId);
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<PublicRank?>(future: _rank, builder: (context, snap) {
    final d = snap.data, r = d?.rank;
    if (d == null || r == null) {
      return !widget.own ? const SizedBox.shrink() : ListTile(contentPadding: EdgeInsets.zero,
        key: const Key('own-reputation'), leading: const AgoraGlyph('honor'), title: const Text('Your reputation'),
        trailing: const Icon(Icons.chevron_right), onTap: () => openScreen<void>(context, const ReputationScreen()));
    }
    final row = ListTile(contentPadding: EdgeInsets.zero, key: widget.own ? const Key('own-reputation') : null,
      leading: CosmicBadge(step: r.step, label: ''), title: Text(r.name),
      subtitle: Text([countOf(d.radiants.total, 'Radiant', 'Radiants'), '${d.radiants.post} from posts',
        '${d.radiants.comment} from comments', if (r.parsecs > 0) countOf(r.parsecs, 'parsec', 'parsecs')].join(' · ')),
      trailing: widget.own ? const Icon(Icons.chevron_right) : null,
      onTap: widget.own ? () => openScreen<void>(context, const ReputationScreen()) : null);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [row,
      Tags([for (final a in d.awards) Tag(a.name)], label: 'Awards')]);
  });
}
