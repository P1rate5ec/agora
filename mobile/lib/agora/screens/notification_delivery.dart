import 'package:material_ui/material_ui.dart';

import '../api/account_controls.dart';
import '../services.dart';
import '../timezones.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

const _pauses = {'1h': '1 hour', '8h': '8 hours', '24h': '24 hours', 'forever': 'Until I turn them back on'};

const _digests = {'daily': 'Every day', 'weekly': 'Every week'};
const _languages = {'en': 'English', 'fr': 'Français'};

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

/// Pause everything, quiet hours with their times and time zone, e-mail and its language, and a test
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
    final n = c.digestKinds, now = c.noticeKinds;
    // A server from before e-mail at once stops and starts digests only, and says nothing about the rest.
    final all = now != null;
    String kinds(int n) => '$n ${n == 1 ? 'kind' : 'kinds'} of notification';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('E-mail'),
      HelpText(c.emailAddress == null ? 'Your account has no e-mail address, so Agora cannot e-mail you.'
        : 'We send e-mail to ${c.emailAddress}.'),
      if (c.emailProblem case final String why) ...[
        Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: ProblemText(why == 'bounce'
          ? 'Mail to this address came back, so Agora stopped writing to it. Check the address, or try again if the '
            'mailbox works.'
          : 'A mail from Agora was reported as spam, so only security notices are sent to this address.')),
        Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8), child: Align(
          alignment: AlignmentDirectional.centerStart, child: OutlinedButton(key: const Key('mail-retry'),
            onPressed: () => _apply(context, api.retryMail, 'Agora writes to this address again.', reload),
            child: const Text('Write to this address again')))),
      ],
      if (c.emailOptedOut) HelpText(all ? 'You stopped all e-mail from Agora, except security notices about your account.'
        : 'You unsubscribed from e-mail digests.')
      else ...[
        HelpText(n > 0 ? 'The digest is on for ${kinds(n)}. Choose them on the previous screen.'
          : 'The digest is off. Turn on "E-mail digest" for any kind on the previous screen to get one.'),
        if (all) HelpText(now > 0 ? 'E-mail at once is on for ${kinds(now)}.'
          : 'E-mail at once is off. You can turn it on for requests, invitations and interviews on the previous screen.'),
      ],
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Align(
        alignment: AlignmentDirectional.centerStart, child: OutlinedButton(key: const Key('email-opt'),
          onPressed: () => _apply(context, () => api.setEmail(optOut: !c.emailOptedOut), switch ((all, c.emailOptedOut)) {
            (true, true) => 'Agora can e-mail you again.',
            (true, false) => 'You will get no more e-mail, except security notices.',
            (false, true) => 'E-mail digests can be sent again.',
            (false, false) => 'You will get no more e-mail digests.',
          }, reload),
          child: Text(switch ((all, c.emailOptedOut)) {
            (true, true) => 'Turn e-mail back on',
            (true, false) => 'Stop all e-mail',
            (false, true) => 'Turn e-mail digests back on',
            (false, false) => 'Stop all e-mail digests',
          })))),
      if (c.digestEvery case final String every when n > 0 && !c.emailOptedOut) Padding(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 4), child: DropdownButtonFormField<String>(
          key: ValueKey('digest-every-$every'), isExpanded: true, initialValue: _digests.containsKey(every) ? every : null,
          decoration: const InputDecoration(labelText: 'Send the digest'),
          items: [for (final e in _digests.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
          onChanged: (v) {
            if (v == null || v == every) return;
            _apply(context, () => api.setEmail(digestEvery: v), v == 'weekly' ? 'One digest a week.' : 'One digest a day.',
              reload);
          })),
      if (c.prefs.asksLanguage) Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
        child: DropdownButtonFormField<String>(key: ValueKey('email-language-${c.prefs.language}'), isExpanded: true,
          initialValue: _languages.containsKey(c.prefs.language) ? c.prefs.language : null,
          hint: const Text('English and French'),
          decoration: const InputDecoration(labelText: 'Language of the e-mail Agora sends',
            floatingLabelBehavior: FloatingLabelBehavior.always),
          items: [for (final e in _languages.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
          onChanged: (v) {
            if (v == null || v == c.prefs.language) return;
            _apply(context, () => api.setEmail(language: v), 'Agora will write to you in ${_languages[v]}.', reload);
          })),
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
