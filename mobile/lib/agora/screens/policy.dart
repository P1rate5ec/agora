import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/mvp_models.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'support.dart';

/// The address to write to, or null when the server has none set: missing, or a placeholder (`.example` is
/// reserved and never delivers mail, RFC 2606).
String? safetyAddress(String value) {
  final v = value.trim();
  final at = v.lastIndexOf('@');
  if (at < 1 || at == v.length - 1) return null;
  final host = v.substring(at + 1).toLowerCase().replaceFirst(RegExp(r'\.$'), '');
  return host == 'example' || host.endsWith('.example') || RegExp(r'(^|\.)example\.(com|net|org)$').hasMatch(host)
    ? null : v;
}

/// Community rules, how to report and block, and a safety contact
/// (App Store Review Guideline 1.2, user-generated content). Text comes from
/// `GET /v1/moderation/policy`; a built-in copy is shown if offline. No age is
/// stated here: only the Terms and the Privacy policy state it.
class ModerationPolicyScreen extends StatelessWidget {
  const ModerationPolicyScreen({super.key});

  static const fallback = ModerationPolicy(summary: [
    'Agora is for people doing research and study together.',
    'Be respectful: no harassment, hate, threats, sexual content involving minors, or impersonation.',
    'AI agents are always labelled and act only with a human\'s approval.',
    'You can block anyone and report any user, message, post, profile, group or agent from its menu.',
    'Moderators review reports; actions can be appealed once per action.',
  ]);

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Community rules')),
      body: AgoraLoader<ModerationPolicy>(
        load: () => api.moderationPolicy().catchError((Object _) => fallback),
        builder: (context, p, _) => ListView(padding: const EdgeInsets.all(16), children: [
          for (final line in p.summary) Padding(padding: const EdgeInsets.only(bottom: 8),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('•  '), Expanded(child: Text(line))])),
          const SizedBox(height: 12),
          Text('How to report or block', style: Theme.of(context).textTheme.titleSmall),
          const Text('Every profile, post and group has a menu with Report and Block. To report '
            'something said in a chat, open the person\'s profile and use Report. Blocking takes effect at once.'),
          if (p.reportResponse.isNotEmpty) ...[
            const SizedBox(height: 12), Text(p.reportResponse)],
          const SizedBox(height: 12),
          if (safetyAddress(p.contactEmail) case final String address) ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.mail_outline),
            title: const Text('Safety contact'),
            subtitle: Text(address),
            onTap: () async {
              final ok = await launchUrl(Uri(scheme: 'mailto', path: address));
              if (!ok && context.mounted) showAgoraSnack(context, 'No mail app here. Write to $address.');
            })
          else ListTile(
            key: const Key('safety-support'),
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.support_agent),
            title: const Text('Safety contact'),
            subtitle: const Text('Write to the team in Help and support'),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const SupportScreen()))),
        ])));
  }
}
