/// Every device that can read this member's secure messages: names, dates, fingerprints, approve and remove.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api.dart' show OwnDevice;
import '../client.dart';
import 'parts.dart';

/// A device the member has not decided about: it waits for approval, or Agora lists one this phone does not know.
bool needsYou(DeviceRow r) => r.trust == DeviceTrust.fresh || (r.trust == DeviceTrust.pending && r.device.approvedBy == null);

class DevicesScreen extends StatefulWidget {
  const DevicesScreen({super.key, required this.device, required this.onRemovedThis});

  final SecureDevice device;
  final Future<void> Function() onRemovedThis;

  @override
  State<DevicesScreen> createState() => _DevicesScreenState();
}

class _DevicesScreenState extends State<DevicesScreen> with SecureWork {
  List<DeviceRow>? _rows;
  String? _note;

  SecureDevice get _d => widget.device;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    await work(() async {
      final rows = await _d.myDevices();
      if (mounted) setState(() => _rows = rows);
    });
  }

  /// Runs [run] in its question, then looks at the list again.
  Future<void> _ask(String title, String body, String action, Future<void> Function() run, {bool danger = false, String? note}) async {
    if (!await askThen(context, title: title, body: body, action: action, danger: danger, run: run) || !mounted) return;
    setState(() => _note = note);
    await _load();
  }
  Future<void> _do(Future<void> Function() run) async {
    if (await work(run)) await _load();
  }

  Future<void> _rename(OwnDevice d) async {
    final ctl = TextEditingController(text: d.name);
    final name = await showDialog<String>(context: context, builder: (c) => AlertDialog(title: const Text('Rename this device'),
      content: TextField(controller: ctl, maxLength: 40, autofocus: true, decoration: const InputDecoration(labelText: 'New name')),
      actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(c, ctl.text.trim()), child: const Text('Save'))]));
    if (name != null && name.isNotEmpty) await _do(() => _d.rename(d.deviceId, name));
  }

  @override
  Widget build(BuildContext context) => SecurePage(device: _d, title: (_) => const Text('My devices'), body: (context) {
    final rows = _rows;
    return RefreshIndicator(onRefresh: _load, child: ListView(physics: const AlwaysScrollableScrollPhysics(), children: [
      const HelpText('Each of these can read messages sent to you. If you do not recognise one, remove it, then sign out everywhere in Settings.',
        padding: EdgeInsets.fromLTRB(16, 12, 16, 8)),
      if (_note != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Semantics(liveRegion: true, child: Text(_note!))),
      if (problem != null) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: ActionRow(
        title: ProblemText(problem!.message), actions: [TextButton(onPressed: _load, child: const Text('Try again'))])),
      if (rows == null && problem == null) const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator())),
      for (final r in rows ?? const <DeviceRow>[]) _card(context, r),
      const SizedBox(height: 24),
    ]));
  });

  Widget _card(BuildContext context, DeviceRow r) {
    final d = r.device, name = d.name.isEmpty ? 'Unnamed device' : d.name, theme = Theme.of(context).textTheme;
    final shown = SecureDevice.fingerprintShown(d), ready = d.recoveryReadyAt;
    final used = d.lastUsed == null ? '' : ' · last used ${d.lastUsed!.split('T').first}';
    return Card(key: ValueKey(d.deviceId), margin: const EdgeInsets.fromLTRB(12, 8, 12, 4), child: Padding(padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
        Text(name, style: theme.titleMedium),
        Text(switch (r.trust) { DeviceTrust.thisOne => 'This phone', DeviceTrust.trusted => 'Accepted', DeviceTrust.refused => 'Not accepted here',
          DeviceTrust.pending => 'Waiting for you', DeviceTrust.fresh => 'New to this phone' },
          style: TextStyle(color: needsYou(r) ? warnColor(context) : null, fontWeight: FontWeight.w600)),
        Text('Added ${dayText(d.createdAt)}$used', style: theme.bodySmall),
        if (shown.isEmpty) const Text('It uses a kind of key the phone app cannot check. Look at it on the web.')
        else FingerprintText(shown, label: 'Fingerprint of $name'),
        if (ready != null && r.trust == DeviceTrust.pending) ProblemText('This device is about to replace all your others on ${dayText(ready)}. '
          'If this is not you, remove it now and sign out everywhere.'),
        if (r.trust == DeviceTrust.pending) const Text('Approve only if your other device shows exactly this fingerprint. It gets new messages from then on, not older ones.'),
        if (r.trust == DeviceTrust.fresh) const Text('This device is active on your account, but this phone does not know it. If its own screen shows '
          'this fingerprint, accept it; what you write here is then copied to it.'),
        Buttons([
          if (r.trust == DeviceTrust.pending && shown.isNotEmpty) FilledButton(key: const Key('approve'), onPressed: busy ? null
            : () => _ask('Do they match?', 'Is the fingerprint the same on both screens?', 'They match', () => _d.approve(d),
                note: '$name can now read your new messages.'), child: const Text('Approve')),
          if (r.trust == DeviceTrust.fresh && shown.isNotEmpty) ...[
            FilledButton(key: const Key('accept-own'), onPressed: busy ? null : () => _ask('Is it yours?', 'Is this device yours, with the same fingerprint?', 'It is mine',
              () => _d.acceptOwnDevice(shown)), child: const Text('Accept')),
            OutlinedButton(onPressed: busy ? null : () => _do(() => _d.refuse(_d.userId, [shown])), child: const Text('Do not use it')),
          ],
          if (r.trust == DeviceTrust.refused) OutlinedButton(onPressed: busy ? null : () => _do(() => _d.reconsiderRefused(_d.userId)), child: const Text('Look again')),
          TextButton(onPressed: busy ? null : () => _rename(d), child: Text('Rename', semanticsLabel: 'Rename $name')),
          TextButton(key: ValueKey('remove-${d.deviceId}'), onPressed: busy ? null : () => _remove(r, name), child: Text('Remove', semanticsLabel: 'Remove $name')),
        ]),
      ])));
  }

  Future<void> _remove(DeviceRow r, String name) async {
    if (r.trust != DeviceTrust.thisOne) {
      return _ask('Remove $name?', 'It stops getting messages. What it already has stays on it.', 'Remove', () => _d.revoke(r.device.deviceId),
        danger: true, note: '$name was removed.');
    }
    final done = await askThen(context, title: 'Remove this phone?', body: 'It leaves your devices, and its keys and messages are deleted. '
      'Make a backup first if you want to keep them.', action: 'Remove', danger: true, run: () => _d.revoke(r.device.deviceId));
    if (done) await widget.onRemovedThis();
  }
}
