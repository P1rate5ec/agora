/// Over My Shoulder helper setup: what you can help with and when you can be asked.
library;

import 'package:material_ui/material_ui.dart';

import '../timezones.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'features_client.dart';

const _dayNames = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

String _hm(TimeOfDay t) =>
  '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

TimeOfDay _time(String hm) {
  final p = hm.split(':');
  return TimeOfDay(hour: int.tryParse(p.first) ?? 9, minute: int.tryParse(p.length > 1 ? p[1] : '') ?? 0);
}

class HelperSetupScreen extends StatefulWidget {
  const HelperSetupScreen({super.key, this.profile});

  final HelperProfile? profile;

  @override
  State<HelperSetupScreen> createState() => _HelperSetupScreenState();
}

class _HelperSetupScreenState extends State<HelperSetupScreen> {
  late final _skills = TextEditingController(text: widget.profile?.skills ?? '');
  late final _languages = TextEditingController(text: (widget.profile?.languages ?? const ['en']).join(', '));
  late String _zone = widget.profile?.timezone ?? 'UTC';
  late bool _active = widget.profile?.active ?? true;
  late final List<HelpHours> _hours = [...?widget.profile?.windows];
  bool _busy = false;

  @override
  void dispose() {
    _skills.dispose();
    _languages.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_skills.text.trim().isEmpty) {
      showAgoraSnack(context, 'Say what you can help with first.');
      return;
    }
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).features.saveHelper(HelperProfile(
        skills: _skills.text.trim(), timezone: _zone, windows: _hours, active: _active,
        languages: [for (final l in _languages.text.split(',')) if (l.trim().isNotEmpty) l.trim()]));
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) showAgoraError(context, e);
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _remove() async {
    final c = AgoraScope.of(context).features;
    final gone = await confirmAndRun(context, title: 'Stop being a helper?',
      body: 'Your helper profile is deleted.', action: 'Delete', danger: true, run: c.removeHelper);
    if (gone && mounted) Navigator.pop(context, true);
  }

  Future<void> _pick(int i, {required bool start}) async {
    final w = _hours[i];
    final t = await showTimePicker(context: context, initialTime: _time(start ? w.start : w.end));
    if (t == null) return;
    setState(() => _hours[i] = HelpHours(days: w.days, start: start ? _hm(t) : w.start, end: start ? w.end : _hm(t)));
  }

  @override
  Widget build(BuildContext context) {
    final zones = {_zone, 'UTC', for (final (name, _, _) in timezones) name}.toList();
    return Scaffold(
      appBar: AppBar(title: const Text('Helper profile')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(key: const Key('oms-skills'), controller: _skills, maxLines: 3, maxLength: 2000,
          decoration: const InputDecoration(labelText: 'Instruments you can help with',
            helperText: 'Separate with commas, for example: confocal, qPCR')),
        TextField(controller: _languages,
          decoration: const InputDecoration(labelText: 'Languages (short codes, for example en, fr)')),
        DropdownButtonFormField<String>(initialValue: _zone, isExpanded: true,
          decoration: const InputDecoration(labelText: 'Time zone'),
          items: [for (final z in zones) DropdownMenuItem(value: z, child: Text(z.replaceAll('_', ' ')))],
          onChanged: (v) => _zone = v ?? _zone),
        const SizedBox(height: 16),
        Semantics(header: true, child: Text('Usual hours', style: Theme.of(context).textTheme.titleMedium)),
        if (_hours.isEmpty) const Text('None yet: you are only asked while you are on call.'),
        for (final (i, w) in _hours.indexed) Card(child: Padding(padding: const EdgeInsets.all(8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Wrap(spacing: 8, children: [for (final (d, name) in _dayNames.indexed) FilterChip(
              label: Text(name), selected: w.days.contains(d),
              onSelected: (on) => setState(() => _hours[i] = HelpHours(start: w.start, end: w.end,
                days: on ? ([...w.days, d]..sort()) : [for (final x in w.days) if (x != d) x])))]),
            Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              OutlinedButton(onPressed: () => _pick(i, start: true), child: Text('From ${w.start}')),
              OutlinedButton(onPressed: () => _pick(i, start: false), child: Text('To ${w.end}')),
              TextButton(onPressed: () => setState(() => _hours.removeAt(i)), child: const Text('Remove')),
            ]),
          ]))),
        Align(alignment: Alignment.centerLeft, child: TextButton.icon(icon: const Icon(Icons.add),
          label: const Text('Add hours'),
          onPressed: () => setState(() => _hours.add(
            const HelpHours(days: [0, 1, 2, 3, 4], start: '09:00', end: '17:00'))))),
        SwitchListTile(value: _active, onChanged: (v) => setState(() => _active = v),
          title: const Text('Ask me for help'), subtitle: const Text('Turn off to pause')),
        FilledButton(onPressed: _busy ? null : _save, child: const Text('Save helper profile')),
        if (widget.profile != null) TextButton(onPressed: _remove, child: const Text('Stop being a helper')),
      ]));
  }
}
