import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'cold_read_api.dart';
import 'cold_read_mine.dart';
import 'cold_read_reader.dart';
import 'feature_parts.dart';

/// Cold Read: a stranger reads an abstract for one minute and says what they understood.
class ColdReadScreen extends StatelessWidget {
  const ColdReadScreen({super.key, this.initialTab = 0});

  final int initialTab;

  @override
  Widget build(BuildContext context) => ToolTabs(title: 'Cold Read', initial: initialTab, tabs: const [
    ('Read for others', _ReadTab()), ('My abstracts', MyAbstractsTab())]);
}

class _ReadTab extends StatelessWidget {
  const _ReadTab();

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    final api = s.features.coldRead;
    return AgoraLoader<(ColdReadMe, List<ReadInvitation>)>(load: () async => (await api.me(), await api.invitations()),
      builder: (context, data, reload) {
        final (me, invitations) = data;
        Future<void> read(Future<ColdReadOpen> Function() get) async {
          ColdReadOpen? open;
          if (await act(context, () async => open = await get()) && context.mounted) {
            final said = await openScreen<String>(context, ColdReadReader(read: open!));
            if (said != null && context.mounted) showAgoraSnack(context, said);
          }
          // Also after a failure: it may have expired, or it did open and only the answer got lost on the way.
          if (context.mounted) await reload();
        }
        Future<void> pass(ReadInvitation i, String title, String action) async {
          if (await confirmAndRun(context, title: title, action: action, run: () async {
            await api.decline(i.id);
            await ColdReadDrafts(s.store).forget(i.id);
          })) {
            await reload();
          }
        }
        final spent = me.readsLeftToday == 0;
        return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.symmetric(vertical: 6),
          children: [
            if (invitations.isEmpty) EmptyNote(title: 'Nothing to read right now', text: me.volunteer
              ? 'We will tell you when someone needs a reader.'
              : 'Say below that you would like to read, and invitations show up here.'),
            for (final i in invitations) if (i.opened) Panel(
              title: i.secondsLeft > 0 ? 'You are in the middle of a read' : 'Tell the author what you understood',
              children: [
                Text(i.secondsLeft > 0 ? 'The clock is still running.' : i.answerDeadline == null ? 'Your minute is over.'
                  : 'Your minute is over. You can answer until ${dayTimeText(context, i.answerDeadline)}.'),
                Buttons([
                  BusyButton(i.secondsLeft > 0 ? 'Go on reading' : 'Answer the four questions', look: ButtonLook.filled,
                    onPressed: () => read(() => api.resume(i.id))),
                  TextButton(child: const Text('Leave it'), onPressed: () => pass(i, 'Leave without answering?', 'Leave')),
                ]),
              ]) else Panel(title: 'Someone needs a fresh pair of eyes', children: [
                const Text('You see an unpublished abstract once, for 60 seconds. Then it is gone, and you answer four '
                  'short questions from memory. It is shared in confidence: please do not copy or discuss it.'),
                if (i.expiresAt != null) Quiet('Open until ${dayTimeText(context, i.expiresAt)}'),
                if (spent) const Quiet('You have read enough for today. This one waits until tomorrow.'),
                Buttons([
                  FilledButton(onPressed: spent ? null : () async {
                    if (await confirmAndRun(context, run: () async {}, title: 'Ready to read?', action: 'Start', body: 'The 60 seconds '
                        'start right away, and you can open it only once. By starting you agree to keep it confidential.')) {
                      await read(() => api.open(i.id));
                    }
                  }, child: const Text('Read it now')),
                  TextButton(child: const Text('No thanks'),
                    onPressed: () => pass(i, 'Pass this one to someone else?', 'Pass it on')),
                ]),
              ]),
            const SectionTitle('Reading for others'),
            SwitchListTile(key: const Key('cold-volunteer'), value: me.volunteer,
              title: const Text('Ask me to read abstracts'), subtitle: const Text('Now and then, one minute each. You '
                'never learn whose it is, and they never learn it was you.'),
              onChanged: (v) async {
                if (await act(context, () => api.volunteer(v), done: v ? 'You can be asked to read.'
                    : 'You will not be asked to read.')) {
                  await reload();
                }
              }),
            HelpText([if (me.readsGiven > 0) 'You have read ${me.readsGiven}'
              '${me.helpfulReads > 0 ? ', and ${me.helpfulReads} helped an author' : ''}.',
              'Your next abstract gets ${countOf(me.readersNext, 'reader', 'readers')}'
              '${me.readersNext < 5 ? '. Each one you read adds another, up to 5.' : ', the most there is.'}'].join(' ')),
          ]);
      });
  }
}
