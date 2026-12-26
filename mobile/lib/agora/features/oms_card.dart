/// One Over My Shoulder request with what each side can do about it.
library;

import 'package:material_ui/material_ui.dart';

import '../screens/profile.dart' show ReportDialog;
import '../screens/requests.dart' show openJitsi;
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import '../widgets/safety_menu.dart';
import 'features_client.dart';

/// One sentence for where the request stands, from the viewer's side.
String helpStatus(HelpRequest r) {
  final asker = r.role != 'helper';
  final other = (asker ? r.helperName : r.requesterName) ?? 'the other person';
  if (r.role == 'pinged') {
    return r.state == 'dispatching' ? 'Someone needs help with this now.' : 'This request has closed.';
  }
  return switch (r.state) {
    'dispatching' => 'Looking for a helper.',
    'unanswered' => 'Nobody free picked this up.',
    'matched' => asker ? '$other is ready to help you.' : 'You are helping $other.',
    'completed' => asker ? 'Finished. $other helped you.' : 'Finished. You helped $other.',
    _ => 'Closed.',
  };
}

/// Shows the on-camera rules; true when the member agrees.
Future<bool> agreeToCamera(BuildContext context, HelpRequest r) async =>
  await showDialog<bool>(context: context, builder: (c) => AlertDialog(
    title: const Text('Before you go on camera'),
    content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [for (final n in r.notices) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(n))])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Not now')),
      FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Agree and join')),
    ])) ?? false;

class HelpCard extends StatelessWidget {
  const HelpCard({super.key, required this.request, required this.reload});

  final HelpRequest request;
  final Future<void> Function() reload;

  HelpRequest get r => request;

  Future<void> _run(BuildContext context, Future<void> Function() run) async {
    try {
      await run();
    } catch (e) {
      if (context.mounted) showAgoraError(context, e);
    }
    await reload();
  }

  /// Join, after the on-camera rules. [accept] first takes the request (helper).
  Future<void> _join(BuildContext context, {bool accept = false}) async {
    final c = AgoraScope.of(context).features;
    if ((accept || !r.cameraAck) && !await agreeToCamera(context, r)) return;
    if (!context.mounted) return;
    await _run(context, () async {
      if (accept) {
        await c.acceptHelp(r.id);
      } else if (!r.cameraAck) {
        await c.helpAction(r.id, 'camera-notice');
      }
      final s = await c.helpSession(r.id);
      // Switching to the rear camera is in the call's own screen.
      if (context.mounted) await openJitsi(context, s.url);
    });
  }

  Future<void> _confirm(BuildContext context, String title, String button, String action) async {
    final c = AgoraScope.of(context).features;
    await confirmAndRun(context, title: title, action: button, run: () => c.helpAction(r.id, action));
    await reload();
  }

  Future<void> _rate(BuildContext context) async {
    final c = AgoraScope.of(context).features;
    final out = await showDialog<(int, bool)>(context: context,
      builder: (_) => _RateDialog(canThank: r.role == 'requester'));
    if (out == null || !context.mounted) return;
    await _run(context, () async {
      final thanks = await c.rateHelp(r.id, stars: out.$1, thank: out.$2);
      if (context.mounted) {
        showAgoraSnack(context, switch (thanks) {
          'sent' => 'Rating saved and thank-you sent.',
          'unavailable' => 'Rating saved. Thank-you notes are not available here yet.',
          'failed' => 'Rating saved. The thank-you could not be sent.',
          _ => 'Rating saved.',
        });
      }
    });
  }

  Future<void> _report(BuildContext context) async {
    final c = AgoraScope.of(context).features;
    final out = await showDialog<(String, String)>(context: context, builder: (_) => const ReportDialog());
    if (out == null || !context.mounted) return;
    await _run(context, () async {
      await c.reportHelp(r.id, out.$1, out.$2);
      if (context.mounted) showAgoraSnack(context, 'Report sent to moderators');
    });
  }

  @override
  Widget build(BuildContext context) {
    final services = AgoraScope.of(context);
    final c = services.features;
    final asker = r.role == 'requester';
    final live = r.state == 'matched' && r.role != 'pinged';
    final otherId = asker ? r.helperId : r.requesterId;
    final otherName = asker ? r.helperName : r.requesterName;
    return Card(margin: const EdgeInsets.symmetric(vertical: 6), child: Padding(padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(r.instrument, style: Theme.of(context).textTheme.titleMedium)),
          if (r.role != 'pinged' && otherId != null && otherName != null) SafetyMenu(name: otherName,
            onReport: () => _report(context),
            onBlock: () async {
              await confirmBlock(context, otherName, () => services.agora.block(otherId));
              await reload();
            }),
        ]),
        Text(r.problem),
        const SizedBox(height: 4),
        Text(helpStatus(r), style: Theme.of(context).textTheme.bodySmall),
        if (r.urgency == 'high') const Text('Urgent'),
        // Before accepting there is no menu for the person: what they wrote can still be reported.
        if (r.role == 'pinged') ReportContent('overmyshoulder:request', r.id, 'this request'),
        if (live) CheckboxListTile(contentPadding: EdgeInsets.zero, value: r.recordingConsent,
          controlAffinity: ListTileControlAffinity.leading,
          title: const Text('I agree to recording (needs both of you)'),
          onChanged: (v) => _run(context, () => c.helpRecording(r.id, v ?? false))),
        Wrap(spacing: 8, runSpacing: 4, children: [
          if (r.role == 'pinged' && r.state == 'dispatching') ...[
            FilledButton(onPressed: () => _join(context, accept: true), child: const Text('Help now')),
            TextButton(onPressed: () => _run(context, () => c.helpAction(r.id, 'decline')), child: const Text('Not me')),
            TextButton(onPressed: () => _report(context), child: const Text('Report')),
          ],
          if (live) ...[
            FilledButton(onPressed: () => _join(context), child: const Text('Join video')),
            TextButton(onPressed: () => _run(context, () => c.helpAction(r.id, 'complete')),
              child: const Text('Mark as done')),
            if (asker) TextButton(onPressed: () => _confirm(context, 'Ask someone else instead?', 'Ask others', 'no-show'),
              child: const Text('They did not show up'))
            else TextButton(onPressed: () => _confirm(context, 'Step back so others can be asked?', 'Step back', 'leave'),
              child: const Text('I cannot help after all')),
          ],
          if (asker && const ['dispatching', 'matched', 'unanswered'].contains(r.state))
            TextButton(onPressed: () => _confirm(context, 'Cancel this request?', 'Cancel it', 'cancel'),
              child: const Text('Cancel request')),
          if (r.state == 'completed' && r.role != 'pinged' && !r.rated)
            TextButton(onPressed: () => _rate(context), child: const Text('Rate the session')),
        ]),
      ])));
  }
}

class _RateDialog extends StatefulWidget {
  const _RateDialog({required this.canThank});

  final bool canThank;

  @override
  State<_RateDialog> createState() => _RateDialogState();
}

class _RateDialogState extends State<_RateDialog> {
  int _stars = 5;
  bool _thank = false;

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('How did it go?'),
    content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
      DropdownButtonFormField<int>(initialValue: _stars, isExpanded: true, decoration: const InputDecoration(labelText: 'Rating'),
        items: const [
          DropdownMenuItem(value: 5, child: Text('5 - Very good')),
          DropdownMenuItem(value: 4, child: Text('4 - Good')),
          DropdownMenuItem(value: 3, child: Text('3 - Fine')),
          DropdownMenuItem(value: 2, child: Text('2 - Poor')),
          DropdownMenuItem(value: 1, child: Text('1 - Bad')),
        ],
        onChanged: (v) => _stars = v ?? _stars),
      if (widget.canThank) CheckboxListTile(contentPadding: EdgeInsets.zero, value: _thank,
        onChanged: (v) => setState(() => _thank = v ?? false),
        title: const Text('Also thank them publicly, naming you and the instrument')),
    ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(onPressed: () => Navigator.pop(context, (_stars, _thank)), child: const Text('Save rating')),
    ]);
}
