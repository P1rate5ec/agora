import 'package:material_ui/material_ui.dart';

import '../crash_report.dart';
import '../widgets/error_reports_tile.dart';
import '../api/account_controls.dart';
import '../api/agora_models.dart';
import '../api/mvp_models.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'profile_preview.dart';
import 'recognition.dart';
import 'reputation.dart' show RankPrivacy;

String fieldLabel(String f) => f.replaceAll('_', ' ').replaceFirstMapped(
  RegExp('^.'), (m) => m[0]!.toUpperCase());

/// Switch name (`account/privacy_routes.py`) to its words: the same as the web's privacy checkup.
const _switchText = {
  'appear_in_search': ('Show me in people search', 'Off: other members do not find you when they search for people. '
    'Your connections and groups still see you.'),
  'discoverable_by_email': ('Let people who know my e-mail address find me', 'Off: someone who knows your e-mail '
    'address cannot use it to find your profile.'),
  'search_engine_indexing': ('Let search engines show my public profile', 'Off: search engines are asked not to '
    'list your public profile.'),
  'show_online_status': ('Show when I am online', 'Off: others do not see when you are active in chat.'),
  'read_receipts': ('Send read receipts', 'Off: others do not see when you have read their messages, and you do '
    'not see theirs.'),
};

/// Privacy (Settings): who can find this member and what others see of their activity.
class PrivacyScreen extends StatelessWidget {
  const PrivacyScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Privacy')),
    body: AgoraLoader<PrivacySwitches>(
      load: AgoraScope.of(context).agora.controls.privacy,
      builder: (context, p, _) => _Switches(initial: p)));
}

class _Switches extends StatefulWidget {
  const _Switches({required this.initial});

  final PrivacySwitches initial;

  @override
  State<_Switches> createState() => _SwitchesState();
}

class _SwitchesState extends State<_Switches> {
  late PrivacySwitches _p = widget.initial;
  String? _saving;

  @override
  void didUpdateWidget(_Switches old) {
    super.didUpdateWidget(old);
    if (!identical(old.initial, widget.initial)) _p = widget.initial;
  }

  Future<void> _set(String key, bool on) async {
    final before = _p;
    setState(() { _p = _p.having(key, on); _saving = key; });
    try {
      final now = await AgoraScope.of(context).agora.controls.setPrivacy(key, on);
      if (mounted) setState(() => _p = now.values.isEmpty ? _p : now);
    } catch (e) {
      // The switch goes back to what the server still has.
      if (mounted) {
        setState(() => _p = before);
        showAgoraError(context, e, doing: 'save');
      }
    } finally {
      if (mounted) setState(() => _saving = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    Widget item(String k) => SwitchListTile(key: Key('privacy-$k'), value: _p.values[k]!,
      title: Text(_switchText[k]!.$1), subtitle: Text(_switchText[k]!.$2),
      onChanged: _saving != null ? null : (v) => _set(k, v));
    List<Widget> some(List<String> keys) => [for (final k in keys) if (_p.values.containsKey(k)) item(k)];
    return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
      const SectionTitle('How people can find you'),
      ...some(const ['appear_in_search', 'discoverable_by_email', 'search_engine_indexing']),
      const SectionTitle('Your activity'),
      ...some(const ['show_online_status', 'read_receipts']),
      if (CrashReporter.instance case final reporter?) ErrorReportsTile(reporter: reporter),
      const OverlapSection(),
      const RecognitionSection(),
      const RankPrivacy(),
      const SectionTitle('Your profile'),
      ListTile(key: const Key('privacy-fields'), title: const Text('Who sees each field'),
        subtitle: const Text('Public, followers, connections or only you'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const VisibilityScreen()))),
    ]);
  }
}

/// Level (profile/schemas.py Level) to its word on screen.
const visibilityWords = {'public': 'Public', 'followers': 'Followers', 'matches': 'Connections', 'private': 'Only me'};

/// Who sees each profile field (`PATCH /v1/profile/me {visibility}`).
class VisibilityScreen extends StatelessWidget {
  const VisibilityScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Profile visibility')),
      body: AgoraLoader<AgoraProfile>(
        load: api.myProfile,
        builder: (context, p, reload) => ListView(padding: const EdgeInsets.only(bottom: 32), children: [
          const Padding(padding: EdgeInsets.all(16), child: Text(
            'Public: anyone. Followers: people who follow you. Connections: people you are connected with. '
            'Only me: nobody else.')),
          ListTile(key: const Key('what-others-see'), title: const Text('What others see'),
            subtitle: const Text('Your profile through somebody else’s eyes'), trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const ProfilePreviewScreen()))),
          const Divider(),
          for (final f in profileContentFields) ActionRow(
            title: Text(fieldLabel(f)),
            actions: [Semantics(label: 'Who sees ${fieldLabel(f).toLowerCase()}', child: DropdownButton<String>(
              key: Key('vis-$f'),
              isExpanded: MediaQuery.textScalerOf(context).scale(10) > 13, // on its own line then (ActionRow)
              value: visibilityLevels.contains(p.visibility[f]) ? p.visibility[f] : 'private',
              items: [for (final l in visibilityLevels) DropdownMenuItem(value: l, child: Text(visibilityWords[l]!))],
              onChanged: (l) async {
                if (l == null) return;
                try {
                  await api.setVisibility({f: l});
                } catch (e) {
                  if (context.mounted) showAgoraError(context, e, doing: 'save');
                }
                await reload();
              }))]),
        ])));
  }
}
