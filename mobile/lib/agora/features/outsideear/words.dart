import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart';
import '../private/common.dart';
import 'identifying.dart';

/// The words of web/src/lib/outsideear/words.ts.
(String label, String text) requestStatus(String status) => switch (status) {
  'matching' => ('Looking', 'We are showing your question to up to three advisers at a time. We never tell you who, or how many said no.'),
  'matched' => ('Answered', 'An adviser took your question. The conversation is open.'),
  'no_match' => ('Nobody found', 'We could not find an adviser this time. You can ask again, or name fewer people if that is safe for you.'),
  _ => ('Closed', 'This question is closed. Its text is erased within a week.'),
};

const reportReasons = [
  ('harassment', 'Harassment or threats'), ('self_harm', "I am worried about this person's safety"),
  ('violence', 'Danger to someone else'), ('sexual', 'Sexual content or advances'), ('hate', 'Hate'),
  ('impersonation', 'Not who they say they are'), ('scam', 'Asking for money or favours'), ('spam', 'Spam'),
  ('other', 'Something else'),
];

String earError(Object e) => e is AgoraApiException && e.statusCode == 404
  ? 'This is no longer available.' : serverWords(e);

/// Lists details that could identify someone, with a button to replace each. Checked on the phone: nothing is sent.
class IdentifyingHelper extends StatelessWidget {
  const IdentifyingHelper({super.key, required this.controller, required this.known, required this.onChanged});

  final TextEditingController controller;
  final List<String> known;
  final VoidCallback onChanged;

  static const _shown = 8;

  @override
  Widget build(BuildContext context) {
    final flags = findIdentifying(controller.text, known);
    if (flags.isEmpty) return const SizedBox.shrink();
    return Padding(padding: const EdgeInsets.only(bottom: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(liveRegion: true, child: Text(
          '${flags.length == 1 ? 'One detail' : '${flags.length} details'} could identify you or someone else.',
          style: const TextStyle(fontWeight: FontWeight.bold))),
        const Hint('Checked on this phone only.'),
        for (final f in flags.take(_shown)) Padding(padding: const EdgeInsets.only(bottom: 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('“${f.text}”: ${f.kind.label}'),
            OutlinedButton(onPressed: () {
              final next = neutralise(controller.text, f);
              controller.value = TextEditingValue(text: next,
                selection: TextSelection.collapsed(offset: next.length));
              onChanged();
            }, child: Text('Use “${f.kind.neutral}”', semanticsLabel: 'Replace ${f.text} with ${f.kind.neutral}')),
          ])),
        if (flags.length > _shown) Hint('and ${flags.length - _shown} more below these'),
      ]));
  }
}
