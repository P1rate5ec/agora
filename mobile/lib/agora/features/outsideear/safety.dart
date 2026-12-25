import 'package:material_ui/material_ui.dart';

import '../../widgets/agora_glyph.dart';
import '../private/common.dart';
import 'client.dart';

/// Emergency text first, always. With [full], also what this is, what Agora checked and could not check, and who will
/// read the question: shown before anyone can write one.
class SafetyPanel extends StatelessWidget {
  const SafetyPanel({super.key, required this.crisis, required this.framing, this.full});

  final String crisis;
  final String framing;
  final EarResources? full;

  @override
  Widget build(BuildContext context) {
    final r = full;
    return Card(margin: const EdgeInsets.symmetric(vertical: 6),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: Theme.of(context).colorScheme.error, width: 2)),
      child: Padding(padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const AgoraGlyph('caution'), const SizedBox(width: 8),
            Expanded(child: Semantics(header: true, child: Text(r == null ? 'If you are not safe' : 'Read this first',
              style: Theme.of(context).textTheme.titleMedium)))]),
          const SizedBox(height: 8),
          Text(crisis, style: const TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          Text(framing),
          if (r != null) ...[
            More(title: 'Who will read your question', children: [Bullets([
              'Up to ${r.readersAtOnce} advisers at a time, and ${r.readersMax} at most, read exactly what you write before one of them answers. They see no name, not even a pen name.',
              'It reaches them after a random delay, so the time says nothing about you.',
              'If nobody has answered after ${r.searchDays} days we stop looking.',
              'When an adviser answers you talk under a name made up for this one conversation. It ends after ${r.conversationDays} days. The text is erased within ${r.erasedAfterDays} days of closing.',
              'Agora stores the text encrypted, but Agora runs the server and holds the key. This is not end-to-end encrypted.',
              'Staff see messages only if one of you reports the other and attaches them. Who you are stays hidden from them unless an administrator opens it for a serious reason, which is recorded.',
            ])]),
            More(title: 'What “no ties” means, and what we cannot see', children: [
              const Para('We check:'), Bullets(r.checked), const Para('We cannot see:'), Bullets(r.notChecked)]),
            const More(title: 'Protect yourself on this phone', children: [Bullets([
              'Do not use a work phone, or one that someone else can unlock.',
              'What you type is not saved until you send it. If you leave the screen, it is gone.',
              'Notifications only say “You have a private update”.',
              'Screenshots and the list of recent apps can show this screen. Close it when you are done.',
            ])]),
          ],
        ])));
  }
}
