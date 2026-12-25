import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart';
import '../../services.dart';
import '../private/common.dart';
import 'actions.dart';
import 'client.dart';
import 'identifying.dart';
import 'safety.dart';
import 'words.dart';

/// One conversation, from either side. Days only: a time of day would show when the other person is at their desk.
class EarConversationScreen extends StatelessWidget {
  const EarConversationScreen({super.key, required this.id});

  final String id;

  @override
  Widget build(BuildContext context) {
    final ear = OutsideEarClient(AgoraScope.of(context).agora.http);
    return LoadedPage<EarConversation?>(
      module: 'outsideear', title: 'Private conversation',
      load: () async {
        try {
          return await ear.conversation(id);
        } on AgoraApiException catch (e) {
          if (e.statusCode == 404) return null;
          rethrow;
        }
      },
      builder: (context, c, reload) => c == null
        ? [const Section(title: 'Nothing here', children: [
            Para('This conversation has ended and was erased, or the link is wrong.')])]
        : [
            SafetyPanel(crisis: c.crisis, framing: c.framing),
            _Who(c: c),
            _Messages(c: c, ear: ear, reload: reload),
            ThanksSection(key: ValueKey('thanks ${c.thanksText != null}'), c: c, ear: ear, reload: reload),
            ReportSection(c: c, ear: ear, reload: reload),
            if (c.open) EndSection(c: c, ear: ear, reload: reload),
          ]);
  }
}

class _Who extends StatelessWidget {
  const _Who({required this.c});

  final EarConversation c;

  @override
  Widget build(BuildContext context) => Section(title: c.other.penName, children: [
    Para('${c.asker ? '${c.other.penName} is your adviser.' : '${c.other.penName} asked for your advice.'} '
      'They see you as ${c.you.penName}.'),
    if (c.other.basis.isNotEmpty || c.other.badges.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 8),
      child: Wrap(spacing: 8, runSpacing: 4, children: [
        if (c.other.basis.isNotEmpty) Tag(c.other.basis),
        for (final b in c.other.badges) Tag(b),
      ])),
    if (c.topics.isNotEmpty) Hint(c.topics),
    Hint('${c.open ? 'Ends ${dayWords(c.endsOn)}. Messages show the day only, and notifications arrive a little late, so neither of you can tell when the other is online.' : 'This conversation is over.'} '
      'Blocking someone on Agora does nothing here, so that it cannot reveal who anyone is. To stop, end the conversation below.'),
  ]);
}

class _Messages extends StatefulWidget {
  const _Messages({required this.c, required this.ear, required this.reload});

  final EarConversation c;
  final OutsideEarClient ear;
  final Future<void> Function() reload;

  @override
  State<_Messages> createState() => _MessagesState();
}

class _MessagesState extends State<_Messages> with Busy {
  final _body = TextEditingController();
  bool _sure = false;
  String _myName = '';
  bool _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    unawaited(_loadName());
  }

  Future<void> _loadName() async {
    try {
      final me = await AgoraScope.of(context).agora.myProfile();
      if (mounted) setState(() => _myName = me.displayName);
    } catch (_) {
      // The rest of the check does not need it.
    }
  }

  @override
  void dispose() {
    _body.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final text = _body.text.trim();
    if (text.isEmpty) return;
    if (!_sure && findIdentifying(_body.text, [_myName]).isNotEmpty) return setState(() => _sure = true);
    var closed = false;
    final sent = await run(() => widget.ear.send(widget.c.id, text), words: (e) {
      closed = e is AgoraApiException && e.statusCode == 409 && e.message == 'conversation closed';
      return earError(e);
    });
    if (sent) {
      _body.clear();
      _sure = false;
    }
    if (sent || closed) await widget.reload();
  }

  Widget _bubble(String who, String text, bool mine) {
    final colors = Theme.of(context).colorScheme;
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: Align(
      alignment: mine ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
      child: FractionallySizedBox(widthFactor: 0.9, child: MergeSemantics(child: Container(
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(color: mine ? colors.secondaryContainer : colors.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(10)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(who, style: Theme.of(context).textTheme.labelMedium
            ?.copyWith(color: mine ? colors.onSecondaryContainer : colors.onSurface)),
          Text(text, style: TextStyle(color: mine ? colors.onSecondaryContainer : colors.onSurface)),
        ]))))));
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    if (!c.open) {
      return Section(title: 'Closed', children: [Para('The messages are gone from both screens'
        '${c.erasedOn == null ? '' : ' and are erased by ${dayWords(c.erasedOn)}'}.')]);
    }
    return KeepTyped(typed: () => _body.text.trim().isNotEmpty, child: Section(title: 'Messages', children: [
      _bubble(c.asker ? 'Your question' : 'Their question', c.situation, c.asker),
      for (final m in c.messages) _bubble(
        '${m.author == c.you.pid ? 'You' : c.other.penName} · ${dayWords(m.sentOn)}', m.body, m.author == c.you.pid),
      PrivateField(controller: _body, label: 'Message', lines: 3, max: 4000,
        onChanged: (_) => setState(() => _sure = false)),
      IdentifyingHelper(controller: _body, known: [_myName], onChanged: () => setState(() => _sure = false)),
      if (_sure) const Para('This may show who you or others are. Send it as it is?'),
      Buttons([
        FilledButton(onPressed: busy || _body.text.trim().isEmpty ? null : _send,
          child: Text(busy ? 'Sending…' : _sure ? 'Send it anyway' : 'Send')),
        TextButton(onPressed: () => widget.reload(), child: const Text('Check for new messages')),
      ]),
      Problem(problem),
    ]));
  }
}
