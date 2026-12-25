/// A match and its terms in words, for each side. The same as the web's (web/src/components/ideamarket/words.ts).
library;

import 'ideamarket_api.dart';
import 'kit.dart' show PathState;
import 'money_text.dart';

const legalNotice = 'Ideas alone are generally not legally protectable. This is not legal advice.';

/// The web's note about patents (web/src/lib/api/ideamarket.ts, the server's PUBLIC_WARNING).
const publicWarning = 'Everyone on Agora can read the title, teaser, fields and offered terms. Making something about an '
  'invention public can end the chance of a patent on it, in many countries at once and for good; taking it down later '
  'does not undo that. If a patent is possible, talk to a patent attorney or your institution first. This is a general '
  'note, not legal advice. Confirm that you have read it to go on.';

String ideaStatus(String s) => const {'private': 'Private', 'sealed': 'Open', 'matched': 'Has a builder', 'withdrawn': 'Withdrawn'}[s] ?? s;

String matchStatus(IdeaMatch m) => switch (m.status) {
  'invited' => 'Invited',
  'proposed' => m.owner ? 'Wants to build' : 'Waiting for an answer',
  'accepted' => m.ownerSigned || m.builderSigned ? 'Half signed' : 'Agreeing on terms',
  'signed' => 'Signed',
  'declined' => m.owner ? 'You said no' : 'Declined',
  'withdrawn' => m.owner ? 'Builder stepped back' : 'You stepped back',
  _ => 'Ended',
};

bool paymentOver(IdeaMatch m) => const ['closed', 'released', 'settled'].contains(m.dealState);

bool matchYourTurn(IdeaMatch m) => switch (m.status) {
  'invited' => !m.owner,
  'proposed' => m.owner,
  'accepted' => !m.iSigned,
  'signed' => !m.owner && m.terms?.amount != null && m.paymentsAvailable
    && (m.dealId == null || const ['proposed', 'accepted'].contains(m.dealState)),
  _ => false,
};

({String title, String text}) matchNext(IdeaMatch m, String other) {
  final owner = m.owner;
  final until = m.expiresAt == null ? '' : ' This stays open until ${dateWords(m.expiresAt)}.';
  final (title, text) = switch (m.status) {
    'invited' => owner
      ? ('Waiting for $other', 'You invited $other to look at your teaser and terms. They cannot see the sealed idea.$until')
      : ('$other asks if you can build this', 'Read the teaser and the terms. If you are interested, say what you would '
          'bring. You do not see the sealed idea before both of you have signed.$until'),
    'proposed' => owner
      ? ('$other wants to build this', 'Read what they would bring. If you say yes, you both read and sign the Idea '
          'Agreement. They see your idea only after that.$until')
      : ('Waiting for $other', 'The originator reads your offer and says yes or no. You can still suggest other '
          'terms.$until'),
    'accepted' => m.iSigned
      ? ('Waiting for $other to sign', 'You have signed. The idea is opened to the builder when both signatures are '
          'there.$until')
      : ('Read the agreement and sign', '${(owner ? m.builderSigned : m.ownerSigned) ? '$other has already signed. ' : ''}'
          'Read the text below. If you want other terms, suggest them first: a change takes back every signature given so '
          'far.$until'),
    'signed' => ('Both of you have signed', owner
      ? '$other can now read your full idea. Every time it is opened is recorded here.'
      : 'The full idea is open to you. Use it only for what you agreed, and keep it confidential.'),
    'declined' => owner ? ('You said no', 'They can offer again only if you change the teaser.')
      : ('Not this time', 'The originator did not go on with this match. Nothing was signed.'),
    'withdrawn' => owner ? ('The builder stepped back', 'Nothing was signed. Your idea is still sealed.')
      : ('You stepped back', "Nothing was signed. You can offer again from the idea's page."),
    _ => ('This match has ended', 'It ran out of time or the idea was withdrawn before both had signed. The idea stayed '
      'sealed.'),
  };
  return (title: capital(title), text: capital(text));
}

List<(String, String, PathState)> matchPath(IdeaMatch m) {
  final at = const {'invited': 0, 'proposed': 1, 'accepted': 2, 'signed': 4}[m.status];
  if (at == null) return [(matchStatus(m), '', PathState.stopped)];
  final labels = ['Interest', 'Originator says yes', 'Both sign the agreement', 'The idea is opened',
    if (m.terms?.amount != null) 'One-off payment'];
  return [for (final (i, l) in labels.indexed) (l, '', i < at || (i == 4 && paymentOver(m)) ? PathState.done
    : i == at ? PathState.now : PathState.ahead)];
}

String _plain(double v) => v == v.roundToDouble() ? '${v.toInt()}' : '$v';

/// Terms in sentences.
List<String> termLines(IdeaTerms? t) => t == null ? const [] : [
  if (t.revenueShare > 0) '${_plain(t.revenueShare)}% of net revenue to the originator for ${t.years} '
    'year${t.years == 1 ? '' : 's'} from the first revenue'
    '${t.cap == null ? ', with no cap' : ', at most ${moneyText(t.cap!, t.currency)} in total'}',
  if (t.creditShare != null) '${t.creditShare}% of the credit for the result to the originator'
  else if (t.credit) 'The originator is named as the source of the idea',
  t.amount == null ? 'No one-off payment' : 'A one-off payment of ${moneyText(t.amount!, t.currency)} from the builder',
  if (t.note.isNotEmpty) t.note,
];

/// The terms of an idea in half a line.
String termsShort(IdeaTerms? t) => t == null ? '' : [
  t.revenueShare > 0 ? '${_plain(t.revenueShare)}% for ${t.years} years' : 'Credit only',
  if (t.amount != null) '${moneyText(t.amount!, t.currency)} once'].join(' · ');

/// The overlap check's answer: {question: "yes"/"no"...} or any short text.
String overlapWords(Object? overlap) {
  final flat = <String>[];
  void walk(Object? v) => switch (v) {
    String() => flat.add(v),
    bool() => flat.add(v ? 'yes' : 'no'),
    List() => v.forEach(walk),
    Map() => v.values.forEach(walk),
    _ => null,
  };
  walk(overlap is Map && overlap['answers'] != null ? overlap['answers'] : overlap);
  final first = flat.isEmpty ? '' : flat.first.trim();
  final l = first.toLowerCase();
  if (RegExp(r'^yes\b').hasMatch(l)) return "Yes: the builder's own work already describes the same core idea.";
  if (RegExp(r'^no\b').hasMatch(l)) return "No: the builder's own work does not describe the same core idea.";
  if (l.startsWith('cannot')) return 'The check could not tell.';
  return first.isEmpty ? 'The check gave no clear answer.' : first;
}
