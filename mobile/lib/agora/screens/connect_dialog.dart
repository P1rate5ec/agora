/// The connect form (web/src/components/ConnectSheet.tsx): a short note with three ways to start it and one
/// suggested time, and what the member is told when it is too soon to ask again.
library;

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/errors.dart';

/// What the form hands back: the note (may be empty) and the suggested time, if any.
typedef ConnectDraft = ({String note, DateTime? time});

/// [button, the line it starts in the note].
const connectPrompts = [
  ('What caught your eye', 'What caught my eye: '),
  ('What you hope for', 'What I hope for: '),
  ('Time you have in mind', 'Time I have in mind: '),
];

/// The note's limit (requests/router.py RequestIn).
const _noteMax = 600;

/// "Sat, Jan 2, 2027 at 3:00 PM" in the phone's own format and time zone.
String suggestedTimeWords(BuildContext context, DateTime t) {
  final m = MaterialLocalizations.of(context);
  final local = t.toLocal();
  return '${m.formatMediumDate(local)}, ${local.year} at ${m.formatTimeOfDay(TimeOfDay.fromDateTime(local))}';
}

class ConnectNoteDialog extends StatefulWidget {
  const ConnectNoteDialog({super.key, required this.name});

  final String name;

  @override
  State<ConnectNoteDialog> createState() => _ConnectNoteDialogState();
}

class _ConnectNoteDialogState extends State<ConnectNoteDialog> {
  final _ctrl = TextEditingController();
  DateTime? _time;
  bool _past = false;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  void _start(String line) {
    final n = _ctrl.text;
    var text = '${n.isNotEmpty && !n.endsWith('\n') ? '$n\n' : n}$line';
    if (text.length > _noteMax) text = text.substring(0, _noteMax);
    _ctrl.value = TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length));
  }

  Future<void> _pickTime() async {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final day = await showDatePicker(context: context, initialDate: _time ?? today, firstDate: today,
      lastDate: today.add(const Duration(days: 365)));
    if (day == null || !mounted) return;
    final at = await showTimePicker(context: context,
      initialTime: _time == null ? const TimeOfDay(hour: 12, minute: 0) : TimeOfDay.fromDateTime(_time!));
    if (at == null || !mounted) return;
    final picked = DateTime(day.year, day.month, day.day, at.hour, at.minute);
    final past = picked.isBefore(DateTime.now());
    setState(() { _past = past; if (!past) _time = picked; });
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text('Connect with ${widget.name}'),
    scrollable: true,
    content: SizedBox(width: double.maxFinite, child: Column(mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(label: 'Ideas for your note', container: true, explicitChildNodes: true,
          child: Wrap(spacing: 8, runSpacing: 4, children: [
            for (final (label, line) in connectPrompts)
              OutlinedButton(onPressed: () => _start(line), child: Text(label)),
          ])),
        const SizedBox(height: 8),
        TextField(key: const Key('connect-note'), controller: _ctrl,
          maxLength: _noteMax, minLines: 3, maxLines: 6,
          decoration: const InputDecoration(hintText: 'Say why you want to connect')),
        OutlinedButton.icon(key: const Key('connect-time'), onPressed: _pickTime,
          icon: const Icon(Icons.schedule),
          label: Text(_time == null ? 'Suggest a time to talk (optional)'
            : 'Suggested: ${suggestedTimeWords(context, _time!)}')),
        if (_time != null) TextButton(key: const Key('connect-time-clear'),
          onPressed: () => setState(() => _time = null), child: const Text('Remove the time')),
        if (_past) const Text('That time has passed. Choose a later one.'),
        const SizedBox(height: 8),
        Text('If ${widget.name} accepts, a private intro chat opens. AI agents cannot send connect requests for you.'),
      ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(key: const Key('connect-send'),
        onPressed: () => Navigator.pop<ConnectDraft>(context, (note: _ctrl.text.trim(), time: _time)),
        child: const Text('Send request')),
    ]);
}

/// Why a request did not send. Inside the waiting period this is not an error to the member: it says when.
void showSendRequestError(BuildContext context, Object e) {
  if (e is AgoraApiException && e.statusCode == 429 && e.message.startsWith('You can ask again on')) {
    showDialog<void>(context: context, builder: (c) => AlertDialog(
      title: const Text('Not just yet'),
      content: Text(e.message),
      actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('OK'))]));
    return;
  }
  showAgoraError(context, e, doing: 'send the request');
}
