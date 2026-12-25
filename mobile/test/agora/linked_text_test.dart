import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/widgets/linked_text.dart';
import 'package:zulip/agora/widgets/parts.dart';

import '../model/binding.dart';

List<String> _links(String text) => [for (final p in splitLinks(text)) if (p.uri != null) p.text];

void main() {
  TestZulipBinding.ensureInitialized();

  test('http and https addresses only, without the punctuation around them', () {
    check(_links('See https://a.example/x. Or (http://b.example/y_(z)), ok?'))
      .deepEquals(['https://a.example/x', 'http://b.example/y_(z)']);
    check(_links('javascript:alert(1) file:///etc/x mailto:a@b.example intent://x tel:1 ftp://a.example'))
      .isEmpty();
    check(_links('https://bank.example@other.example/ and https:// alone')).isEmpty();
    const text = 'a https://a.example/x, b';
    check([for (final p in splitLinks(text)) p.text].join()).equals(text);
  });

  test('an address followed by thousands of brackets costs no more than its length', () {
    final text = 'https://a.co/${')' * 100000}';
    final watch = Stopwatch()..start();
    check(_links(text)).deepEquals(['https://a.co/']);
    check(watch.elapsedMilliseconds).isLessThan(2000);
    check(_links('[see https://a.example/a[1]] ok')).deepEquals(['https://a.example/a[1]']);
  });

  testWidgets('a tap opens the address outside the app; a failure is said', (tester) async {
    addTearDown(testBinding.reset);
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: Column(crossAxisAlignment: CrossAxisAlignment.start,
      children: [LinkedText('https://post.example/a'), ReadText('https://question.example/b')]))));
    await tester.tapOnText(find.textRange.ofSubstring('https://post.example/a'));
    await tester.pumpAndSettle();
    testBinding.launchUrlResult = false;
    await tester.tapAt(tester.getTopLeft(find.byType(SelectableText)) + const Offset(20, 10));
    await tester.pumpAndSettle();
    check([for (final c in testBinding.takeLaunchUrlCalls()) '${c.url}'])
      .deepEquals(['https://post.example/a', 'https://question.example/b']);
    expect(find.text('Could not open the link.'), findsOneWidget);
  });
}
