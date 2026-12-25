import 'package:material_ui/material_ui.dart';

import '../api/care.dart';
import '../features/feature_parts.dart' show openAddress, openScreen;
import 'feedback.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';

/// Agora's website (`--dart-define=AGORA_WEB_URL=https://app.example`), for
/// the pages kept there: Help, Terms, Privacy and Rules. Empty: no links shown.
const agoraWebUrl = String.fromEnvironment('AGORA_WEB_URL');

/// The address of a website page, or null when no website is configured.
Uri? webPage(String path, {String base = agoraWebUrl}) {
  final b = base.trim();
  if (b.isEmpty) return null;
  final u = Uri.tryParse(b.endsWith('/') ? b.substring(0, b.length - 1) : b);
  if (u == null || !u.hasScheme || u.host.isEmpty) return null;
  final q = path.indexOf('?'); // "/folklore?tab=mine": the part after it stays a query
  return u.replace(path: '${u.path}${q < 0 ? path : path.substring(0, q)}', query: q < 0 ? null : path.substring(q + 1));
}

const _statusText = {'open': 'With Agora', 'waiting': 'Agora replied', 'closed': 'Closed'};

/// Help and support (Settings): the help and legal pages on the website, and
/// messages to Agora's support team (`/v1/support/tickets`).
class SupportScreen extends StatefulWidget {
  const SupportScreen({super.key, this.webBase = agoraWebUrl});

  final String webBase;

  @override
  State<SupportScreen> createState() => _SupportScreenState();
}

class _SupportScreenState extends State<SupportScreen> {
  int _version = 0;

  static const _pages = [('Help centre', '/help'), ('Terms of Service', '/terms'), ('Privacy policy', '/privacy'),
    ('Community rules', '/rules'), ('System status', '/status')];

  @override
  Widget build(BuildContext context) {
    final care = AgoraScope.of(context).agora.care;
    final links = [for (final (label, path) in _pages)
      if (webPage(path, base: widget.webBase) case final Uri u) (label, u)];
    return Scaffold(
      appBar: AppBar(title: const Text('Help and support')),
      floatingActionButton: FloatingActionButton.extended(key: const Key('new-ticket'),
        icon: const Icon(Icons.edit_rounded), label: const Text('Contact support'),
        onPressed: () async {
          final sent = await Navigator.of(context).push(MaterialPageRoute<bool>(
            builder: (_) => const NewTicketScreen()));
          if (sent == true && mounted) setState(() => _version++);
        }),
      body: AgoraLoader<List<SupportTicket>>(
        key: ValueKey(_version),
        load: care.tickets,
        builder: (context, tickets, reload) => ListView(padding: const EdgeInsets.only(bottom: 88), children: [
          for (final (label, url) in links) ListTile(title: Text(label),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => openAddress(context, '$url')),
          ListTile(key: const Key('give-feedback'), title: const Text('How is Agora for you?'),
            subtitle: const Text('Rate it and tell us what to change. The team reads every answer.'),
            trailing: const Icon(Icons.chevron_right), onTap: () async {
              final sent = await openScreen<Object?>(context, const FeedbackScreen());
              if (sent != null && context.mounted) showAgoraSnack(context, 'Thank you. The team will read it.');
            }),
          const Divider(),
          Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
            child: Text('Your messages to support', style: Theme.of(context).textTheme.titleSmall)),
          if (tickets.isEmpty) const Padding(padding: EdgeInsets.all(16),
            child: Text('Nothing yet. Use Contact support to write to the team.')),
          for (final t in tickets) ListTile(
            title: Text(t.subject, maxLines: 1, overflow: TextOverflow.ellipsis),
            subtitle: Text(_statusText[t.status] ?? t.status),
            trailing: const Icon(Icons.chevron_right),
            onTap: () async {
              await Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => TicketScreen(ticketId: t.id)));
              await reload();
            }),
        ])));
  }
}

class NewTicketScreen extends StatefulWidget {
  const NewTicketScreen({super.key});

  @override
  State<NewTicketScreen> createState() => _NewTicketScreenState();
}

class _NewTicketScreenState extends State<NewTicketScreen> {
  final _subject = TextEditingController();
  final _body = TextEditingController();
  String _category = 'account';
  String? _problem;
  bool _busy = false;

  @override
  void dispose() {
    _subject.dispose();
    _body.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final subject = _subject.text.trim(), body = _body.text.trim();
    // Same limits as the server (support/router.py TicketIn), said in plain words first.
    final problem = subject.length < 3 ? 'Add a short subject.'
      : body.length < 10 ? 'Tell us a little more, at least a sentence.' : null;
    setState(() => _problem = problem);
    if (problem != null) return;
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.care.openTicket(category: _category, subject: subject, body: body);
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'send your message');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Contact support'), actions: [
      TextButton(key: const Key('ticket-send'), onPressed: _busy ? null : _send, child: const Text('Send'))]),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      DropdownButtonFormField<String>(initialValue: _category, isExpanded: true,
        decoration: const InputDecoration(labelText: 'What is it about?'),
        items: [for (final e in CareClient.ticketCategories.entries)
          DropdownMenuItem(value: e.key, child: Text(e.value))],
        onChanged: (v) => setState(() => _category = v ?? 'account')),
      TextField(key: const Key('ticket-subject'), controller: _subject, maxLength: 200,
        decoration: const InputDecoration(labelText: 'Subject')),
      TextField(key: const Key('ticket-body'), controller: _body, maxLines: 8, maxLength: 5000,
        decoration: const InputDecoration(labelText: 'What happened?',
          helperText: 'Do not include passwords or codes.')),
      if (_problem != null) Padding(padding: const EdgeInsets.only(top: 8),
        child: Text(_problem!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
    ]));
}

class TicketScreen extends StatefulWidget {
  const TicketScreen({super.key, required this.ticketId});

  final String ticketId;

  @override
  State<TicketScreen> createState() => _TicketScreenState();
}

class _TicketScreenState extends State<TicketScreen> {
  final _reply = TextEditingController();
  int _version = 0;
  bool _busy = false;

  @override
  void dispose() {
    _reply.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() call, String doing) async {
    setState(() => _busy = true);
    try {
      await call();
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: doing);
    }
    if (mounted) setState(() { _busy = false; _version++; });
  }

  @override
  Widget build(BuildContext context) {
    final care = AgoraScope.of(context).agora.care;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Support')),
      body: AgoraLoader<SupportTicket>(
        key: ValueKey(_version),
        load: () => care.ticket(widget.ticketId),
        builder: (context, t, _) => ListView(padding: const EdgeInsets.all(16), children: [
          Text(t.subject, style: theme.textTheme.titleMedium),
          Text(_statusText[t.status] ?? t.status, style: theme.textTheme.bodySmall),
          const SizedBox(height: 12),
          for (final m in t.messages) Align(
            alignment: m.fromStaff ? Alignment.centerLeft : Alignment.centerRight,
            child: Container(margin: const EdgeInsets.only(bottom: 8), padding: const EdgeInsets.all(12),
              constraints: const BoxConstraints(maxWidth: 480),
              decoration: BoxDecoration(borderRadius: BorderRadius.circular(12),
                color: m.fromStaff ? theme.colorScheme.surfaceContainerHighest : theme.colorScheme.primaryContainer),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(m.fromStaff ? 'Agora support' : 'You', style: theme.textTheme.labelSmall),
                Text(m.body)]))),
          if (t.status != 'closed') ...[
            TextField(key: const Key('ticket-reply'), controller: _reply, maxLines: 4, maxLength: 5000,
              decoration: const InputDecoration(labelText: 'Reply')),
            Wrap(alignment: WrapAlignment.end, spacing: 8, children: [
              TextButton(onPressed: _busy ? null : () => _run(() => care.closeTicket(t.id), 'close this'),
                child: const Text('Close, this is solved')),
              FilledButton(key: const Key('ticket-reply-send'), onPressed: _busy ? null : () {
                final text = _reply.text.trim();
                if (text.isEmpty) return;
                _run(() async {
                  await care.replyToTicket(t.id, text);
                  _reply.clear();
                }, 'send your reply');
              }, child: const Text('Send')),
            ]),
          ],
        ])));
  }
}
