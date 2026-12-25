import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/features/outsideear/identifying.dart';

List<String> kinds(String t, [List<String> known = const []]) =>
  [for (final f in findIdentifying(t, known)) '${f.kind.name}:${f.text}'];

void main() {
  // The cases of web/src/lib/outsideear/__tests__/identifying.test.ts.
  for (final (text, found) in const [
    ('Dr. Jane Boss told me to stop.', 'name:Dr. Jane Boss'),
    ('My supervisor Müller wants my slot.', 'name:Müller'),
    ('Then Priya Raman took over the data.', 'name:Priya Raman'),
    ('I work at the University of Example on soil.', 'institution:University of Example'),
    ('The Smith Lab has eleven people.', 'institution:Smith Lab'),
    ('Everyone at EPFL knows.', 'institution:EPFL'),
    ('Write to me at a.b@uni.edu please', 'contact:a.b@uni.edu'),
    ('See www.example.org/people for it', 'contact:www.example.org/people'),
    ('My number is +1 416 555 0100.', 'contact:+1 416 555 0100'),
    ('It is 0000-0002-1825-0097 there', 'contact:0000-0002-1825-0097'),
    ('The meeting on 12 March 2026 went badly', 'date:12 March 2026'),
    ('It happened on 2026-03-12 again', 'date:2026-03-12'),
    ('The paper doi.org/10.1234/abc.55 is mine', 'reference:doi.org/10.1234/abc.55'),
    ('We called it “Bloom timing under warming” last year', 'reference:“Bloom timing under warming”'),
    ('I moved here from Lagos for this', 'place:Lagos'),
  ]) {
    test('flags: $text', () => check(kinds(text)).contains(found));
  }

  for (final text in const [
    'My supervisor wants to move me off my first-author paper and give it to a new postdoc.',
    'I am a PhD student. They said HR would not help. When I asked, it got worse.',
    'The PI said no. My contract ends soon and I do not know what to do. Should I leave?',
    'In March we agreed on the order. After that, nothing.',
  ]) {
    test('leaves ordinary sentences alone: $text', () => check(kinds(text)).isEmpty());
  }

  test("finds the writer's own name and the people they keep out, in any case", () {
    check(kinds('ask bose or ada about it', ['Ada Moreau', 'Dr S. Bose', 'uni.edu']))
      .deepEquals(['name:bose', 'name:ada']);
  });

  test('reports each stretch once, in order, and replaces exactly that stretch', () {
    const t = 'Dr. Jane Boss and Dr. Jane Boss again';
    final [a, b] = findIdentifying(t);
    check(neutralise(t, b)).equals('Dr. Jane Boss and someone again');
    check(neutralise(neutralise(t, b), a)).equals('someone and someone again');
    check(neutralise('changed meanwhile', a)).equals('changed meanwhile');
  });

  test('a known name with punctuation does not break the check', () {
    check(kinds('see (x+y)* there', ['(x+y)*'])).deepEquals(['name:(x+y)*']);
  });
}
