/// The decisions that stop a message from going to the wrong key: changed keys, and new people in a group. They stand in
/// the conversation itself, never folded away (web: KeyReview.tsx).
library;

import 'package:material_ui/material_ui.dart';

import '../base.dart' show listNames;
import '../client.dart';
import 'parts.dart';

(String, String) _what(ContactView c) {
  final devices = c.fresh.length == 1 ? 'a new device' : '${c.fresh.length} new devices';
  if (c.alarm == 'history') {
    return ("Something is wrong with ${c.name}'s keys", "The record of ${c.name}'s devices no longer matches what this phone saw before. "
      'That should never happen by itself. Someone may be trying to read your messages.');
  }
  if (c.alarm == 'reset') {
    return ('${c.name} started over with new keys', 'This happens when someone loses all their devices. It is also what it looks like when '
      'someone takes over an account. Ask ${c.name} another way before you go on.');
  }
  if (c.fresh.isNotEmpty && c.fresh.every((p) => p.endorsed)) {
    return ('${c.name} added $devices', 'It was approved from a device of ${c.name} that you already accept.');
  }
  return ('${c.name} has $devices', 'Agora lists $devices for ${c.name} that no device you know has approved. It may be theirs, or someone '
    'may be trying to read your messages.');
}

/// Nothing goes to this person until the member decides here. For someone verified before, only comparing again (or first
/// giving up the verification) unblocks them.
class KeyReview extends StatefulWidget {
  const KeyReview({super.key, required this.device, required this.contact, required this.onNote});

  final SecureDevice device;
  final ContactView contact;
  final void Function(String text) onNote;

  @override
  State<KeyReview> createState() => _KeyReviewState();
}

class _KeyReviewState extends State<KeyReview> with SecureWork {
  /// The number is on the screen. When it changes, the conversation makes a new review, which starts from the beginning.
  bool _comparing = false;

  @override
  Widget build(BuildContext context) {
    final c = widget.contact, d = widget.device, shown = [for (final p in c.fresh) p.fpr];
    final (title, text) = _what(c);
    final strong = c.wasVerified || c.alarm != null || c.fresh.any((p) => !p.endorsed);
    Future<void> accept(bool compared) async {
      final r = await d.accept(c.userId, shown, compared: compared);
      widget.onNote(r.received > 0 ? 'Accepted. ${count(r.received, 'waiting message is', 'waiting messages are')} now in the conversation.'
        : r.rejected > 0 ? 'Accepted. ${count(r.rejected, 'waiting message')} could not be verified and ${r.rejected == 1 ? 'was' : 'were'} deleted unread.'
        : 'Accepted.');
    }
    return NoticeBox(title: title, glyph: strong ? 'danger' : 'caution', strong: strong, children: [
      Text(text),
      Text('Nothing is sent to ${c.name} until you decide.', style: const TextStyle(fontWeight: FontWeight.w700)),
      if (c.wasVerified) Text('You had verified ${c.name}, so compare the new number before you go on.'),
      if (c.fresh.isNotEmpty) ...[
        Text(c.fresh.length == 1 ? 'New fingerprint' : 'New fingerprints', style: Theme.of(context).textTheme.bodySmall),
        for (final p in c.fresh) FingerprintText(p.fpr),
      ],
      if (_comparing && c.safetyNumber != null) ...[const Text(compareText), SafetyNumber(c.safetyNumber!)],
      if (_comparing && c.safetyNumber == null) Text('${c.name} has no device now, so there is nothing to compare yet.'),
      if (problem != null) ProblemText(problem!.message),
      Buttons([
        if (_comparing) FilledButton(key: const Key('numbers-match'), onPressed: busy || c.safetyNumber == null ? null : () => work(() => accept(true)),
          child: const Text('The numbers match'))
        else FilledButton(key: const Key('compare'), onPressed: () => setState(() => _comparing = true), child: const Text('Compare the number')),
        if (!c.wasVerified) OutlinedButton(key: const Key('accept-keys'), onPressed: busy ? null : () => askThen(context, title: 'Accept without comparing?',
          body: 'The new keys of ${c.name} are used without a check.', action: 'Accept', danger: strong, run: () => accept(false)),
          child: const Text('Accept without comparing')),
        if (c.wasVerified) OutlinedButton(key: const Key('give-up'), onPressed: busy ? null : () => askThen(context, title: 'Give up the verification?',
          body: '${c.name} will count as not verified. You still decide about the new keys afterwards.', action: 'Give it up', danger: true,
          run: () => d.verify(c.userId, null)), child: const Text('Give up the verification')),
        if (c.fresh.isNotEmpty && c.devices.isNotEmpty && c.alarm != 'history') TextButton(key: const Key('refuse-keys'), onPressed: busy ? null
          : () => work(() async {
              await d.refuse(c.userId, shown);
              widget.onNote('You keep writing to the devices of ${c.name} that you already know.');
            }), child: const Text('Use only the devices I know')),
      ]),
    ]);
  }
}

/// People Agora lists in a group whom this member has not accepted.
class JoiningReview extends StatefulWidget {
  const JoiningReview({super.key, required this.device, required this.thread, required this.users});

  final SecureDevice device;
  final String thread;
  final List<String> users;

  @override
  State<JoiningReview> createState() => _JoiningReviewState();
}

class _JoiningReviewState extends State<JoiningReview> with SecureWork {
  @override
  Widget build(BuildContext context) {
    final d = widget.device, one = widget.users.length == 1, users = [...widget.users];
    return NoticeBox(title: '${listNames([for (final u in users) d.name(u)])} ${one ? 'is' : 'are'} now in this group', children: [
      Text('${one ? 'They' : 'They all'} will be able to read what you write here from now on, not what was written before.'),
      const Text('Nothing is sent until you decide.', style: TextStyle(fontWeight: FontWeight.w700)),
      if (problem != null) ProblemText(problem!.message),
      Buttons([
        FilledButton(key: const Key('accept-members'), onPressed: busy ? null : () => work(() => d.acceptMembers(widget.thread, users)),
          child: Text('OK, include ${one ? 'them' : 'them all'}')),
        OutlinedButton(onPressed: busy ? null : () => leaveGroup(context, d, widget.thread), child: const Text('Leave the group')),
      ]),
    ]);
  }
}

Future<bool> leaveGroup(BuildContext context, SecureDevice d, String thread) => askThen(context, title: 'Leave this group?',
  body: 'You keep the messages you have.', action: 'Leave', danger: true, run: () => d.leaveGroup(thread));
