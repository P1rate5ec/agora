/// Writing a secure message, and how long new ones last.
library;

import 'package:material_ui/material_ui.dart';

import '../client.dart';
import 'parts.dart';

const _expiry = [(0, 'Keep'), (3600, '1 hour'), (86400, '1 day'), (7 * 86400, '7 days'), (30 * 86400, '30 days')];

/// The choices Agora will still have delivered in time: none longer than it keeps an undelivered message.
List<(int, String)> expiryChoices(int retentionDays) => [for (final e in _expiry) if (e.$1 <= retentionDays * 86400) e];

String expiryText(int at, {int? now}) {
  final s = ((at - (now ?? DateTime.now().millisecondsSinceEpoch)) / 1000).round();
  if (s < 3600) return 'Disappears in ${s < 90 ? 1 : (s / 60).round()} min';
  return s < 86400 ? 'Disappears in ${(s / 3600).round()} h' : 'Disappears in ${(s / 86400).round()} d';
}

/// "New messages: keep / 1 hour / ...", saved for the conversation.
class ExpiryField extends StatelessWidget {
  const ExpiryField({super.key, required this.device, required this.thread, required this.retentionDays, required this.label, this.onError});

  final SecureDevice device;
  final String thread, label;
  final int retentionDays;
  final void Function(Object e)? onError;

  @override
  Widget build(BuildContext context) {
    final ttl = device.conversation(thread)?.ttl ?? 0, choices = expiryChoices(retentionDays);
    return DropdownButtonFormField<int>(key: ValueKey('ttl-$ttl'), initialValue: ttl, isExpanded: true,
      decoration: InputDecoration(labelText: label, isDense: true),
      items: [for (final (v, l) in choices) DropdownMenuItem(value: v, child: Text(l)),
        // Set on another day, or with other limits: still shown as it is.
        if (!choices.any((c) => c.$1 == ttl)) DropdownMenuItem(value: ttl, child: Text(count((ttl / 60).ceil(), 'minute')))],
      onChanged: (v) => v == null ? null : device.setTtl(thread, v).catchError((Object e) => onError?.call(e)));
  }
}

class Composer extends StatefulWidget {
  const Composer({super.key, required this.device, required this.thread, required this.blocked, required this.retentionDays});

  final SecureDevice device;
  final String thread;

  /// Something above needs a decision first.
  final bool blocked;
  final int retentionDays;

  @override
  State<Composer> createState() => _ComposerState();
}

class _ComposerState extends State<Composer> with SecureWork {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _send({bool skipMissing = false}) async {
    final body = _text.text;
    if (await work(() => widget.device.send(widget.thread, body, skipMissing: skipMissing)) && mounted && _text.text == body) _text.clear();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.device.conversation(widget.thread), missing = problem?.code == 'no_devices' ? problem!.users : const <String>[];
    final some = c != null && c.group && missing.isNotEmpty && missing.length < c.members.length;
    final large = MediaQuery.textScalerOf(context).scale(10) > 13;
    final expiry = ExpiryField(device: widget.device, thread: widget.thread, retentionDays: widget.retentionDays, label: 'Disappear after');
    final send = ListenableBuilder(listenable: _text, builder: (_, _) => FilledButton(key: const Key('secure-send'),
      onPressed: busy || widget.blocked || _text.text.trim().isEmpty ? null : _send, child: Text(busy ? 'Encrypting…' : 'Send encrypted')));
    return Material(color: Theme.of(context).colorScheme.surface, child: Padding(padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 8, children: [
        // Locked while it is being encrypted, so what is sent is what is on the screen.
        TextField(key: const Key('secure-body'), controller: _text, enabled: !widget.blocked, readOnly: busy, minLines: 1, maxLines: large ? 2 : 5,
          keyboardType: TextInputType.multiline, enableIMEPersonalizedLearning: false,
          decoration: InputDecoration(labelText: 'Message', hintText: widget.blocked ? 'Decide about the change first' : null),
          onChanged: (_) => problem == null ? null : setState(() => problem = null)),
        if (problem != null) ProblemText(problem!.message),
        if (some) Buttons([OutlinedButton(key: const Key('send-others'), onPressed: busy ? null : () => _send(skipMissing: true), child: const Text('Send to the others'))]),
        if (large) ...[expiry, send] else Row(children: [Expanded(child: expiry), const SizedBox(width: 12), send]),
      ])));
  }
}
