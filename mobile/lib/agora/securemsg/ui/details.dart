/// Safety numbers, people, disappearing time, quiet, report, block, leave and delete (web: ConversationDetails.tsx).
library;

import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../../widgets/loader.dart' show showAgoraSnack;
import '../client.dart';
import '../errors.dart';
import '../trust.dart' show ContactStatus;
import 'composer.dart' show ExpiryField;
import 'new_conversation.dart' show PersonPicker;
import 'parts.dart';
import 'report.dart';
import 'review.dart' show leaveGroup;

/// "Verified", "Not verified yet" or "Keys changed", never by colour alone.
class TrustTag extends StatelessWidget {
  const TrustTag(this.c, {super.key});

  final ContactView c;

  @override
  Widget build(BuildContext context) {
    final (text, glyph, color) = switch (c.status) {
      ContactStatus.verified => ('Verified', 'trust', okColor(context)),
      ContactStatus.changed => ('Keys changed', 'caution', warnColor(context)),
      ContactStatus.unverified => ('Not verified yet', null, null),
      ContactStatus.noDevices => ('No device', null, null),
      ContactStatus.unknown => ('Looking up keys…', null, null),
    };
    return Text.rich(TextSpan(children: [
      if (glyph != null) WidgetSpan(alignment: PlaceholderAlignment.middle, child: ExcludeSemantics(child: AgoraGlyph(glyph, size: 18, color: color))),
      TextSpan(text: glyph == null ? text : ' $text', style: TextStyle(color: color)),
    ]));
  }
}

class DetailsScreen extends StatefulWidget {
  const DetailsScreen({super.key, required this.device, required this.thread, required this.retentionDays, required this.maxGroup});

  final SecureDevice device;
  final String thread;
  final int retentionDays, maxGroup;

  @override
  State<DetailsScreen> createState() => _DetailsScreenState();
}

class _DetailsScreenState extends State<DetailsScreen> with SecureWork {
  SecureDevice get _d => widget.device;

  Future<void> _report(ContactView c) async {
    final sent = await openPage<bool>(context, ReportScreen(device: _d, thread: widget.thread, userId: c.userId));
    if (sent == true && mounted) showAgoraSnack(context, 'Report sent. Agora staff will look at it.');
  }

  Future<void> _block(ContactView c) async {
    final api = AgoraScope.of(context).agora;
    final done = await askThen(context, title: 'Block ${c.name}?', body: 'They are blocked everywhere on Agora. Messages from them that are '
      'still waiting are deleted.', action: 'Block', danger: true, run: () => api.block(c.userId));
    if (done && mounted) showAgoraSnack(context, '${c.name} is blocked.');
  }

  Future<void> _delete() async {
    final done = await askThen(context, title: 'Delete these messages?', body: 'They are deleted from this phone. Others keep their copies.',
      action: 'Delete', danger: true, run: () => _d.clear(widget.thread));
    if (done && mounted) Navigator.of(context).pop(true);
  }

  Future<void> _invite() async {
    final c = _d.conversation(widget.thread)!;
    await openPage<void>(context, _InviteScreen(device: _d, thread: widget.thread, max: widget.maxGroup - 1 - c.members.length));
  }

  @override
  Widget build(BuildContext context) => SecurePage(device: _d, title: (_) => const Text('Conversation details'), body: (context) {
    final c = _d.conversation(widget.thread);
    if (c == null) return const Center(child: Text('This conversation is no longer on this phone.'));
    final people = [for (final u in c.members) if (u != _d.userId) _d.contact(u)];
    final owner = c.group && c.owner == _d.userId && !c.left, other = c.group || people.isEmpty ? null : people.first;
    return PageColumn(padding: const EdgeInsets.fromLTRB(16, 8, 16, 32), children: [
      if (problem != null) ProblemText(problem!.message),
      for (final p in people) ...[
        VerifyContact(key: ValueKey(p.userId), device: _d, contact: p),
        if (c.group) Buttons([
          TextButton(onPressed: () => _report(p), child: Text('Report ${p.name}')),
          if (owner) TextButton(onPressed: () => askThen(context, title: 'Remove ${p.name}?', body: 'They keep what they already have.', action: 'Remove',
            danger: true, run: () => _d.changeMember(c.thread, 'remove', p.userId)), child: Text('Remove ${p.name} from the group')),
        ]),
        const Divider(height: 32),
      ],
      if (owner && c.members.length < widget.maxGroup - 1) ...[
        Buttons([OutlinedButton(key: const Key('invite'), onPressed: _invite, child: const Text('Add people'))]),
        const Divider(height: 32),
      ],
      if (!c.left) ...[
        ExpiryField(device: _d, thread: c.thread, retentionDays: widget.retentionDays, label: 'New messages disappear after',
          onError: (e) => mounted ? setState(() => problem = toSecureError(e)) : null),
        const HelpText('They are deleted from the devices that got them. Someone can still copy or photograph a message before that.', padding: EdgeInsets.only(top: 8, bottom: 8)),
      ],
      SwitchListTile(key: const Key('quiet'), contentPadding: EdgeInsets.zero, title: const Text('Quiet'), subtitle: const Text('No unread count for this conversation'),
        value: c.muted, onChanged: (v) => work(() => _d.setMuted(c.thread, v))),
      const Divider(height: 32),
      Buttons([
        if (other != null) ...[
          OutlinedButton(key: const Key('report'), onPressed: () => _report(other), child: Text('Report ${other.name}')),
          OutlinedButton(key: const Key('block'), onPressed: () => _block(other), child: Text('Block ${other.name}')),
        ],
        if (c.group && !c.left) OutlinedButton(key: const Key('leave'), onPressed: () => leaveGroup(context, _d, c.thread), child: const Text('Leave the group')),
        OutlinedButton(key: const Key('delete-conversation'), onPressed: _delete,
          child: Text(c.group && !c.left ? 'Delete my copy of the messages' : 'Delete this conversation')),
      ]),
    ]);
  });
}

/// The safety number with one person, and what to do with it.
class VerifyContact extends StatefulWidget {
  const VerifyContact({super.key, required this.device, required this.contact});

  final SecureDevice device;
  final ContactView contact;

  @override
  State<VerifyContact> createState() => _VerifyContactState();
}

class _VerifyContactState extends State<VerifyContact> with SecureWork {
  @override
  Widget build(BuildContext context) {
    final c = widget.contact, d = widget.device, theme = Theme.of(context).textTheme;
    final fprs = [for (final p in c.devices) p.fpr], changed = c.status == ContactStatus.changed;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
      Semantics(header: true, child: Text(c.name, style: theme.titleMedium)),
      TrustTag(c),
      if (changed) const Text('Go back to the conversation to look at the change first.'),
      if (c.status == ContactStatus.noDevices) Text('${c.name} has no device for secure messages.'),
      if (!changed && c.safetyNumber != null && fprs.isNotEmpty) ...[
        const Text(compareText),
        SafetyNumber(c.safetyNumber!),
        if (problem != null) ProblemText(problem!.message),
        Buttons([c.status == ContactStatus.verified
          ? OutlinedButton(key: const Key('clear-verify'), onPressed: busy ? null : () => askThen(context, title: 'Clear the verification?',
              body: '${c.name} counts as not verified again.', action: 'Clear', run: () => d.verify(c.userId, null)), child: const Text('Clear verification'))
          : FilledButton(key: const Key('mark-verified'), onPressed: busy ? null : () => work(() => d.verify(c.userId, fprs)),
              child: const Text('The numbers match: mark verified'))]),
      ],
      if (fprs.isNotEmpty) ExpansionTile(tilePadding: EdgeInsets.zero, childrenPadding: const EdgeInsets.only(bottom: 8), title: Text('Devices you accept (${fprs.length})', style: theme.bodyMedium),
        expandedCrossAxisAlignment: CrossAxisAlignment.start, children: [for (final p in c.devices) ...[
          FingerprintText(p.fpr),
          Text('Known since ${dayOf(p.firstSeen)}${p.unusable ? '. This key has ended, so nothing is sent to it.' : ''}', style: theme.bodySmall),
          const SizedBox(height: 8),
        ]]),
      if (c.refused.isNotEmpty) ...[
        Text('You are not using ${c.refused.length == 1 ? 'one device' : '${c.refused.length} devices'} of ${c.name}.'),
        TextButton(onPressed: busy ? null : () => work(() => d.reconsiderRefused(c.userId)), child: const Text('Look again')),
      ],
    ]);
  }
}

class _InviteScreen extends StatefulWidget {
  const _InviteScreen({required this.device, required this.thread, required this.max});

  final SecureDevice device;
  final String thread;
  final int max;

  @override
  State<_InviteScreen> createState() => _InviteScreenState();
}

class _InviteScreenState extends State<_InviteScreen> with SecureWork {
  final Map<String, String> _chosen = {};

  @override
  Widget build(BuildContext context) => SecurePage(device: widget.device, title: (_) => const Text('Add people'), body: (context) => Column(children: [
    Expanded(child: PersonPicker(device: widget.device, chosen: _chosen, max: widget.max, exclude: {...?widget.device.conversation(widget.thread)?.members},
      onChanged: () => setState(() {}))),
    if (problem != null) Padding(padding: const EdgeInsets.all(12), child: ProblemText(problem!.message)),
    Padding(padding: const EdgeInsets.all(12), child: SizedBox(width: double.infinity, child: FilledButton(key: const Key('invite-go'),
      onPressed: busy || _chosen.isEmpty ? null : () async {
        final ok = await work(() async {
          for (final u in _chosen.keys.toList()) {
            await widget.device.changeMember(widget.thread, 'invite', u);
            _chosen.remove(u); // invited: a second try does not ask them again
          }
        });
        if (!ok || !context.mounted) return;
        showAgoraSnack(context, 'Invited. They get messages once they accept.');
        Navigator.of(context).pop();
      }, child: Text(busy ? 'Working…' : 'Invite')))),
  ]));
}
