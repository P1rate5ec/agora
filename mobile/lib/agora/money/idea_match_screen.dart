import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'deal_screen.dart';
import 'idea_screen.dart';
import 'idea_terms.dart';
import 'ideamarket_api.dart';
import 'ideamarket_words.dart';
import 'kit.dart';
import 'money_text.dart';
import 'paged_list.dart';

/// One originator and one builder: interest, terms, the agreement, and what comes after both have signed.
class IdeaMatchScreen extends StatelessWidget {
  const IdeaMatchScreen({super.key, required this.matchId});

  final String matchId;

  @override
  Widget build(BuildContext context) =>
    FeatureGate(feature: Feature.ideaMarket, title: 'Idea Market', child: _MatchPage(matchId));
}

class _MatchPage extends StatelessWidget {
  const _MatchPage(this.id);

  final String id;

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    final api = IdeaMarketApi(s.agora.http);
    final names = Names(s);
    return Scaffold(appBar: AppBar(title: const Text('Match')), body: PageLoader<(IdeaMatch, String)>(
      load: () async {
        final m = await api.match(id);
        return (m, await names.of(m.otherId));
      },
      builder: (context, data, reload) {
        final (m, found) = data;
        final other = found == Names.unknown ? m.owner ? 'the builder' : 'the originator' : found;
        final next = matchNext(m, other);
        final reads = m.reads;
        final times = integer(reads?['count']);
        final part = (m: m, api: api, reload: reload);
        void idea() => openScreen(context, IdeaScreen(ideaId: m.ideaId));
        return [
          MoneySection(children: [
            Semantics(header: true, child: Text(m.idea?.title ?? 'Idea', style: Theme.of(context).textTheme.titleLarge)),
            Wrap(children: [StateTag(matchStatus(m))]),
            NameText(names: names, id: m.otherId, before: m.owner ? 'Builder: ' : 'Originator: ', link: true),
          ]),
          NextCard(title: next.title, text: next.text, mine: matchYourTurn(m) && m.status != 'signed', children: [
            if (m.isOpen) _Answer(part),
            if (m.status == 'signed') Buttons([FilledButton(onPressed: idea,
              child: Text(m.owner ? 'Open your idea' : 'Read the full idea'))]),
          ]),
          if (m.status == 'signed' && m.terms?.amount != null) _payment(context, m, s.launchFeatures),
          if (m.status != 'signed' && (m.idea?.teaser ?? '').isNotEmpty)
            MoneySection(title: 'The teaser', children: [Text(m.idea!.teaser)]),
          if (m.pitch.isNotEmpty) MoneySection(title: m.owner ? 'What the builder would bring' : 'What you offered',
            children: [QuoteText(m.pitch), ReportContent('ideamarket:pitch', m.id, 'this offer', mine: !m.owner)]),
          if (m.isOpen || m.status == 'signed') _terms(context, part),
          if (m.status == 'accepted' || m.status == 'signed') _agreement(context, part),
          if (m.status == 'signed') _Overlap(part),
          MoneySection(title: 'Progress', children: [Timeline(matchPath(m)),
            if (reads != null) Fact('Opened by the builder', times == 0 ? 'Not yet'
              : '$times time${times == 1 ? '' : 's'}${date(reads['first_at']) == null ? ''
                : ', first ${timeWords(date(reads['first_at']))}'}'),
            if (m.status != 'signed') Buttons([TextButton(onPressed: idea, child: const Text('Open the idea'))]),
          ]),
          const HelpText(legalNotice),
        ];
      }));
  }

  Widget _payment(BuildContext context, IdeaMatch m, LaunchFeatures on) {
    final buyer = !m.owner;
    final deal = m.dealState == 'cancelled' || !on.isOn(Feature.escrow) ? null : m.dealId;
    return MoneySection(title: 'One-off payment', glyph: 'pay', children: [
      AmountLine(buyer ? 'From you to the originator' : 'From the builder to you',
        moneyText(m.terms!.amount!, m.terms!.currency), strong: true),
      if (!m.paymentsAvailable) const Text('Payments are not open yet. Your agreement stands, and the payment can be made '
        'later.')
      else if (paymentOver(m)) const Text('This payment is complete.')
      else OnTheWebsite(buyer ? 'You sign and pay for it on the Agora website, with the amount you both signed.'
        : 'The builder pays it on the Agora website. Set up your payout account there.'),
      if (deal != null) Buttons([OutlinedButton(onPressed: () => openScreen(context, DealScreen(dealId: deal)),
        child: const Text('See where it stands'))]),
    ]);
  }

  Widget _terms(BuildContext context, _Part part) {
    final m = part.m;
    return MoneySection(title: 'Terms', glyph: 'promise', children: [
      TermsList(m.terms),
      Quiet(m.status == 'signed' ? 'Signed by both. They cannot change here.'
        : 'Last set by ${m.termsByMe ? 'you' : 'the other side'}.'),
      if (m.status == 'proposed' || m.status == 'accepted') Buttons([OutlinedButton(
        child: const Text('Suggest other terms'), onPressed: () async {
          final draft = TermsDraft(m.terms);
          String? wrong() => switch (draft.read()) { final String s => s, _ => null };
          final ok = await askFirst(context, title: 'Suggest other terms', yes: 'Send these terms',
            no: 'Keep the current terms', ready: () => wrong() == null, body: (_, set) => [
              if (m.ownerSigned || m.builderSigned) const ProblemText('Someone has already signed. Changing the terms takes '
                'that signature back.'),
              TermsFields(draft, changed: () => set(() {})),
              if (wrong() case final String w) ProblemText(w),
            ], run: () => part.api.changeTerms(m.id, draft.read() as Json));
          if (ok && context.mounted) showAgoraSnack(context, 'New terms sent.');
          if (ok) await part.reload();
        })]),
    ]);
  }

  /// The exact text; its fingerprint goes with the signature, so nobody signs a text they did not see.
  Widget _agreement(BuildContext context, _Part part) {
    final m = part.m;
    String who(bool owner, bool signed) => m.owner == owner ? 'You have${signed ? '' : ' not'} signed.'
      : '${owner ? 'The originator' : 'The builder'} has${signed ? '' : ' not'} signed.';
    return MoneySection(title: 'Idea Agreement', glyph: 'write', children: [
      Text('${who(true, m.ownerSigned)} ${who(false, m.builderSigned)}'),
      QuoteText(m.agreement),
      if (m.status == 'accepted' && !m.iSigned) Buttons([FilledButton(child: const Text('Sign the agreement'),
        onPressed: () async {
          var read = false;
          final ok = await askFirst(context, title: 'Sign the agreement?', yes: 'Sign', ready: () => read,
            body: (_, set) => [
              const Text('When both have signed, the idea is opened to the builder. A signed agreement cannot be taken back '
                'here.'),
              CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
                value: read, onChanged: (v) => set(() => read = v ?? false),
                title: const Text('I have read this text and agree to it.')),
            ], run: () => part.api.sign(m.id, m.agreementSha));
          if (ok && context.mounted) showAgoraSnack(context, 'Signed.');
          // Also after a refusal: the text may have changed meanwhile.
          await part.reload();
        })]),
    ]);
  }
}

typedef _Part = ({IdeaMatch m, IdeaMarketApi api, Future<void> Function() reload});

/// Answers that fit the state: yes or no for the originator, an offer for an invited builder, stepping back.
class _Answer extends StatelessWidget {
  const _Answer(this.part);

  final _Part part;

  @override
  Widget build(BuildContext context) {
    final m = part.m, api = part.api;
    return Buttons([
      if (m.status == 'proposed' && m.owner) RunButton(label: 'Yes, go on to the agreement', primary: true,
        run: () async {
          try {
            await api.accept(m.id);
          } finally {
            await part.reload();
          }
        }),
      if (m.status == 'invited' && !m.owner) FilledButton(child: const Text('I am interested'), onPressed: () async {
        var pitch = '';
        final ok = await askFirst(context, title: 'What would you bring?', yes: 'Send the offer',
          ready: () => pitch.trim().isNotEmpty, body: (_, set) => [WordsField(label: 'What you would bring', max: 4000,
            lines: 4, onChanged: (v) => set(() => pitch = v))], run: () => api.interest(m.ideaId, pitch.trim()));
        if (ok) await part.reload();
      }),
      OutlinedButton(
        child: Text(m.owner ? switch (m.status) { 'invited' => 'Take the invitation back', 'proposed' => 'No, thank you',
          _ => 'Stop this match' } : m.status == 'invited' ? 'No, thank you' : 'Step back'),
        onPressed: () async {
          await askFirst(context, title: 'End this match?', yes: 'Yes, end it', no: 'Keep it', danger: true,
            body: (_, _) => [Text(m.owner ? 'This ends the match with this builder. Your idea stays sealed.'
              : 'This ends the match. Nothing you have signed so far counts.')],
            run: () => m.owner ? api.decline(m.id) : api.stepBack(m.id));
          await part.reload();
        }),
    ]);
  }
}

/// After both have signed: compare the idea with the builder's own earlier work, once.
class _Overlap extends StatelessWidget {
  const _Overlap(this.part);

  final _Part part;

  @override
  Widget build(BuildContext context) {
    final m = part.m;
    if (m.overlapCheck == 'done') {
      return MoneySection(title: 'Overlap with earlier work', children: [Text(overlapWords(m.overlap)),
        const Quiet('A hint from an AI model, not proof. The texts it read were erased.')]);
    }
    if (m.owner || !m.overlapAvailable) return const SizedBox.shrink();
    return MoneySection(title: 'Did you already work on this?', lead: 'Optional, and only once. An AI model compares notes '
      'you made before you read this idea with the idea, in a closed session, and answers one question: do they already '
      'describe the same core idea? You both see the answer; nobody sees your notes, and they are erased.', children: [
        if (m.overlapCheck == 'failed') const Text('The last try did not finish. You can try again.'),
        Buttons([OutlinedButton(child: const Text('Compare my earlier notes'), onPressed: () async {
          var notes = '';
          await askFirst(context, title: 'Your earlier notes', yes: 'Run the check',
            ready: () => notes.trim().isNotEmpty, body: (_, set) => [WordsField(label: 'Paste your notes', max: 20000,
              lines: 5, onChanged: (v) => set(() => notes = v))], run: () => part.api.overlap(m.id, notes.trim()));
          await part.reload();
        })]),
      ]);
  }
}
