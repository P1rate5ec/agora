/// Over My Shoulder on the phone: answer pings, ask for help, the live session, and being a helper.
library;

import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'features_client.dart';
import 'oms_card.dart';
import 'oms_helper_screen.dart';

typedef _Data = ({List<HelpRequest> pings, List<HelpRequest> mine, List<HelpRequest> helped, HelperProfile? me});

class OverMyShoulderScreen extends StatefulWidget {
  const OverMyShoulderScreen({super.key});

  @override
  State<OverMyShoulderScreen> createState() => _OverMyShoulderScreenState();
}

class _OverMyShoulderScreenState extends State<OverMyShoulderScreen> {
  final _instrument = TextEditingController();
  final _problem = TextEditingController();
  String _urgency = 'normal';

  @override
  void dispose() {
    _instrument.dispose();
    _problem.dispose();
    super.dispose();
  }

  Future<void> _ask(Future<void> Function() reload) async {
    final c = AgoraScope.of(context).features;
    if (_instrument.text.trim().isEmpty || _problem.text.trim().isEmpty) {
      showAgoraSnack(context, 'Name the instrument and what is wrong.');
      return;
    }
    try {
      final r = await c.requestHelp(instrument: _instrument.text.trim(), problem: _problem.text.trim(),
        urgency: _urgency);
      _problem.clear();
      if (mounted) {
        showAgoraSnack(context, r.state == 'unanswered'
          ? 'Nobody who knows this is free right now.' : 'Asked. We are looking for a helper.');
      }
    } catch (e) {
      if (mounted) showAgoraError(context, e);
    }
    await reload();
  }

  Future<void> _onCall(int minutes, Future<void> Function() reload) async {
    try {
      await AgoraScope.of(context).features.setOnCall(minutes);
    } catch (e) {
      if (mounted) showAgoraError(context, e);
    }
    await reload();
  }

  Future<void> _setup(HelperProfile? me, Future<void> Function() reload) async {
    await Navigator.of(context).push(MaterialPageRoute<bool>(builder: (_) => HelperSetupScreen(profile: me)));
    await reload();
  }

  Widget _title(String text) => SectionTitle(text);

  String _until(String iso) {
    final t = DateTime.tryParse(iso)?.toLocal();
    return t == null ? '' : ' until ${TimeOfDay.fromDateTime(t).format(context)}';
  }

  @override
  Widget build(BuildContext context) {
    final c = AgoraScope.of(context).features;
    return Scaffold(
      appBar: AppBar(title: const Text('Over My Shoulder')),
      body: AgoraLoader<_Data>(
        load: () async => (pings: await c.helpPings(), mine: await c.myHelpRequests(),
          helped: await c.helpedRequests(), me: await c.helperProfile()),
        builder: (context, data, reload) {
          final me = data.me;
          return RefreshIndicator(onRefresh: reload, child: ListView(padding: const EdgeInsets.all(12),
            physics: const AlwaysScrollableScrollPhysics(), children: [
            if (data.pings.isNotEmpty) _title('Asking for your help'),
            for (final r in data.pings) HelpCard(key: ValueKey('ping-${r.id}'), request: r, reload: reload),
            _title('Ask for help'),
            TextField(key: const Key('oms-instrument'), controller: _instrument, maxLength: 200,
              decoration: const InputDecoration(labelText: 'Instrument or setup')),
            TextField(key: const Key('oms-problem'), controller: _problem, maxLength: 300,
              decoration: const InputDecoration(labelText: 'What is wrong?',
                helperText: 'Helpers can read this. Leave out unpublished details.')),
            DropdownButtonFormField<String>(initialValue: _urgency, isExpanded: true,
              decoration: const InputDecoration(labelText: 'How urgent?'),
              items: const [
                DropdownMenuItem(value: 'high', child: Text('Urgent, I am at the bench')),
                DropdownMenuItem(value: 'normal', child: Text('Today')),
                DropdownMenuItem(value: 'low', child: Text('When someone is free')),
              ],
              onChanged: (v) => _urgency = v ?? _urgency),
            const SizedBox(height: 8),
            FilledButton(onPressed: () => _ask(reload), child: const Text('Request help')),
            _title('My help requests'),
            if (data.mine.isEmpty) const HelpText('You have not asked for help yet.'),
            for (final r in data.mine) HelpCard(key: ValueKey('mine-${r.id}'), request: r, reload: reload),
            _title('Helping others'),
            if (me == null) ...[
              const HelpText('Know an instrument well? Say which, and when you can be asked.'),
              OutlinedButton(onPressed: () => _setup(null, reload), child: const Text('Become a helper')),
            ] else ...[
              SwitchListTile(key: const Key('oms-on-call'), value: me.onCall,
                title: const Text('On call now (2 hours)'),
                subtitle: Text(me.onCall ? 'On call${_until(me.onCallUntil ?? '')}'
                  : 'You are still asked during your usual hours'),
                onChanged: (v) => _onCall(v ? 120 : 0, reload)),
              OutlinedButton(onPressed: () => _setup(me, reload), child: const Text('Edit helper profile')),
              HelpText('Sessions helped: ${me.sessions}'),
            ],
            if (data.helped.isNotEmpty) _title('Sessions I helped with'),
            for (final r in data.helped) HelpCard(key: ValueKey('helped-${r.id}'), request: r, reload: reload),
          ]));
        }));
  }
}
