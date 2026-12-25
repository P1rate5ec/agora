import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/parts.dart';
import '../private/common.dart';
import 'client.dart';
import 'conversation.dart';
import 'words.dart';

/// Everything for people who advise: the questions waiting for them, their pen name and settings.
class EarAdviseScreen extends StatelessWidget {
  const EarAdviseScreen({super.key, required this.topics});

  final List<String> topics;

  @override
  Widget build(BuildContext context) {
    final ear = OutsideEarClient(AgoraScope.of(context).agora.http);
    return LoadedPage<(EarAdviser?, EarPenName?, List<EarOffer>)>(
      module: 'outsideear', title: 'Advising',
      load: () async {
        final (adviser, pen, offers) = await (ear.adviser(), ear.penName(), ear.offers()).wait;
        return (adviser, pen, offers);
      },
      builder: (context, data, reload) {
        final (adviser, pen, offers) = data;
        return [
          if (adviser != null) Section(title: 'Questions for you', children: [
            if (offers.isEmpty)
              const Para('Nothing waiting. We tell you when someone’s question fits your topics.')
            else ...[
              const Hint('Someone trusts strangers with this. Do not try to work out who they are, and do not share or repeat it. If you think you know them or anyone involved, pass.'),
              for (final (i, o) in offers.indexed) ...[
                if (i > 0) const Divider(),
                _Offer(key: ValueKey(o.id), offer: o, ear: ear, reload: reload),
              ],
            ],
          ]),
          _Setup(key: ValueKey('setup ${adviser == null} ${pen?.name}'), topics: topics, adviser: adviser, pen: pen,
            ear: ear, reload: reload),
        ];
      });
  }
}

class _Offer extends StatefulWidget {
  const _Offer({super.key, required this.offer, required this.ear, required this.reload});

  final EarOffer offer;
  final OutsideEarClient ear;
  final Future<void> Function() reload;

  @override
  State<_Offer> createState() => _OfferState();
}

class _OfferState extends State<_Offer> with Busy {
  Future<void> _accept() async {
    String? talk;
    final done = await run(() async => talk = await widget.ear.respond(widget.offer.id, true),
      words: (e) => earError(e) == 'This is no longer available.'
        ? 'This question is no longer open. Someone else may have taken it.' : earError(e));
    if (!done || !mounted) return;
    if (talk != null) await push(context, EarConversationScreen(id: talk!));
    await widget.reload();
  }

  Future<void> _pass() async {
    final done = await confirmAndRun(context, title: 'Pass on this one?',
      body: 'They are not told, and you will not see it again.', action: 'Pass',
      run: () => widget.ear.respond(widget.offer.id, false), problem: earError);
    if (done) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final o = widget.offer;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(o.topics, style: const TextStyle(fontWeight: FontWeight.bold)),
      const SizedBox(height: 4),
      Text(o.situation),
      if (o.answerBy != null) Hint('Open until ${dayWords(o.answerBy)}. Others may be reading it too; the first to accept takes it.'),
      Buttons([
        FilledButton(onPressed: busy ? null : _accept, child: Text(busy ? 'Working…' : 'I can help')),
        TextButton(onPressed: busy ? null : _pass, child: const Text('Pass')),
      ]),
      Problem(problem),
    ]);
  }
}

class _Setup extends StatefulWidget {
  const _Setup({super.key, required this.topics, required this.adviser, required this.pen, required this.ear,
    required this.reload});

  final List<String> topics;
  final EarAdviser? adviser;
  final EarPenName? pen;
  final OutsideEarClient ear;
  final Future<void> Function() reload;

  @override
  State<_Setup> createState() => _SetupState();
}

class _SetupState extends State<_Setup> with Busy {
  late final _name = TextEditingController(text: widget.pen?.name ?? '');
  late final _picked = {...?widget.adviser?.topics};
  late int _capacity = widget.adviser?.monthlyCapacity ?? 2;
  late bool _active = widget.adviser?.active ?? true;

  static final _penName = RegExp(r'^[A-Za-z0-9][A-Za-z0-9 _.\-]{2,59}$');

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final name = _name.text.trim();
    if (!_penName.hasMatch(name)) {
      return setState(() => problem = 'A pen name is 3 to 60 letters, digits, spaces, dots, dashes or underscores.');
    }
    if (_picked.isEmpty) return setState(() => problem = 'Choose at least one topic.');
    final done = await run(() async {
      final pen = widget.pen;
      if (pen == null || !pen.enabled || pen.name != name) await widget.ear.savePenName(name, pen);
      await widget.ear.saveAdviser(topics: _picked.toList(), capacity: _capacity, active: _active);
    }, words: earError);
    if (!done || !mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Saved.')));
    await widget.reload();
  }

  Future<void> _stop() async {
    final done = await confirmAndRun(context, title: 'Stop advising?',
      body: 'Remove yourself as an adviser. Open conversations stay open until they end.', action: 'Stop',
      run: widget.ear.leaveAdvising, problem: earError);
    if (done) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.adviser;
    final all = [...widget.topics, for (final t in _picked) if (!widget.topics.contains(t)) t];
    return Section(title: a == null ? 'Become an adviser' : 'Your adviser settings', children: [
      const Hint('For faculty, staff scientists and senior people in industry. You answer junior researchers outside your own circle, as yourself but under a pen name. You are a peer, not a lawyer or counsellor, and you cannot promise to act for anyone.'),
      if (a != null) Para('${a.verified ? 'Seniority checked.' : 'Seniority not checked.'} ${a.basis}.'
        '${a.verified ? '' : ' Most people ask only checked advisers, so you may wait long. Ask Agora support to check your career stage, or sign in with ORCID and import your publications.'}'),
      PrivateField(controller: _name, label: 'Pen name', max: 60,
        help: 'The person you advise sees this, never your real name. It is the same pen name everywhere on Agora.'),
      Semantics(header: true, child: const Text('Topics you can help with')),
      for (final t in all) CheckboxListTile(contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading, title: Text(t), value: _picked.contains(t),
        onChanged: (v) => setState(() => v == true ? _picked.add(t) : _picked.remove(t))),
      const Text('New conversations a month'),
      Row(children: [
        IconButton(tooltip: 'Fewer a month', icon: const Icon(Icons.remove),
          onPressed: _capacity <= 1 ? null : () => setState(() => _capacity--)),
        Semantics(liveRegion: true, child: Text('$_capacity', style: Theme.of(context).textTheme.titleMedium)),
        IconButton(tooltip: 'More a month', icon: const Icon(Icons.add),
          onPressed: _capacity >= 20 ? null : () => setState(() => _capacity++)),
      ]),
      if (a != null) Hint('${a.usedThisMonth} started this month.'),
      SwitchListTile(contentPadding: EdgeInsets.zero, value: _active, onChanged: (v) => setState(() => _active = v),
        title: const Text('Send me questions'),
        subtitle: const Text('Off: questions waiting for you go to someone else. Open conversations stay open.')),
      Buttons([
        FilledButton(onPressed: busy ? null : _save,
          child: Text(busy ? 'Saving…' : a == null ? 'Offer to advise' : 'Save')),
        if (a != null) TextButton(onPressed: busy ? null : _stop, child: const Text('Stop advising')),
      ]),
      Problem(problem),
    ]);
  }
}
