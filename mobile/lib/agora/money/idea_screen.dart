import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../features/launch_features.dart';
import '../ip/widgets.dart' show PublishWarning;
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'idea_form.dart';
import 'idea_match_screen.dart';
import 'idea_scores.dart';
import 'idea_terms.dart';
import 'ideamarket_api.dart';
import 'ideamarket_screen.dart' show MatchRow;
import 'ideamarket_words.dart';
import 'kit.dart';
import 'money_text.dart';
import 'paged_list.dart';

/// One idea: the public teaser, the sealed text for those who may read it, scores, and the way to build it.
class IdeaScreen extends StatelessWidget {
  const IdeaScreen({super.key, required this.ideaId});

  final String ideaId;

  @override
  Widget build(BuildContext context) =>
    FeatureGate(feature: Feature.ideaMarket, title: 'Idea Market', child: _IdeaPage(ideaId));
}

typedef _Data = ({Idea idea, List<IdeaMatch> matches, List<IdeaScore> notes});

class _IdeaPage extends StatelessWidget {
  const _IdeaPage(this.id);

  final String id;

  Future<_Data> _load(IdeaMarketApi api) async {
    final idea = await api.idea(id);
    final matches = idea.matching ? api.matches(ideaId: id) : Future.value(const <IdeaMatch>[]);
    // The notes are an extra; the page shows without them.
    final notes = !idea.mine ? Future.value(const <IdeaScore>[])
      : api.scoresReceived(id).then((s) => s, onError: (Object _) => const <IdeaScore>[]);
    await Future.wait<Object?>([matches, notes]);
    return (idea: idea, matches: await matches, notes: await notes);
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    final api = IdeaMarketApi(s.agora.http);
    final names = Names(s);
    return Scaffold(appBar: AppBar(title: const Text('Idea')), body: PageLoader<_Data>(load: () => _load(api),
      builder: (context, data, reload) {
        final i = data.idea;
        final full = i.fullText;
        return [
          MoneySection(children: [
            Semantics(header: true, child: Text(i.title, style: Theme.of(context).textTheme.titleLarge)),
            Text(i.teaser),
            Wrap(spacing: 6, runSpacing: 6, children: [StateTag(ideaStatus(i.status)),
              for (final f in i.fields) StateTag(f)]),
            if (!i.mine && i.ownerId.isNotEmpty) NameText(names: names, id: i.ownerId, before: 'Originator: ', link: true),
            if (i.createdAt != null) Quiet('Sealed on ${dateWords(i.createdAt)}'),
          ]),
          if (i.mine) _Manage(i, api: api, reload: reload)
          else _Offer(i, matches: data.matches, api: api, reload: reload),
          MoneySection(title: 'The full idea', glyph: 'key', children: full != null
            ? [QuoteText(full), Quiet(i.mine ? 'Only you can read this, and builders after both of you have signed.'
                : 'Opened to you under the signed Idea Agreement. Keep it confidential.')]
            : const [Text('Sealed. It is opened to a builder when both have signed the Idea Agreement.')]),
          MoneySection(title: i.mine ? 'Your terms' : 'The originator asks for', glyph: 'promise', children: [
            TermsList(i.terms),
            const Quiet('Both sides can suggest changes before signing. There is no equity.')]),
          if (i.mine && i.matching && !i.private) ...[
            const SectionTitle('Builders'),
            if (data.matches.isEmpty) const HelpText('Nobody has offered yet. You get a notification when someone does.'),
            for (final m in data.matches) MatchRow(m, names: names, reload: reload, onIdeaPage: true),
            if (i.status == 'sealed') _Invite(i.id, api: api, names: names, reload: reload),
          ],
          if (!i.private) ScoresPart(i, notes: data.notes, api: api, reload: reload),
          if (!i.private) _Similar(i, api: api, reload: reload),
          if (!i.mine) MoneySection(children: [Buttons([TextButton(child: const Text('Report this idea'),
            onPressed: () => reportWith(context, (r, d) => api.report(i.id, r, d)))])]),
          const HelpText(legalNotice),
        ];
      }));
  }
}

class _Manage extends StatelessWidget {
  const _Manage(this.i, {required this.api, required this.reload});

  final Idea i;
  final IdeaMarketApi api;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    Future<void> ask(String title, String yes, String text, Future<void> Function() run, {bool danger = false}) async {
      if (await askFirst(context, title: title, yes: yes, danger: danger, body: (_, _) => [Text(text)], run: run)) {
        await reload();
      }
    }
    /// Anything that makes the public part visible shows the note about patents and waits for the tick.
    Future<void> goPublic(String title, Future<void> Function() run) async {
      var read = false;
      if (await askFirst(context, title: title, yes: 'Make it public', ready: () => read, body: (_, set) => [
          PublishWarning(warning: i.publicWarning ?? publicWarning, understood: read,
            onChanged: (v) => set(() => read = v))], run: run)) {
        await reload();
      }
    }
    return MoneySection(title: 'Your idea', glyph: 'imagine', lead: switch (i.status) {
      'private' => 'Only you can see this. Post it when you want scores or a builder.',
      'sealed' => 'Members can read the teaser, score it and offer to build it.',
      'matched' => 'You have a builder. The idea takes no new offers.',
      _ => 'Only you, and builders who already signed, can see it.' }, children: [Buttons([
        if (i.status != 'withdrawn') OutlinedButton(child: const Text('Edit teaser and terms'), onPressed: () async {
          final id = await Navigator.of(context).push(MaterialPageRoute<String>(builder: (_) => IdeaFormScreen(was: i)));
          if (id != null) await reload();
        }),
        if (i.status == 'matched') OutlinedButton(child: const Text('Look for another builder'), onPressed: () => ask(
          'Look for another builder?', 'Open it again', 'Your signed agreement stays as it is. Others can offer to build '
            'the idea too.', () => api.reopen(i.id))),
        if (i.private) FilledButton(child: const Text('Post it on the market'), onPressed: () => goPublic(
          'Post it on the market?', () => api.publish(i.id, acknowledgeDisclosure: true))),
        if (i.status == 'withdrawn') FilledButton(child: const Text('Put it back on the market'), onPressed: () => goPublic(
          'Put it back on the market?', () => api.reopen(i.id, acknowledgeDisclosure: true))),
        if (i.status != 'withdrawn' && !i.private) TextButton(child: const Text('Withdraw'), onPressed: () => ask('Withdraw this idea?',
          'Withdraw the idea', 'It disappears for everyone else and unsigned matches end. A builder who has signed can '
            'still read it.', () => api.withdraw(i.id), danger: true)),
      ])]);
  }
}

class _Offer extends StatelessWidget {
  const _Offer(this.i, {required this.matches, required this.api, required this.reload});

  final Idea i;
  final List<IdeaMatch> matches;
  final IdeaMarketApi api;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    if (!i.matching) return const MoneySection(children: [Text('Matching with builders is not open yet.')]);
    final mine = matches.where((m) => m.isOpen || m.status == 'signed').firstOrNull;
    if (mine != null) {
      final invited = mine.status == 'invited';
      return NextCard(mine: invited, title: invited ? 'You are invited to build this' : 'You have a match on this idea',
        text: invited ? 'Read the teaser and the terms, then answer.' : 'Everything about it is on one page.', children: [
          Buttons([FilledButton(child: Text(invited ? 'Read and answer' : 'Open the match'), onPressed: () async {
            await openScreen(context, IdeaMatchScreen(matchId: mine.id));
            await reload();
          })])]);
    }
    if (i.status != 'sealed') {
      return const MoneySection(children: [
        Text('This idea has a builder and is not looking for another one now.')]);
    }
    return MoneySection(title: 'Can you build this?', glyph: 'bond', lead: 'Tell the originator what you would bring. If '
      'they say yes, you both sign the Idea Agreement, and then the idea is opened to you.', children: [Buttons([
        FilledButton(child: const Text('I can build this'), onPressed: () async {
          var pitch = '';
          IdeaMatch? made;
          final ok = await askFirst(context, title: 'What would you bring?', yes: 'Send the offer',
            ready: () => pitch.trim().isNotEmpty, body: (_, set) => [
              WordsField(label: 'What you would bring', max: 4000, lines: 4, onChanged: (v) => set(() => pitch = v)),
              const Quiet('The originator reads this with your name.')],
            run: () async => made = await api.interest(i.id, pitch.trim()));
          if (!ok || !context.mounted) return;
          await openScreen(context, IdeaMatchScreen(matchId: made!.id));
          await reload();
        })])]);
  }
}

/// People who may fit, asked for only when the originator wants to see them.
class _Invite extends StatefulWidget {
  const _Invite(this.ideaId, {required this.api, required this.names, required this.reload});

  final String ideaId;
  final IdeaMarketApi api;
  final Names names;
  final Future<void> Function() reload;

  @override
  State<_Invite> createState() => _InviteState();
}

class _InviteState extends State<_Invite> {
  List<(String, String)>? _people;

  @override
  Widget build(BuildContext context) {
    final people = _people;
    return MoneySection(title: 'Find people to invite', lead: 'Found with your title, teaser and fields. The sealed text is '
      'not used, and an invitation shows only the public part.', children: [
        if (people == null) Buttons([RunButton(label: 'Look for people', run: () async {
          final found = await widget.api.builders(widget.ideaId);
          if (mounted) setState(() => _people = found);
        })]),
        if (people != null && people.isEmpty) const Text('Nobody fits yet. A clearer teaser or more fields can help.'),
        for (final (id, why) in people ?? const <(String, String)>[]) Column(key: ValueKey(id),
          crossAxisAlignment: CrossAxisAlignment.start, children: [
            NameText(names: widget.names, id: id, link: true),
            if (why.isNotEmpty) Quiet(why),
            FutureBuilder<String>(future: widget.names.of(id), builder: (context, snap) => RunButton(label: 'Invite',
              semanticLabel: 'Invite ${snap.data ?? Names.unknown}', run: () async {
                await widget.api.invite(widget.ideaId, id);
                if (!context.mounted) return;
                showAgoraSnack(context, 'Invitation sent.');
                setState(() => _people = [for (final p in _people!) if (p.$1 != id) p]);
                await widget.reload();
              })),
          ]),
      ]);
  }
}

class _Similar extends StatelessWidget {
  const _Similar(this.i, {required this.api, required this.reload});

  final Idea i;
  final IdeaMarketApi api;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final found = i.similar;
    final alike = objList(found?['similar']);
    const prefix = 'agora:idea:';
    return MoneySection(title: 'Similar ideas on Agora', glyph: 'search', children: [
      if (found != null) Text('${alike.isEmpty ? 'No similar teaser found.'
        : '${(number(found['novelty']) * 100).round()}% different from the closest teaser.'}'
        '${date(found['checked_at']) == null ? '' : ' Checked ${dateWords(date(found['checked_at']))}.'}')
      else if (!i.mine) const Text('The originator has not run this check.'),
      for (final x in alike) if (str(x['source']).startsWith(prefix)) Align(
        alignment: AlignmentDirectional.centerStart, child: TextButton(
          onPressed: () => openScreen(context, IdeaScreen(ideaId: str(x['source']).substring(prefix.length))),
          child: Text('${str(x['title'], 'Idea')} (${(number(x['score']) * 100).round()}% alike)')))
        else Text('${str(x['title'], 'Idea')} (${(number(x['score']) * 100).round()}% alike)'),
      const Quiet('An automatic comparison of the public teasers only. It is not a prior-art or patent search.'),
      if (i.mine && i.status != 'withdrawn') Buttons([RunButton(
        label: found == null ? 'Compare with other ideas' : 'Compare again', run: () async {
          await api.findSimilar(i.id);
          await reload();
        })]),
    ]);
  }
}
