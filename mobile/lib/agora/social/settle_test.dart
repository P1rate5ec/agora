/// The one test both sides sign. The outcomes are written in plain boxes; the app makes the keys.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/parts.dart';
import 'api/settleit_api.dart';
import 'settle_list.dart';
import 'widgets.dart';

String outcomeTitle(Dispute d, String key) => switch (key) {
  'supports_a' => d.you == 'A' ? 'Supports you' : 'Supports ${d.names['A']}',
  'supports_b' => d.you == 'B' ? 'Supports you' : 'Supports ${d.names['B']}',
  'inconclusive' => 'Inconclusive',
  _ => 'Another result',
};

List<Widget> _testText(BuildContext context, Dispute d, SettleTest t) => [
  const Muted('How it runs'),
  ReadText(t.protocol),
  for (final e in t.outcomes.entries) ...[Muted(outcomeTitle(d, e.key)), Text(e.value)],
];

class TestSection extends StatefulWidget {
  const TestSection({super.key, required this.dispute, required this.reload});

  final Dispute dispute;
  final Future<void> Function() reload;

  @override
  State<TestSection> createState() => _TestSectionState();
}

class _TestSectionState extends State<TestSection> with Busy<TestSection> {
  Future<void> _write() async {
    await push(context, TestFormScreen(dispute: widget.dispute));
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.dispute;
    final api = settleApi(context);
    final sealed = d.agreed, t = d.proposed;
    final canPropose = d.actions.contains('propose_test');
    if (sealed != null) {
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Heading('The sealed test'),
        Box(children: [
          const Text('Both of you signed this version. It cannot be changed.'),
          ..._testText(context, d, sealed),
          if (sealed.fingerprint != null) ExpansionTile(tilePadding: EdgeInsets.zero,
            title: const Text('Fingerprint of the sealed record'), children: [ReadText(sealed.fingerprint!)]),
        ]),
      ]);
    }
    if (t == null && !canPropose) return const SizedBox.shrink();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Heading(t == null ? 'The test' : 'Proposed test, version ${t.version}'),
      if (t == null) Buttons([FilledButton(onPressed: _write, child: const Text('Propose the test'))])
      else Box(children: [
        Muted('Proposed by ${d.name(t.proposedBy)}. Signed by: '
          '${t.signedBy.isEmpty ? 'nobody yet' : t.signedBy.map(d.name).join(', ')}.'),
        ..._testText(context, d, t),
        Buttons([
          if (d.actions.contains('sign')) FilledButton(onPressed: () async {
            await confirmAndRun(context, title: 'Sign version ${t.version}?', action: 'Sign',
              body: t.signedBy.isEmpty ? 'You sign exactly this version.' : 'Signing seals this test for good.',
              run: () => api.sign(d.id, t.version, t.agreement));
            // Also after a refusal: something changed meanwhile, so show what is there now.
            await widget.reload();
          }, child: Text('Sign version ${t.version}')),
          if (d.actions.contains('unsign')) OutlinedButton(onPressed: busy ? null : () async {
            await act(() => api.unsign(d.id));
            await widget.reload();
          }, child: const Text('Take back my signature')),
          if (canPropose) OutlinedButton(onPressed: _write, child: const Text('Suggest changes')),
        ]),
      ]),
    ]);
  }
}

class TestFormScreen extends StatefulWidget {
  const TestFormScreen({super.key, required this.dispute});

  final Dispute dispute;

  @override
  State<TestFormScreen> createState() => _TestFormScreenState();
}

class _TestFormScreenState extends State<TestFormScreen> with Busy<TestFormScreen> {
  Map<String, String> get _from => widget.dispute.proposed?.outcomes ?? const {};
  late final _protocol = TextEditingController(text: widget.dispute.proposed?.protocol ?? '');
  late final _forA = TextEditingController(text: _from['supports_a'] ?? '');
  late final _forB = TextEditingController(text: _from['supports_b'] ?? '');
  late final _unclear = TextEditingController(text: _from['inconclusive'] ?? '');
  late final List<TextEditingController> _extra = [for (final e in _from.entries)
    if (!const {'supports_a', 'supports_b', 'inconclusive'}.contains(e.key)) TextEditingController(text: e.value)];
  final List<TextEditingController> _removed = [];

  @override
  void dispose() {
    for (final c in [_protocol, _forA, _forB, _unclear, ..._extra, ..._removed]) {
      c.dispose();
    }
    super.dispose();
  }

  bool get _ready => _protocol.text.trim().length >= 10 && _forA.text.trim().isNotEmpty
    && _forB.text.trim().isNotEmpty && _unclear.text.trim().length >= 3;

  Future<void> _send() async {
    final others = [for (final c in _extra) if (c.text.trim().isNotEmpty) c.text.trim()];
    final ok = await act(() => settleApi(context).propose(widget.dispute.id, protocol: _protocol.text.trim(),
      outcomes: {'supports_a': _forA.text.trim(), 'supports_b': _forB.text.trim(),
        for (final (i, v) in others.indexed) 'other_${i + 1}': v},
      inconclusive: _unclear.text.trim()), doing: 'send the test', done: 'Test sent');
    if (ok && mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.dispute;
    void redraw(String _) => setState(() {});
    return ModuleGate(feature: Feature.settleit, title: 'The test', child: Scaffold(
      appBar: AppBar(title: const Text('The test')),
      body: Body([
        field(_protocol, 'How the test runs', lines: 4, max: 10000, key: const Key('test-protocol'),
          help: 'Materials, steps, how many runs, how it is measured.', onChanged: redraw),
        field(_forA, 'The result that would support ${d.you == 'A' ? 'you' : d.names['A']}', lines: 2, max: 1000,
          key: const Key('test-a'), onChanged: redraw),
        field(_forB, 'The result that would support ${d.you == 'B' ? 'you' : d.names['B']}', lines: 2, max: 1000,
          key: const Key('test-b'), onChanged: redraw),
        for (final (i, c) in _extra.indexed) ...[
          field(c, 'Another possible result ${i + 1}', lines: 2, max: 1000),
          Buttons([TextButton(onPressed: () => setState(() => _removed.add(_extra.removeAt(i))),
            child: Text('Remove result ${i + 1}'))]),
        ],
        if (_extra.length < 4) Buttons([OutlinedButton(
          onPressed: () => setState(() => _extra.add(TextEditingController())),
          child: const Text('Add another possible result'))]),
        field(_unclear, 'What counts as inconclusive', lines: 2, max: 3000, key: const Key('test-unclear'),
          help: 'Agree this now, so nobody argues about it later.', onChanged: redraw),
        Buttons([FilledButton(onPressed: busy || !_ready ? null : _send,
          child: Text(d.proposed == null ? 'Propose this test' : 'Send new version'))]),
      ])));
  }
}
