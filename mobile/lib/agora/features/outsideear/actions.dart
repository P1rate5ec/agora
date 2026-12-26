import 'package:material_ui/material_ui.dart';

import '../../widgets/parts.dart';
import '../../widgets/report_content.dart';
import '../private/common.dart';
import 'client.dart';
import 'words.dart';

const _profileMin = 40;

/// A private thank-you, and the separate, two-sided choice to show it on the adviser's profile.
class ThanksSection extends StatefulWidget {
  const ThanksSection({super.key, required this.c, required this.ear, required this.reload});

  final EarConversation c;
  final OutsideEarClient ear;
  final Future<void> Function() reload;

  @override
  State<ThanksSection> createState() => _ThanksSectionState();
}

class _ThanksSectionState extends State<ThanksSection> with Busy {
  final _text = TextEditingController();
  bool _profile = false, _ack = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final sent = await run(() => widget.ear.thank(widget.c.id, text: _text.text.trim(), onProfile: _profile,
      ack: _profile && _ack), words: earError);
    if (sent) await widget.reload();
  }

  Future<void> _keepPrivate() async {
    final done = await run(() => widget.ear.answerProfileThanks(widget.c.id, false), words: earError);
    if (done) await widget.reload();
  }

  Future<void> _accept() async {
    final done = await confirmAndRun(context, title: 'Show both names?',
      body: 'This cannot be undone: you will each know who the other is.', action: 'Yes, show both names',
      run: () => widget.ear.answerProfileThanks(widget.c.id, true), problem: earError);
    if (done) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final text = c.thanksText;
    if (text != null) {
      final p = c.thanksProfile;
      return Section(title: c.asker ? 'Your thank-you' : 'They said thank you', children: [
        Para(text),
        if (!c.asker && p == 'asked') ...[
          const Para('They offer to put this on your profile. That would show each of you who the other is: your real names, to each other. If you make the thank-you visible, everyone who can see your profile sees their name too. It does not mention Outside Ear.'),
          Buttons([
            FilledButton(onPressed: busy ? null : _accept, child: const Text('Accept, and show who we are')),
            OutlinedButton(onPressed: busy ? null : _keepPrivate, child: const Text('Keep it private')),
          ]),
          const Hint('They are not told if you keep it private.'),
        ],
        if (c.asker && p == 'asked') const Hint('You offered it for their profile. Nothing is shown to anyone unless your adviser agrees.'),
        if (p == 'done') Hint(c.asker ? 'Your adviser agreed. You each know who the other is now.'
          : 'It is among the thank-yous you received, where you choose if your profile shows it.'),
        ReportContent('outsideear:thanks', c.thanksId, 'this thank-you', mine: c.asker),
        Problem(problem),
      ]);
    }
    if (!c.asker) return const SizedBox.shrink();
    final short = _profile && _text.text.trim().length < _profileMin;
    return Section(children: [More(title: 'Say thank you', children: [
      PrivateField(controller: _text, label: 'Your note', lines: 3, max: 1000,
        help: 'Only your adviser sees it, under your name here. You can send one.', onChanged: (_) => setState(() {})),
      CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
        title: const Text('Also offer it for their Agora profile'), value: _profile,
        onChanged: (v) => setState(() { _profile = v ?? false; _ack = false; })),
      if (_profile) ...[
        const Para('This gives up your anonymity. If your adviser agrees, they see your real name, and so can everyone who sees the thank-you on their profile, including people you kept out. It cannot be undone.'),
        CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
          title: const Text('I understand that this shows who I am'), value: _ack,
          onChanged: (v) => setState(() => _ack = v ?? false)),
        if (short) const Hint('Say what the help was, in at least $_profileMin characters. Do not mention Outside Ear or what it was about.'),
      ],
      Buttons([FilledButton(
        onPressed: busy || _text.text.trim().isEmpty || short || (_profile && !_ack) ? null : _send,
        child: Text(busy ? 'Sending…' : 'Send thank-you'))]),
      Problem(problem),
    ])]);
  }
}

/// Report the other person. Says who sees what, before anything is sent.
class ReportSection extends StatefulWidget {
  const ReportSection({super.key, required this.c, required this.ear, required this.reload});

  final EarConversation c;
  final OutsideEarClient ear;
  final Future<void> Function() reload;

  @override
  State<ReportSection> createState() => _ReportSectionState();
}

class _ReportSectionState extends State<ReportSection> with Busy {
  final _note = TextEditingController();
  String _reason = 'harassment';
  bool _attach = false, _end = true, _sent = false;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final sent = await run(() => widget.ear.report(widget.c.id, reason: _reason, note: _note.text.trim(),
      includeMessages: _attach, close: widget.c.open && _end), words: earError);
    if (!sent || !mounted) return;
    setState(() => _sent = true);
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final name = c.other.penName;
    return Section(children: [More(title: 'Report $name', children: [
      if (_sent) Semantics(liveRegion: true,
        child: Text('Thank you. Staff will look at it. $name is not told that you reported them.'))
      else ...[
        Para('Staff see your reason, your note and, if you attach them, the messages. They do not see who you are. '
          '${c.asker ? 'They do see which account your adviser has.' : 'The account of the person who asked stays hidden too; an administrator can open it only for a serious reason, such as danger to someone, and that is recorded.'}'),
        const Text('What is wrong'),
        RadioGroup<String>(groupValue: _reason, onChanged: (v) => setState(() => _reason = v ?? _reason),
          child: Column(children: [
            for (final (value, label) in reportReasons)
              RadioListTile<String>(contentPadding: EdgeInsets.zero, value: value, title: Text(label)),
          ])),
        if (_reason == 'self_harm') const Para('If someone is in danger now, contact local emergency services yourself if you can. Agora staff may not read this in time.'),
        PrivateField(controller: _note, label: 'Note for staff (optional)', lines: 3, max: 2000,
          help: 'Leave out anything that shows who you are.'),
        CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
          title: const Text('Attach the messages (yours too). Without them staff often cannot act.'),
          value: _attach, onChanged: (v) => setState(() => _attach = v ?? false)),
        if (c.open) CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
          title: const Text('End the conversation as well'), value: _end,
          onChanged: (v) => setState(() => _end = v ?? false)),
        Buttons([FilledButton(onPressed: busy ? null : _send, child: Text(busy ? 'Sending…' : 'Send report'))]),
        Problem(problem),
      ],
    ])]);
  }
}

class EndSection extends StatefulWidget {
  const EndSection({super.key, required this.c, required this.ear, required this.reload});

  final EarConversation c;
  final OutsideEarClient ear;
  final Future<void> Function() reload;

  @override
  State<EndSection> createState() => _EndSectionState();
}

class _EndSectionState extends State<EndSection> {
  bool _avoid = false;

  @override
  Widget build(BuildContext context) => Section(title: 'End the conversation', children: [
    Para('The messages disappear from both screens at once and are erased within a week. ${widget.c.other.penName} sees only that it is closed. Copy what you want to keep first.'),
    CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
      title: const Text('Never match me with this person again'), value: _avoid,
      onChanged: (v) => setState(() => _avoid = v ?? false)),
    Buttons([OutlinedButton(onPressed: () async {
      final done = await confirmAndRun(context, title: 'End it for both of you?', action: 'End it', danger: true,
        run: () => widget.ear.close(widget.c.id, avoid: _avoid), problem: earError);
      if (done) await widget.reload();
    }, child: const Text('End conversation'))]),
  ]);
}
