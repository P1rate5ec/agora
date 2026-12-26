/// Messages kept aside, still encrypted, until the member decides. Nothing in here has been opened.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../client.dart';
import '../errors.dart';
import '../models.dart' show HeldItem;
import 'parts.dart';

const _why = {
  'new_key': 'Written on a device you have not accepted yet. Review the new key; the messages then appear by themselves.',
  'refused_key': 'Written on a device you chose not to accept.',
  'unknown_sender': "Agora no longer lists this person's devices for you, for example because you are not connected any more. This phone "
    'never knew the key, so it cannot tell whether the message is really from them.',
  'group': 'For a group you are not in here, or from someone in it you have not accepted.',
};

class HeldScreen extends StatefulWidget {
  const HeldScreen({super.key, required this.device, required this.onOpen});

  final SecureDevice device;
  final void Function(String thread) onOpen;

  @override
  State<HeldScreen> createState() => _HeldScreenState();
}

class _HeldScreenState extends State<HeldScreen> with SecureWork {
  List<HeldItem>? _items;
  String? _note;

  SecureDevice get _d => widget.device;

  @override
  void initState() {
    super.initState();
    _d.addListener(_load);
    unawaited(_load());
  }

  @override
  void dispose() {
    _d.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    if (_d.isGone) return;
    try {
      final items = await _d.held();
      if (mounted) setState(() => _items = items);
    } on Object catch (e) {
      if (mounted) setState(() => problem = toSecureError(e));
    }
  }

  @override
  Widget build(BuildContext context) => SecurePage(device: _d, title: (_) => const Text('Kept aside'), body: (context) {
    final groups = <(String, String, String), int>{};
    for (final h in _items ?? const <HeldItem>[]) {
      groups.update((h.fromUser, h.reason, h.fpr), (n) => n + 1, ifAbsent: () => 1);
    }
    return ListView(children: [
      const HelpText('These messages are here, still locked, because their key is not one you accepted. Nobody was told that they are waiting.',
        padding: EdgeInsets.fromLTRB(16, 12, 16, 8)),
      if (_note != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Semantics(liveRegion: true, child: Text(_note!))),
      if (problem != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: ProblemText(problem!.message)),
      if (_items == null && problem == null) const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator())),
      if (_items != null && groups.isEmpty) const Padding(padding: EdgeInsets.all(32), child: Text('Nothing is waiting.', textAlign: TextAlign.center)),
      for (final MapEntry(key: (user, reason, fpr), value: n) in groups.entries) _card(user, reason, fpr, n),
    ]);
  });

  Widget _card(String user, String reason, String fpr, int n) {
    final name = _d.name(user);
    return NoticeBox(title: '${count(n, 'message')}, said to be from $name', children: [
      Text(_why[reason] ?? _why['group']!),
      if (fpr.isNotEmpty) FingerprintText(fpr),
      Buttons([
        if (reason == 'new_key' || reason == 'refused_key') FilledButton(onPressed: busy ? null : () => work(() async {
          if (reason == 'refused_key') await _d.reconsiderRefused(user); // asks about it again
          widget.onOpen((await _d.openDirect(user, name)).thread);
        }), child: const Text('Review the keys')),
        if (reason == 'unknown_sender') OutlinedButton(onPressed: () => askThen(context, title: 'Open the messages?',
          body: 'Only if $name confirmed this fingerprint to you.', action: 'Open', run: () async {
            final r = await _d.trustHeldSender(user, fpr);
            if (mounted) {
              setState(() => _note = r.received > 0 ? 'The messages are now in the conversation.' : 'The messages could not be verified and were deleted unread.');
            }
          }), child: const Text('Open anyway')),
        TextButton(onPressed: () => askThen(context, title: 'Delete unread?', body: 'Everything kept aside from $name is deleted.', action: 'Delete',
          danger: true, run: () => _d.discardHeld(user)), child: const Text('Delete unread')),
      ]),
    ]);
  }
}
