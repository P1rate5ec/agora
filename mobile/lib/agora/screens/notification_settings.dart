import 'package:material_ui/material_ui.dart';

import '../api/mvp_models.dart';
import '../api/matching.dart' show NewFitNotice;
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'notification_delivery.dart';

export 'notification_delivery.dart' show DeliveryScreen, TimezonePicker, timeLeft, timeText;

/// Kinds with a row of their own, in the web's words (`settings.notif.kind.*`). `*` and `feed` stand for every kind
/// under them; a choice for a finer kind wins over them.
const _kinds = {
  '*': 'Everything (default)',
  'connect_request': 'Connect requests',
  'request_accepted': 'Accepted connections',
  'chat.message': 'Chat messages and mentions',
  'feed': 'Everything from the feed',
  'feed.mention': 'Feed mentions',
  'feed.follow': 'New followers',
  'group_invite': 'Group invitations',
  'group_join_request': 'Requests to join your groups',
  'group_join_approved': 'Your requests to join groups',
  'group_interview': 'Interview invitations',
  'group_interview_decision': 'Interview decisions',
};

const _channels = {'in_app': 'In the app', 'push': 'Push to your devices', 'email': 'E-mail at once',
  'email_digest': 'Daily e-mail digest'};
const _short = {'in_app': 'In app', 'push': 'Push', 'email': 'E-mail', 'email_digest': 'Digest'};

/// What reaches this member and when: channels per kind, previews, pause, quiet hours and e-mail.
class NotificationPrefsScreen extends StatelessWidget {
  const NotificationPrefsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: AgoraLoader<NotificationPrefs>(
        load: api.notificationPrefs,
        builder: (context, prefs, reload) {
          Future<void> go(Widget w) async {
            await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => w));
            await reload();
          }
          String summary(String kind) {
            final on = [for (final c in prefs.channelsOf(kind)) if (prefs.isOn(kind, c)) _short[c]!];
            return on.isEmpty ? 'Off' : on.join(' · ');
          }
          return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
            // Honest about this phone: without a push registration only the in-app list works.
            if (AgoraScope.of(context).push.registeredToken == null) const Padding(
              key: Key('push-not-set-up'), padding: EdgeInsets.fromLTRB(16, 16, 16, 0),
              child: Text('Push notifications are not set up on this phone yet. '
                'Your alerts still appear in the Alerts tab.')),
            ListTile(key: const Key('delivery'), title: const Text('Pause, quiet hours and e-mail'),
              subtitle: Text(prefs.quietStart == null ? 'Quiet hours are off'
                : 'Quiet from ${timeText(context, prefs.quietStart!)} to ${timeText(context, prefs.quietEnd ?? '')}'),
              trailing: const Icon(Icons.chevron_right), onTap: () => go(const DeliveryScreen())),
            const Divider(),
            const SectionTitle('What notifies you'),
            HelpText('In-app and push are on and the daily digest is off until you change them.'
              '${prefs.emailKinds.isEmpty ? ''
                : ' Agora can also e-mail you at once about requests, invitations and interviews.'}'),
            for (final e in _kinds.entries) ListTile(key: Key('kind-${e.key}'), title: Text(e.value),
              subtitle: Text(summary(e.key)), trailing: const Icon(Icons.chevron_right),
              onTap: () => go(KindPrefsScreen(kind: e.key, prefs: prefs))),
            const NewFitSwitch(),
            const Divider(),
            SwitchListTile(value: prefs.pushIncludeBody,
              title: const Text('Show previews in push notifications'),
              subtitle: const Text('Names and message text. Off: only "New message on Agora" goes through Apple/Google'),
              onChanged: (v) async {
                try {
                  await api.updateNotificationPrefs(pushIncludeBody: v);
                } catch (e) {
                  if (context.mounted) showAgoraError(context, e, doing: 'save');
                }
                await reload();
              }),
          ]);
        }));
  }
}

/// How one kind of notification reaches the member. Each switch applies at once; a refused one goes back.
class KindPrefsScreen extends StatefulWidget {
  const KindPrefsScreen({super.key, required this.kind, required this.prefs});

  final String kind;
  final NotificationPrefs prefs;

  @override
  State<KindPrefsScreen> createState() => _KindPrefsScreenState();
}

class _KindPrefsScreenState extends State<KindPrefsScreen> {
  late NotificationPrefs _prefs = widget.prefs;
  String? _saving;

  Future<void> _set(String channel, bool on) async {
    setState(() => _saving = channel);
    try {
      final now = await AgoraScope.of(context).agora.updateNotificationPrefs(
        kinds: {widget.kind: {...?_prefs.kinds[widget.kind], channel: on}});
      if (mounted) setState(() => _prefs = now);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'save');
    }
    if (mounted) setState(() => _saving = null);
  }

  String? _help(String channel) => switch (channel) {
    'email' when _prefs.emailOptOut => 'You stopped all e-mail from Agora except security notices, so nothing is sent. '
      'Turn it back on under Pause, quiet hours and e-mail.',
    'email' => 'Who and what kind only, never message text. Several within a few hours arrive as one e-mail, and none '
      'is sent for what you already saw here.',
    'email_digest' when _prefs.emailOptOut => 'You stopped e-mail from Agora, so no digest is sent. Turn it back on '
      'under Pause, quiet hours and e-mail.',
    'email_digest' => 'One e-mail a day with what you have not read.',
    _ => null,
  };

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(_kinds[widget.kind]!)),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      if (widget.kind == '*' || widget.kind == 'feed')
        const HelpText('Applies to every kind you did not choose for separately.'),
      for (final c in _prefs.channelsOf(widget.kind)) SwitchListTile(key: Key('$c-${widget.kind}'),
        // While it saves, the switch already shows the new choice.
        value: _prefs.isOn(widget.kind, c) != (_saving == c), title: Text(_channels[c]!),
        subtitle: _help(c) == null ? null : Text(_help(c)!),
        onChanged: _saving != null ? null : (v) => _set(c, v)),
    ]));
}

/// "Tell me when new people fit my work": shown only when the server offers it.
class NewFitSwitch extends StatefulWidget {
  const NewFitSwitch({super.key});

  @override
  State<NewFitSwitch> createState() => _NewFitSwitchState();
}

class _NewFitSwitchState extends State<NewFitSwitch> {
  NewFitNotice? _notice;
  bool _asked = false, _saving = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    AgoraScope.of(context).agora.matching.newFit().then((n) {
      if (mounted) setState(() => _notice = n);
    }, onError: (Object _) {}); // The other settings stand on their own.
  }

  Future<void> _set(bool on) async {
    setState(() => _saving = true);
    try {
      final now = await AgoraScope.of(context).agora.matching.setNewFit(on);
      if (mounted) setState(() => _notice = now);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'save');
    }
    if (mounted) setState(() => _saving = false);
  }

  @override
  Widget build(BuildContext context) => _notice?.enabled != true ? const SizedBox.shrink() : SwitchListTile(
    key: const Key('new-fit'), value: _notice!.wanted != _saving, onChanged: _saving ? null : _set,
    title: const Text('New people who fit my work'),
    subtitle: const Text('Once a week at most, and only when there are several'));
}
