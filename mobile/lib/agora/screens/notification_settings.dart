import 'package:material_ui/material_ui.dart';

import '../api/account_controls.dart';
import '../api/mvp_models.dart';
import '../services.dart';
import '../timezones.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// Kinds shown on the phone; the server also accepts finer kinds and `*`.
const _prefKinds = {
  '*': 'Everything (default)',
  'chat': 'Chat messages',
  'request': 'Requests and interviews',
  'feed': 'Feed (likes, replies, follows)',
  'group': 'Groups',
};

const _pauses = {'1h': '1 hour', '8h': '8 hours', '24h': '24 hours', 'forever': 'Until I turn them back on'};

/// What reaches this member and when: channels per kind, previews, pause, quiet hours and e-mail digests.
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
          Future<void> save(Future<void> Function() call) async {
            try {
              await call();
            } catch (e) {
              if (context.mounted) showAgoraError(context, e, doing: 'save');
            }
            await reload();
          }
          Widget channel(String kind, String title, bool value, KindPrefs Function(bool v) next, {Key? key}) =>
            SwitchListTile(key: key, dense: true, value: value,
              title: Text(title, semanticsLabel: '$title: ${_prefKinds[kind]}'),
              onChanged: (v) => save(() => api.updateNotificationPrefs(kinds: {kind: next(v)})));
          return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
            // Honest about this phone: without a push registration only the in-app list works.
            if (AgoraScope.of(context).push.registeredToken == null) const Padding(
              key: Key('push-not-set-up'), padding: EdgeInsets.fromLTRB(16, 16, 16, 0),
              child: Text('Push notifications are not set up on this phone yet. '
                'Your alerts still appear in the Alerts tab.')),
            ListTile(key: const Key('delivery'), title: const Text('Pause, quiet hours and e-mail'),
              subtitle: Text(prefs.quietStart == null ? 'Quiet hours are off'
                : 'Quiet from ${timeText(context, prefs.quietStart!)} to ${timeText(context, prefs.quietEnd ?? '')}'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () async {
                await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const DeliveryScreen()));
                await reload();
              }),
            const Divider(),
            for (final e in _prefKinds.entries) ...[
              SectionTitle(e.value),
              channel(e.key, 'Push', prefs.kind(e.key).push, (v) => prefs.kind(e.key).copyWith(push: v),
                key: Key('push-${e.key}')),
              channel(e.key, 'In the app', prefs.kind(e.key).inApp, (v) => prefs.kind(e.key).copyWith(inApp: v),
                key: Key('in-app-${e.key}')),
              channel(e.key, 'Daily e-mail digest', prefs.kind(e.key).emailDigest,
                (v) => prefs.kind(e.key).copyWith(emailDigest: v), key: Key('digest-${e.key}')),
            ],
            const Divider(),
            SwitchListTile(value: prefs.pushIncludeBody,
              title: const Text('Show previews in push notifications'),
              subtitle: const Text('Names and message text. Off: only "New message on Agora" goes through Apple/Google'),
              onChanged: (v) => save(() => api.updateNotificationPrefs(pushIncludeBody: v))),
          ]);
        }));
  }
}

TimeOfDay? _parse(String? hm) {
  final p = (hm ?? '').split(':');
  if (p.length < 2) return null;
  final h = int.tryParse(p[0]), m = int.tryParse(p[1]);
  return h == null || m == null ? null : TimeOfDay(hour: h, minute: m);
}

String _hm(TimeOfDay t) => '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

/// `22:00` in the phone's own clock style (10:00 PM or 22:00).
String timeText(BuildContext context, String hm) => _parse(hm)?.format(context) ?? hm;

/// "3 h 20 min" until [until].
String timeLeft(DateTime until, DateTime now) {
  final m = until.difference(now).inSeconds <= 0 ? 0 : (until.difference(now).inSeconds / 60).ceil();
  return [if (m >= 60) '${m ~/ 60} h', if (m % 60 > 0 || m < 60) '${m % 60} min'].join(' ');
}

/// Pause everything, quiet hours with their times and time zone, e-mail digests, and a test
/// (`GET /v1/notifications/controls`).
class DeliveryScreen extends StatelessWidget {
  const DeliveryScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Pause, quiet hours and e-mail')),
    body: AgoraLoader<DeliveryControls>(
      load: AgoraScope.of(context).agora.controls.delivery,
      builder: (context, c, reload) => ListView(padding: const EdgeInsets.only(bottom: 32), children: [
        const HelpText('Security notices about your account always reach you, even when notifications are paused '
          'or quiet.', padding: EdgeInsets.fromLTRB(16, 16, 16, 0)),
        _Pause(c: c, reload: reload),
        _Quiet(c: c, reload: reload),
        _Email(c: c, reload: reload),
        const _Test(),
      ])));
}

/// Runs [call], says how it went, then reloads. Shared by the blocks below.
Future<void> _apply(BuildContext context, Future<void> Function() call, String done,
    Future<void> Function() reload) async {
  try {
    await call();
    if (context.mounted) showAgoraSnack(context, done);
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'save');
  }
  await reload();
}

class _Pause extends StatelessWidget {
  const _Pause({required this.c, required this.reload});

  final DeliveryControls c;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora.controls;
    final now = DateTime.now();
    final paused = c.isPaused(now);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Pause all notifications'),
      if (paused) ...[
        HelpText('${c.pausedIndefinitely ? 'Notifications are paused until you turn them back on.'
          : 'Notifications are paused for ${timeLeft(c.pausedUntil!, now)} more.'} New items still collect in '
          'your Alerts tab.'),
        Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Align(
          alignment: AlignmentDirectional.centerStart, child: FilledButton(key: const Key('resume'),
            onPressed: () => _apply(context, api.resume, 'Notifications are back on.', reload),
            child: const Text('Turn notifications back on')))),
      ] else Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Wrap(spacing: 8, runSpacing: 4,
        children: [for (final e in _pauses.entries) ActionChip(key: Key('pause-${e.key}'),
          label: Text(e.value, semanticsLabel: 'Pause for: ${e.value}'),
          onPressed: () => _apply(context, () => api.pause(e.key), 'Notifications paused.', reload))])),
    ]);
  }
}

class _Quiet extends StatefulWidget {
  const _Quiet({required this.c, required this.reload});

  final DeliveryControls c;
  final Future<void> Function() reload;

  @override
  State<_Quiet> createState() => _QuietState();
}

class _QuietState extends State<_Quiet> {
  late bool _on = _saved;
  late TimeOfDay _start = _parse(widget.c.prefs.quietStart) ?? const TimeOfDay(hour: 22, minute: 0);
  late TimeOfDay _end = _parse(widget.c.prefs.quietEnd) ?? const TimeOfDay(hour: 7, minute: 0);
  // A zone the member (or the web) chose wins; UTC is the server's default, not a choice.
  late String _zone = _saved || !const {null, '', 'UTC'}.contains(widget.c.prefs.timezone)
    ? widget.c.prefs.timezone ?? guessTimezone() : guessTimezone();
  bool _busy = false;

  /// After a save (or a failed one) the server's answer decides the switch.
  bool _resync = false;

  bool get _saved => widget.c.prefs.quietStart != null && widget.c.prefs.quietEnd != null;

  Future<void> _run(Future<void> Function() call, String done) async {
    setState(() { _busy = true; _resync = true; });
    await _apply(context, call, done, widget.reload);
    if (mounted) setState(() => _busy = false);
  }

  /// Off applies at once; on opens the times, which Save keeps.
  void _switch(bool v) {
    setState(() => _on = v);
    if (v || !_saved) return;
    _run(AgoraScope.of(context).agora.controls.clearQuietHours, 'Quiet hours are off.');
  }

  @override
  void didUpdateWidget(_Quiet old) {
    super.didUpdateWidget(old);
    if (!identical(old.c, widget.c) && _resync) {
      _resync = false;
      _on = _saved;
    }
  }

  Future<void> _pick(bool start) async {
    final t = await showTimePicker(context: context, initialTime: start ? _start : _end,
      helpText: start ? 'Quiet from' : 'Quiet until');
    if (t != null && mounted) setState(() => start ? _start = t : _end = t);
  }

  Future<void> _pickZone() async {
    final z = await Navigator.of(context).push(MaterialPageRoute<String>(
      builder: (_) => TimezonePicker(current: _zone)));
    if (z != null && mounted) setState(() => _zone = z);
  }

  @override
  Widget build(BuildContext context) {
    final same = _start == _end;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Quiet hours'),
      SwitchListTile(key: const Key('quiet-on'), value: _on, onChanged: _busy ? null : _switch,
        title: const Text('Use quiet hours'),
        subtitle: const Text('During quiet hours pushes wait until the quiet time ends.')),
      if (_on) ...[
        ListTile(key: const Key('quiet-start'), title: const Text('From'), trailing: Text(_start.format(context)),
          onTap: _busy ? null : () => _pick(true)),
        ListTile(key: const Key('quiet-end'), title: const Text('Until'), trailing: Text(_end.format(context)),
          onTap: _busy ? null : () => _pick(false)),
        ListTile(key: const Key('quiet-zone'), title: const Text('Time zone'), subtitle: Text(timezoneLabel(_zone)),
          trailing: const Icon(Icons.chevron_right), onTap: _busy ? null : _pickZone),
        if (same) const Padding(padding: EdgeInsets.symmetric(horizontal: 16),
          child: ProblemText('Choose two different times.')),
        Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 0), child: Align(
          alignment: AlignmentDirectional.centerStart, child: FilledButton(key: const Key('quiet-save'),
            onPressed: _busy || same ? null : () => _run(() => AgoraScope.of(context).agora.controls.setQuietHours(
              start: _hm(_start), end: _hm(_end), timezone: _zone),
              'Quiet from ${_start.format(context)} to ${_end.format(context)}.'),
            child: const Text('Save quiet hours')))),
      ],
    ]);
  }
}

/// Searchable list of time zones; returns the IANA name.
class TimezonePicker extends StatefulWidget {
  const TimezonePicker({super.key, required this.current});

  final String current;

  @override
  State<TimezonePicker> createState() => _TimezonePickerState();
}

class _TimezonePickerState extends State<TimezonePicker> {
  String _q = '';

  @override
  Widget build(BuildContext context) {
    final names = {widget.current, for (final (n, _, _) in timezones) n};
    final q = _q.trim().toLowerCase();
    final shown = [for (final n in names) if (timezoneLabel(n).toLowerCase().contains(q)) n];
    return Scaffold(
      appBar: AppBar(title: const Text('Time zone')),
      body: Column(children: [
        Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: TextField(key: const Key('zone-search'),
          decoration: const InputDecoration(labelText: 'Search a city', prefixIcon: Icon(Icons.search_rounded)),
          onChanged: (v) => setState(() => _q = v))),
        Expanded(child: shown.isEmpty
          ? emptyList('No city matches. Try the largest city in your time zone.')
          : ListView.builder(itemCount: shown.length, itemBuilder: (context, i) => ListTile(
              title: Text(timezoneLabel(shown[i])), selected: shown[i] == widget.current,
              trailing: shown[i] == widget.current ? const Icon(Icons.check_rounded, semanticLabel: 'Chosen') : null,
              onTap: () => Navigator.pop(context, shown[i])))),
      ]));
  }
}

class _Email extends StatelessWidget {
  const _Email({required this.c, required this.reload});

  final DeliveryControls c;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora.controls;
    final n = c.digestKinds;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('E-mail'),
      HelpText(c.emailAddress == null ? 'Your account has no e-mail address, so Agora cannot e-mail you.'
        : 'We send e-mail to ${c.emailAddress}.'),
      HelpText(c.emailOptedOut ? 'You unsubscribed from e-mail digests.'
        : n > 0 ? 'Daily digest is on for $n ${n == 1 ? 'kind' : 'kinds'} of notification.'
        : 'Daily digest is off. Turn on "Daily e-mail digest" for any kind on the previous screen to get one.'),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Align(
        alignment: AlignmentDirectional.centerStart, child: OutlinedButton(key: const Key('email-opt'),
          onPressed: () => _apply(context, () => api.setEmail(optOut: !c.emailOptedOut),
            c.emailOptedOut ? 'E-mail digests can be sent again.' : 'You will get no more e-mail digests.', reload),
          child: Text(c.emailOptedOut ? 'Turn e-mail digests back on' : 'Stop all e-mail digests')))),
      SwitchListTile(key: const Key('email-body'), value: c.emailIncludeBody,
        title: const Text('Include message text in e-mail digests'), subtitle: const Text('Off: titles only.'),
        onChanged: (v) => _apply(context, () => api.setEmail(includeBody: v),
          v ? 'Digests will include message text.' : 'Digests will show titles only.', reload)),
    ]);
  }
}

class _Test extends StatelessWidget {
  const _Test();

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    const SectionTitle('Check that it works'),
    Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Align(
      alignment: AlignmentDirectional.centerStart, child: OutlinedButton(key: const Key('send-test'),
        onPressed: () async {
          try {
            final n = await AgoraScope.of(context).agora.controls.sendTest();
            if (context.mounted) {
              showAgoraSnack(context, n > 0 ? 'Test sent. It should appear in a moment.'
                : 'Test added to your Alerts. No phone or browser is set up for push yet.');
            }
          } catch (e) {
            if (context.mounted) showAgoraError(context, e, doing: 'send a test');
          }
        },
        child: const Text('Send a test notification')))),
  ]);
}
