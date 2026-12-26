/// "Compare notes": a short exchange between two assistants, then a report for their owners.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'ai_client.dart';
import 'ai_common.dart';

class PrescreenPart extends StatefulWidget {
  const PrescreenPart({super.key, this.openId});

  final String? openId;

  @override
  State<PrescreenPart> createState() => _PrescreenPartState();
}

class _PrescreenPartState extends State<PrescreenPart> with AiBusy {
  List<Named> _picked = const [];
  bool _asking = false;
  bool _opened = false;
  int _version = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final id = widget.openId;
    if (id != null && !_opened) {
      _opened = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) unawaited(_open(id));
      });
    }
  }

  Future<void> _open(String id) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => PrescreenScreen(id: id)));
    if (mounted) setState(() => _version++);
  }

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Compare notes'),
      const Para('Your assistant and theirs have a short exchange, and you both read whether a talk would help.'),
      if (!_asking) Buttons([OutlinedButton(onPressed: () => setState(() => _asking = true),
        child: const Text('Start an exchange'))])
      else ...[
        PeoplePicker(label: 'With whom?', search: ai.prescreenPeople, picked: _picked, max: 1,
          onChanged: (v) => setState(() => _picked = v)),
        problemLine,
        Buttons([FilledButton(onPressed: busy || _picked.isEmpty ? null : () async {
          Prescreen? p;
          if (await act(() async => p = await ai.startPrescreen(_picked.first.id)) && mounted) {
            setState(() { _asking = false; _picked = const []; });
            await _open(p!.id);
          }
        }, child: Text(busy ? 'Starting…' : 'Compare notes'))]),
      ],
      AiPart<List<Prescreen>>(key: ValueKey(_version), load: ai.prescreens,
        builder: (context, rows, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final p in rows) ListTile(title: Text('With ${p.withName}'),
            subtitle: Text(p.status == 'running' ? 'Running' : p.status == 'failed' ? 'Did not finish' : 'Done'),
            trailing: const Icon(Icons.chevron_right), onTap: () => _open(p.id)),
        ])),
    ]);
  }
}

class PrescreenScreen extends StatelessWidget {
  const PrescreenScreen({super.key, required this.id});

  final String id;

  @override
  Widget build(BuildContext context) => AiGate(feature: Feature.agents, title: 'Compare notes',
    child: Scaffold(appBar: AppBar(title: const Text('Compare notes')),
      body: AgoraLoader<Prescreen>(load: () => aiOf(context).prescreen(id),
        builder: (context, p, reload) => Poll(running: p.status == 'running', reload: reload, child: AiPage(children: [
          Para('With ${p.withName}'),
          if (p.status == 'running') ...[
            const Para('The assistants are talking. This page updates itself.'),
            const LinearProgressIndicator(semanticsLabel: 'Running'),
          ],
          if (p.error != null) Padding(padding: const EdgeInsets.all(16), child: ProblemText(p.error!)),
          if (p.report != null) ...[
            SectionTitle(p.worthIt == null ? 'Report' : p.worthIt! ? 'A talk looks useful' : 'Not much in common yet'),
            AiText(p.report!),
          ],
          for (final t in p.turns) AiText(t.text, label: t.mine ? 'AI · Your assistant' : 'AI · Their assistant'),
          if (p.report != null || p.turns.isNotEmpty) Padding(padding: const EdgeInsets.symmetric(horizontal: 8),
            child: ReportContent('agents:prescreen', p.id, 'what the assistants said')),
        ])))));
}

/// Reads again every few seconds while work runs in the background.
class Poll extends StatefulWidget {
  const Poll({super.key, required this.running, required this.reload, required this.child});

  final bool running;
  final Future<void> Function() reload;
  final Widget child;

  static const every = Duration(milliseconds: 2500);

  @override
  State<Poll> createState() => _PollState();
}

class _PollState extends State<Poll> {
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _set();
  }

  @override
  void didUpdateWidget(Poll old) {
    super.didUpdateWidget(old);
    _set();
  }

  void _set() {
    if (!widget.running) {
      _timer?.cancel();
      _timer = null;
    } else {
      _timer ??= Timer.periodic(Poll.every, (_) => widget.reload());
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
