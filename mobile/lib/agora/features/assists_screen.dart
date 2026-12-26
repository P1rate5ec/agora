/// Assists on the phone: answer what you received, write a thank-you, follow the ones you wrote.
library;

import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'assist_form.dart';
import 'assists_client.dart';

AssistsClient _client(BuildContext context) => AssistsClient(AgoraScope.of(context).features.http);

const _statusWords = {'pending': 'Waiting for an answer', 'accepted': 'Accepted', 'declined': 'Declined',
  'withdrawn': 'Withdrawn'};

/// Runs [action], then [after] whatever happened (the other side may have changed the row meanwhile).
Future<void> _run(BuildContext context, Future<void> Function() action, String done,
    Future<void> Function() after) async {
  try {
    await action();
    if (context.mounted) showAgoraSnack(context, done);
  } catch (e) {
    if (context.mounted) showAgoraError(context, e);
  }
  await after();
}

/// Asks whether the text is still what was sealed, and says so in words.
Future<void> checkSeal(BuildContext context, String id) async {
  try {
    final proof = await _client(context).verify(id);
    if (!context.mounted) return;
    final sealedAt = DateTime.tryParse('${proof['sealed_at'] ?? ''}');
    await showDialog<void>(context: context, builder: (c) => AlertDialog(
      title: Text(proof['ok'] == true ? 'Unaltered' : 'Does not match its seal'),
      content: Text(proof['ok'] != true ? 'Do not rely on this text. Please report it to support.'
        : 'What Agora shows is the text that was sealed'
          '${sealedAt == null ? '. No time stamp is available for it.' : ' on ${dayText(sealedAt)}.'}'),
      actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Close'))]));
  } catch (e) {
    if (context.mounted) showAgoraError(context, e);
  }
}

class AssistsScreen extends StatefulWidget {
  /// [to] opens the writing tab for that person.
  const AssistsScreen({super.key, this.to});

  final Person? to;

  @override
  State<AssistsScreen> createState() => _AssistsScreenState();
}

class _AssistsScreenState extends State<AssistsScreen> with SingleTickerProviderStateMixin {
  late final _tabs = TabController(length: 3, vsync: this, initialIndex: widget.to == null ? 0 : 1);
  int _form = 0;
  int _written = 0;

  @override
  void dispose() {
    _tabs.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Assists'), bottom: TabBar(controller: _tabs,
      tabs: const [Tab(text: 'Received'), Tab(text: 'Write'), Tab(text: 'Written')])),
    body: TabBarView(controller: _tabs, children: [
      const _Box(received: true),
      AssistForm(key: ValueKey(_form), to: _form == 0 ? widget.to : null, onDone: () {
        showAgoraSnack(context, 'Sent. They decide whether it shows on their profile.');
        setState(() { _form++; _written++; });
        _tabs.animateTo(2);
      }),
      _Box(key: ValueKey(_written), received: false),
    ]));
}

class _Box extends StatefulWidget {
  const _Box({super.key, required this.received});

  final bool received;

  @override
  State<_Box> createState() => _BoxState();
}

class _BoxState extends State<_Box> {
  int _limit = assistsPage;

  @override
  Widget build(BuildContext context) {
    final c = _client(context);
    return AgoraLoader<List<Assist>>(
      load: () => widget.received ? c.received(limit: _limit) : c.given(limit: _limit),
      builder: (context, rows, reload) {
        if (rows.isEmpty) {
          return emptyList(widget.received ? 'No thank-yous yet. They appear here when someone writes one for you.'
            : 'You have not thanked anyone yet.');
        }
        return ListView(children: [
          for (final a in rows) widget.received ? _Received(a, reload) : _Written(a, reload),
          // The server gives at most 100 at once.
          if (rows.length == _limit && _limit < 100) TextButton(onPressed: () {
            _limit += assistsPage;
            reload();
          }, child: const Text('Load more')),
        ]);
      });
  }
}

class _Words extends StatelessWidget {
  const _Words(this.who, this.a);

  final String who;
  final Assist a;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    Text(who, style: Theme.of(context).textTheme.titleSmall),
    HelpText('${assistKindLabel(a.kind)} · ${dayText(a.createdAt)} · ${_statusWords[a.status] ?? a.status}'
      '${a.edited ? ' · corrected' : ''}', padding: const EdgeInsets.symmetric(vertical: 4)),
    if (a.status == 'withdrawn') const Text('You withdrew this. Its words were erased.') else ReadText(a.text),
    if (a.link != null) ReadText(a.link!),
  ]);
}

Widget _card(List<Widget> children) => Card(margin: const EdgeInsets.fromLTRB(12, 8, 12, 0),
  child: Padding(padding: const EdgeInsets.all(12),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children)));

class _Received extends StatefulWidget {
  _Received(this.a, this.reload) : super(key: ValueKey(a.id));

  final Assist a;
  final Future<void> Function() reload;

  @override
  State<_Received> createState() => _ReceivedState();
}

class _ReceivedState extends State<_Received> {
  bool _show = false;

  @override
  Widget build(BuildContext context) {
    final a = widget.a;
    final c = _client(context);
    return _card([
      _Words('From ${a.giverName}', a),
      if (a.status == 'pending') ...[
        CheckboxListTile(key: Key('show-${a.id}'), contentPadding: EdgeInsets.zero, value: _show,
          controlAffinity: ListTileControlAffinity.leading, title: const Text('Show it on my profile'),
          onChanged: (v) => setState(() => _show = v ?? false)),
        Wrap(alignment: WrapAlignment.end, spacing: 8, children: [
          TextButton(child: const Text('Decline'), onPressed: () async {
            await confirmAndRun(context, title: 'Decline this thank-you?', body: 'This cannot be undone.',
              action: 'Decline', danger: true, run: () => c.decline(a.id));
            await widget.reload();
          }),
          FilledButton(child: const Text('Accept'), onPressed: () => _run(context,
            () => c.accept(a.id, visible: _show, sha256: a.sha256),
            _show ? 'Accepted. It now shows on your profile.' : 'Accepted. Only you and the writer can see it.',
            widget.reload)),
        ]),
      ],
      if (a.status == 'accepted') SwitchListTile(key: Key('visible-${a.id}'), contentPadding: EdgeInsets.zero,
        title: const Text('Show on my profile'), value: a.visible,
        onChanged: (v) => _run(context, () => c.setVisible(a.id, v),
          v ? 'Now on your profile.' : 'Hidden from your profile.', widget.reload)),
      Align(alignment: AlignmentDirectional.centerStart,
        child: TextButton(onPressed: () => checkSeal(context, a.id), child: const Text('Check the seal'))),
      ReportContent('assists:assist', a.id, 'this thank-you'),
    ]);
  }
}

class _Written extends StatelessWidget {
  _Written(this.a, this.reload) : super(key: ValueKey(a.id));

  final Assist a;
  final Future<void> Function() reload;

  Future<void> _correct(BuildContext context) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (route) => Scaffold(
      appBar: AppBar(title: const Text('Correct your thank-you')),
      body: AssistForm(existing: a, onDone: () => Navigator.pop(route)))));
    await reload();
  }

  @override
  Widget build(BuildContext context) => _card([
    _Words('To ${a.receiverName}', a),
    if (a.status != 'withdrawn') Wrap(alignment: WrapAlignment.end, spacing: 8, children: [
      TextButton(onPressed: () => checkSeal(context, a.id), child: const Text('Check the seal')),
      if (a.status == 'pending') ...[
        TextButton(child: const Text('Withdraw'), onPressed: () async {
          await confirmAndRun(context, title: 'Withdraw this thank-you?',
            body: 'Its words are erased, and it still counts toward your limits.', action: 'Withdraw',
            danger: true, run: () => _client(context).withdraw(a.id));
          await reload();
        }),
        if (a.editsLeft > 0) OutlinedButton(onPressed: () => _correct(context), child: const Text('Correct')),
      ],
    ]),
  ]);
}

/// What another member chose to show, opened from their profile.
class ShownAssistsScreen extends StatelessWidget {
  const ShownAssistsScreen({super.key, required this.userId});

  final String userId;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Thank-yous')),
    body: AgoraLoader<(int, List<Map<String, Object?>>)>(
      load: () => _client(context).shownBy(userId, limit: 100),
      builder: (context, data, _) => data.$2.isEmpty
        ? emptyList('Nothing to show.')
        : ListView(children: [for (final a in data.$2) _card([
            Text('From ${a['giver_name'] ?? 'A member'}', style: Theme.of(context).textTheme.titleSmall),
            HelpText(assistKindLabel('${a['context_kind'] ?? 'general'}'),
              padding: const EdgeInsets.symmetric(vertical: 4)),
            ReadText('${a['text'] ?? ''}'),
            if (a['link'] != null) ReadText('${a['link']}'),
            ReportContent('assists:assist', a['id'] as String?, 'this thank-you'),
          ])])));
}
