import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/mvp_models.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'onboarding.dart' show agoraMinimumAge;

/// Community rules, how to report and block, and a safety contact
/// (App Store Review Guideline 1.2, user-generated content). Text comes from
/// `GET /v1/moderation/policy`; a built-in copy is shown if offline.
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
          // Adults only for now (the founder, 2026-12-12): never state a lower age than that, even if an
          // older server still answers 13.
          Text('Agora is for adults ${p.minimumAge > agoraMinimumAge ? p.minimumAge : agoraMinimumAge} and over.',
            style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 12),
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
          if (p.contactEmail.isNotEmpty) ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.mail_outline),
            title: const Text('Safety contact'),
            subtitle: Text(p.contactEmail),
            onTap: () => launchUrl(Uri(scheme: 'mailto', path: p.contactEmail))),
        ])));
  }
}
