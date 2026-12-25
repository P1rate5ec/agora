/// This phone made its keys, but another device of the member must say yes first, or the member starts over.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../auth/reauth.dart';
import '../../widgets/loader.dart' show showAgoraSnack;
import '../api.dart' show OwnDevice;
import '../client.dart';
import '../errors.dart';
import 'parts.dart';

class PendingScreen extends StatefulWidget {
  const PendingScreen({super.key, required this.device, required this.waitHours, this.note, required this.onRemoved});

  final SecureDevice device;
  final int waitHours;
  final String? note;
  final Future<void> Function() onRemoved;

  @override
  State<PendingScreen> createState() => _PendingScreenState();
}

class _PendingScreenState extends State<PendingScreen> with SecureWork {
  OwnDevice? _me;
  String? _quiet;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    // Becoming active shows through the device's state: the home screen moves on by itself.
    _timer = Timer.periodic(const Duration(seconds: 10), (_) => _look());
    unawaited(_look());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _look() async {
    if (WidgetsBinding.instance.lifecycleState case final l? when l != AppLifecycleState.resumed) return;
    try {
      final rows = await widget.device.myDevices();
      if (mounted) {
        setState(() {
          _me = rows.where((r) => r.trust == DeviceTrust.thisOne).firstOrNull?.device;
          _quiet = null;
        });
      }
    } on Object catch (e) {
      if (mounted) setState(() => _quiet = secureProblem(e));
    }
  }

  Future<void> _recover() async {
    final hours = widget.waitHours;
    final yes = await askThen(context, title: 'Take over after ${count(hours, 'hour')}?', body: 'Your other devices will be removed then. '
      'Older messages do not come back.', action: 'Start', run: () async {});
    if (!yes || !mounted) return;
    try {
      final me = await withRecentSignIn(context, widget.device.recover, why: 'start over with this phone');
      if (me != null && mounted) setState(() => _me = me);
    } on Object catch (e) {
      if (mounted) showAgoraSnack(context, secureProblem(e));
    }
  }

  @override
  Widget build(BuildContext context) => SecurePage(device: widget.device, title: (_) => const Text('Secure messages'), body: (context) {
    final ready = _me?.recoveryReadyAt, theme = Theme.of(context).textTheme, d = widget.device;
    return PageColumn(children: [
      if (widget.note != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: Text(widget.note!)),
      Semantics(header: true, child: Text('One more step: approve this phone', style: theme.titleLarge)),
      const SizedBox(height: 12),
      const Text('You already use secure messages somewhere else. Until you approve this phone there, it gets no messages. '
        'That way nobody can quietly add a device to your account.'),
      const SizedBox(height: 12),
      const Text('1. On your other device, open Secure messages, then My devices.'),
      const SizedBox(height: 4),
      const Text('2. Check that it shows this fingerprint, then choose Approve.'),
      const SizedBox(height: 12),
      FingerprintText(d.state.fpr, label: 'Fingerprint of this phone'),
      const SizedBox(height: 12),
      Text(_quiet ?? 'Waiting… this screen moves on by itself.', style: theme.bodySmall),
      const Divider(height: 32),
      if (ready == null) ...[
        Semantics(header: true, child: Text('I no longer have my other devices', style: theme.titleMedium)),
        const SizedBox(height: 8),
        Text('If you have a backup, remove this phone here and restore the backup instead: it is quicker and keeps your messages. '
          'Otherwise this phone can take over after ${count(widget.waitHours, 'hour')}. The wait gives you time to stop it if someone '
          'else did this.'),
        const SizedBox(height: 8),
        Buttons([OutlinedButton(key: const Key('recover'), onPressed: _recover, child: const Text('Start over with this phone'))]),
      ] else if (ready.isAfter(DateTime.now())) ...[
        Semantics(header: true, child: Text('Starting over', style: theme.titleMedium)),
        const SizedBox(height: 8),
        Text('This phone takes over on ${dayText(ready)} at ${clockText(context, ready.millisecondsSinceEpoch)}. Come back then. '
          'If one of your other devices turns up, you can still approve it there.'),
      ] else ...[
        Semantics(header: true, child: Text('The waiting time is over', style: theme.titleMedium)),
        const SizedBox(height: 8),
        const Text('Your other devices will be removed, and the people you write to will be told that your keys changed.'),
        const SizedBox(height: 8),
        Buttons([FilledButton(key: const Key('take-over'), onPressed: busy ? null : () => work(() async {
          await d.finishRecovery();
          await d.myDevices();
        }), child: Text(busy ? 'Working…' : 'Use this phone now'))]),
      ],
      if (problem != null) Padding(padding: const EdgeInsets.only(top: 8), child: ProblemText(problem!.message)),
      const Divider(height: 32),
      Buttons([TextButton(key: const Key('remove-this'), onPressed: () async {
        final done = await askThen(context, title: 'Remove this phone?', body: 'Its keys are deleted here and it leaves your account.',
          action: 'Remove', danger: true, run: () => d.revoke(d.state.deviceId));
        if (done) await widget.onRemoved();
      }, child: const Text('Remove this phone'))]),
    ]);
  });
}
