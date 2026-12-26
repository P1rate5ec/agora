import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api.dart';
import 'check_proof.dart';
import 'files.dart';
import 'models.dart';
import 'proof.dart';
import 'seals.dart' show sealState;
import 'widgets.dart';

/// One seal: what happens next, approve, check in, open released content, share the proof, erase.
class SealScreen extends StatelessWidget {
  const SealScreen({super.key, required this.sealId});
  final String sealId;

  @override
  Widget build(BuildContext context) => IpGate(module: 'seal', title: 'Seal', builder: (context) {
    final api = ipApi(context);
    return Scaffold(appBar: AppBar(title: const Text('Seal')), body: AgoraLoader<Json>(
      load: () => api.seal(sealId),
      builder: (context, x, reload) => Body(_content(context, api, x, reload))));
  });

  List<Widget> _content(BuildContext context, IpApi api, Json x, Future<void> Function() reload) {
    final mine = boolean(x['is_owner']), released = boolean(x['released']), stored = boolean(x['has_ciphertext']);
    final policy = obj(x['release_policy']);
    final blinded = x['commit_alg'] != plainAlg;
    final title = str(x['title']).isEmpty ? 'Untitled seal' : str(x['title']);
    final note = str(obj(x['meta'])['note']);
    final next = nextText(x);
    final approvers = objList(x['approvers']);

    Future<void> change(Future<Json> Function() run, String done) async {
      if (await act(context, run, done: done)) await reload();
    }

    return [
      Panel(title: title, children: [
        sealState(x),
        if (next != null) NextLine(next),
        Fact('Sealed', '${day(obj(x['timestamp'])['at'])}${mine ? '' : ' by ${str(x['owner_name'])}'}'),
        Fact('Time from', stampText(x)),
        Fact('Opening', released && x['released_at'] != null ? 'Opened ${day(x['released_at'])}' : ruleText(x)),
        if (mine) Fact('Content', stored ? 'Agora keeps an encrypted copy (Agora holds the key)' : 'Only you have it'),
        if (mine && blinded && !stored) Fact('Secret code', boolean(x['code_kept'])
          ? 'Kept by Agora and added to your proof file' : 'Only in the proof file you saved when sealing'),
        if (note.isNotEmpty) Fact('Note', note),
        ButtonRow([
          if (boolean(x['can_approve'])) FilledButton(key: const Key('seal-approve'), child: const Text('Approve opening'),
            onPressed: () async {
              if (await confirmAndRun(context, title: 'Approve opening?', action: 'Approve',
                  body: 'You can take this back until it opens.', run: () => api.approveSeal(sealId))) {
                await reload();
              }
            }),
          if (x['my_approval'] != null && !released) OutlinedButton(key: const Key('seal-take-back'),
            onPressed: () => change(() => api.takeBackApproval(sealId), 'Approval taken back'),
            child: const Text('Take my approval back')),
          if (mine && policy['type'] == 'inactivity' && !released) FilledButton(key: const Key('seal-check-in'),
            onPressed: () => change(() => api.checkIn(sealId), 'Checked in'), child: const Text('I am here: check in')),
          if (boolean(x['can_open'])) FilledButton(key: const Key('seal-content'), onPressed: () => act(context, () async {
            final p = await api.sealContent(sealId);
            final name = str(p['filename']).isEmpty ? fileName(title, '.bin') : str(p['filename']);
            await ipFiles.share(name, base64Decode(str(p['payload_b64'])), mimeType: 'application/octet-stream');
          }), child: const Text('Get the content')),
          OutlinedButton(key: const Key('seal-proof'), onPressed: () => act(context, () async {
            await ipFiles.shareJson(fileName(title, '-proof.json'), await api.sealProof(sealId));
          }), child: const Text('Share the proof file')),
          OutlinedButton(key: const Key('seal-verify'), onPressed: () => push<void>(context, CheckProofScreen(sealId: sealId)),
            child: const Text('Check a file')),
        ]),
        if (mine && !boolean(x['code_kept']) && blinded && !stored)
          small(context, 'The proof from Agora has no secret code in it. Use the file you saved when sealing.'),
        ReportContent('seal:seal', sealId, 'this seal', mine: mine),
      ]),
      if (approvers.isNotEmpty) Panel(title: 'Approvals', children: [
        for (final p in approvers) ...[
          Text(str(p['name'])),
          p['approved_at'] != null ? StateLine('Approved ${day(p['approved_at'])}', tone: Tone.ok, glyph: 'done')
            : boolean(p['gone']) ? const StateLine('Left Agora', tone: Tone.bad, glyph: 'caution')
            : const StateLine('Not yet', tone: Tone.quiet, glyph: 'wait'),
          if (mine && !released && boolean(p['gone']) && p['approved_at'] == null) Align(
            alignment: AlignmentDirectional.centerStart, child: TextButton(child: const Text('Replace this person'),
              onPressed: () async {
                final other = await pickPerson(context, exclude: {for (final a in approvers) str(a['user_id'])});
                if (other != null && context.mounted) {
                  await change(() => api.replaceApprover(sealId, str(p['user_id']), other.id), 'Replaced');
                }
              })),
          const SizedBox(height: 8),
        ],
      ]),
      if (mine && x['origin'] == 'member') Panel(title: 'Erase this seal', children: [
        small(context, "The name, note, rule, code and any stored content go for good. The bare sealed value stays in "
          "Agora's log, because later seals build on it. A proof file you downloaded still works."),
        ButtonRow([OutlinedButton(key: const Key('seal-erase'), child: const Text('Erase'), onPressed: () async {
          if (await confirmAndRun(context, title: 'Erase this seal?', body: 'This cannot be undone.', action: 'Erase for good',
              danger: true, run: () => api.eraseSeal(sealId)) && context.mounted) {
            Navigator.pop(context);
          }
        })]),
      ]),
    ];
  }
}
