import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../../widgets/parts.dart';
import '../private/common.dart';
import 'advise.dart';
import 'ask.dart';
import 'client.dart';
import 'conversation.dart';
import 'safety.dart';
import 'words.dart';

/// Outside Ear. The safety panel is always first; the form opens only after it.
class OutsideEarScreen extends StatelessWidget {
  const OutsideEarScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final ear = OutsideEarClient(AgoraScope.of(context).agora.http);
    return LoadedPage<(EarResources, List<EarRequest>, List<EarConversationRow>)>(
      module: 'outsideear', title: 'Outside Ear',
      load: () async {
        final (r, mine, talks) = await (ear.resources(), ear.requests(), ear.conversations()).wait;
        return (r, mine, talks);
      },
      builder: (context, data, reload) {
        final (r, mine, talks) = data;
        return [
          const Para('Private advice from a senior researcher with no ties we can find to your supervisor or institution.'),
          SafetyPanel(crisis: r.crisis, framing: r.framing, full: r),
          if (talks.isNotEmpty) Section(title: 'Conversations', children: [
            for (final c in talks) ListTile(contentPadding: EdgeInsets.zero,
              leading: const AgoraGlyph('ear'),
              title: Text(c.penName),
              subtitle: Text([c.role == 'requester' ? 'advises you' : 'asked you', c.topics,
                if (c.unread) 'New', c.open ? 'ends ${dayWords(c.endsOn)}' : 'Closed'].join(' · ')),
              onTap: () => push(context, EarConversationScreen(id: c.id), reload)),
          ]),
          Section(title: 'I need advice', children: [
            const Para('No adviser is told your name. What you write is what they see, so please read the box above before you start.'),
            FilledButton(onPressed: () => push(context, EarAskScreen(resources: r), reload),
              child: const Text('I have read it, ask a question')),
          ]),
          if (mine.isNotEmpty) Section(title: 'My questions', children: [
            for (final (i, q) in mine.indexed) ...[
              if (i > 0) const Divider(),
              _MyQuestion(key: ValueKey(q.id), question: q, ear: ear, reload: reload),
            ],
          ]),
          Section(title: 'I can advise', children: [
            const Para('For senior researchers: set yourself up and answer the questions waiting for you.'),
            OutlinedButton(onPressed: () => push(context, EarAdviseScreen(topics: r.topics), reload),
              child: const Text('Advising and questions for you')),
          ]),
        ];
      });
  }
}

class _MyQuestion extends StatefulWidget {
  const _MyQuestion({super.key, required this.question, required this.ear, required this.reload});

  final EarRequest question;
  final OutsideEarClient ear;
  final Future<void> Function() reload;

  @override
  State<_MyQuestion> createState() => _MyQuestionState();
}

class _MyQuestionState extends State<_MyQuestion> {
  Future<void> _confirm(String title, String body, String action, Future<void> Function() call) async {
    final done = await confirmAndRun(context, title: title, body: body, action: action, run: call, problem: earError);
    if (done) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.question;
    final (label, text) = requestStatus(r.status);
    final matched = r.status == 'matched';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 4, children: [
        Text(r.topics, style: const TextStyle(fontWeight: FontWeight.bold)), Tag(label)]),
      const SizedBox(height: 4),
      Text(r.status == 'matching' && r.searchUntil != null
        ? '$text We keep looking until ${dayWords(r.searchUntil)}. If this cannot wait, please do not wait for us.'
        : text),
      More(title: 'What you wrote on ${dayWords(r.askedOn)}', children: [Text(r.situation)]),
      Buttons([
        if (matched && r.conversationId != null) FilledButton(
          onPressed: () => push(context, EarConversationScreen(id: r.conversationId!), widget.reload),
          child: const Text('Open the conversation')),
        if (r.canAskAgain) OutlinedButton(
          onPressed: () => _confirm('Ask new advisers?',
            'Send the same question to advisers who have not seen it. The people you keep out stay the same.',
            'Ask again', () => widget.ear.askAgain(r.id)),
          child: const Text('Ask new advisers')),
        if (r.status == 'matching' || matched) TextButton(
          onPressed: () => _confirm(matched ? 'End the conversation?' : 'Withdraw this question?',
            matched ? 'The messages disappear for both of you and are erased within a week.' : 'Advisers no longer see it.',
            matched ? 'End it' : 'Withdraw', () => widget.ear.closeRequest(r.id)),
          child: Text(matched ? 'End it' : 'Withdraw')),
      ]),
    ]);
  }
}
