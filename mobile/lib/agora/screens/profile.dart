import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../career_stages.dart';
import '../features/features_hub.dart' show AssistsBadge;
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/errors.dart';
import '../widgets/member_avatar.dart';
import '../widgets/post_list.dart';
import 'avatar_builder.dart';
import 'profile_actions.dart';

/// Profile: own profile (view + edit) when [userId] is null, otherwise
/// another person's visible profile with Block and Report.
class ProfileScreen extends StatelessWidget {
  const ProfileScreen({super.key, this.userId});

  final String? userId;

  bool get isMe => userId == null;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final body = AgoraLoader<AgoraProfile>(
      load: () => isMe ? api.myProfile() : api.profileOf(userId!),
      builder: (context, p, reload) => ListView(
        padding: const EdgeInsets.all(16),
        children: [
          ProfileDetails(profile: p),
          if (AgoraScope.of(context).launchFeatures.isOn(Feature.assists)) AssistsBadge(userId: p.userId),
          const SizedBox(height: 16),
          if (isMe)
            FilledButton.icon(
              icon: const Icon(Icons.edit), label: const Text('Edit profile'),
              onPressed: () async {
                final saved = await Navigator.of(context).push<bool>(MaterialPageRoute(
                  builder: (_) => EditProfileScreen(profile: p)));
                if (saved == true) await reload();
              })
          else
            PersonActions(profile: p),
          const SizedBox(height: 8),
          if (isMe) ListTile(key: const Key('profile-avatar'), contentPadding: EdgeInsets.zero,
            title: const Text('Your avatar'), subtitle: const Text('Build one or use your own picture'),
            trailing: const Icon(Icons.chevron_right), onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => const AvatarScreen()))),
          ListTile(key: const Key('profile-posts'), contentPadding: EdgeInsets.zero, title: Text(isMe ? 'My posts' : 'Posts'),
            trailing: const Icon(Icons.chevron_right), onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => MemberPostsScreen(userId: p.userId, own: isMe,
                name: p.displayName.isEmpty ? 'this member' : p.displayName)))),
        ]));
    if (isMe) return body;
    return Scaffold(appBar: AppBar(title: const Text('Profile')), body: body);
  }
}

class ProfileDetails extends StatelessWidget {
  const ProfileDetails({super.key, required this.profile});

  final AgoraProfile profile;

  @override
  Widget build(BuildContext context) {
    final p = profile;
    final t = Theme.of(context).textTheme;
    Widget section(String title, List<String> items) => items.isEmpty
      ? const SizedBox.shrink()
      : Padding(padding: const EdgeInsets.only(top: 12), child: Column(
          crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: t.titleSmall),
            Wrap(spacing: 6, runSpacing: 4, children: [for (final i in items) Chip(label: Text(i))]),
          ]));
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        MemberAvatar(userId: p.userId, name: p.displayName, size: 72),
        const SizedBox(width: 16),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(p.displayName.isEmpty ? 'Unnamed researcher' : p.displayName, style: t.headlineSmall),
          if (p.careerStage != null) Text(careerStageLabel(p.careerStage!), style: t.bodyMedium),
        ])),
      ]),
      if (p.bio.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text(p.bio)),
      section('Fields', p.fields),
      section('Methods', p.methods),
      section('Topics', p.topics),
      section('Looking for', p.goals),
      section('Languages', p.languages),
      if (p.openQuestions.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Open questions', style: t.titleSmall),
          for (final q in p.openQuestions) Text('• $q'),
        ])),
      if (p.availability != null && p.availability!.isNotEmpty) Padding(
        padding: const EdgeInsets.only(top: 12), child: Text('Availability: ${p.availability}')),
      if (p.onboarding != null && !p.onboarding!.completed) Padding(
        padding: const EdgeInsets.only(top: 12),
        child: Text('Profile ${(p.onboarding!.completeness * 100).round()}% complete')),
    ]);
  }
}

/// Picks a report reason and optional details. Returns (reason, details).
class ReportDialog extends StatefulWidget {
  const ReportDialog({super.key});

  @override
  State<ReportDialog> createState() => _ReportDialogState();
}

class _ReportDialogState extends State<ReportDialog> {
  String _reason = 'spam';
  final _details = TextEditingController();

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Report'),
    content: Column(mainAxisSize: MainAxisSize.min, children: [
      DropdownButton<String>(value: _reason, isExpanded: true,
        items: [for (final r in reportReasons)
          DropdownMenuItem(value: r, child: Text(r.replaceAll('_', ' ')))],
        onChanged: (v) => setState(() => _reason = v ?? _reason)),
      TextField(controller: _details, maxLength: 2000, maxLines: 3,
        decoration: const InputDecoration(hintText: 'Details (optional)')),
    ]),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(onPressed: () => Navigator.pop(context, (_reason, _details.text.trim())),
        child: const Text('Send report')),
    ]);
}

List<String> splitList(String text) =>
  [for (final s in text.split(',')) if (s.trim().isNotEmpty) s.trim()];

class EditProfileScreen extends StatefulWidget {
  const EditProfileScreen({super.key, required this.profile});

  final AgoraProfile profile;

  @override
  State<EditProfileScreen> createState() => _EditProfileScreenState();
}

class _EditProfileScreenState extends State<EditProfileScreen> {
  late final _name = TextEditingController(text: widget.profile.displayName);
  late final _bio = TextEditingController(text: widget.profile.bio);
  late final _fields = TextEditingController(text: widget.profile.fields.join(', '));
  late final _methods = TextEditingController(text: widget.profile.methods.join(', '));
  late final _topics = TextEditingController(text: widget.profile.topics.join(', '));
  late final _availability = TextEditingController(text: widget.profile.availability ?? '');
  bool _saving = false;

  @override
  void dispose() {
    for (final c in [_name, _bio, _fields, _methods, _topics, _availability]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    try {
      await AgoraScope.of(context).agora.updateProfile(ProfileUpdate(
        displayName: _name.text.trim(), bio: _bio.text.trim(),
        fields: splitList(_fields.text), methods: splitList(_methods.text),
        topics: splitList(_topics.text), availability: _availability.text.trim()));
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'save');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Edit profile'), actions: [
      TextButton(onPressed: _saving ? null : _save, child: const Text('Save')),
    ]),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      TextField(controller: _name, decoration: const InputDecoration(labelText: 'Display name')),
      TextField(controller: _bio, maxLines: 4, maxLength: 3000,
        decoration: const InputDecoration(labelText: 'Bio')),
      TextField(controller: _fields, decoration: const InputDecoration(labelText: 'Fields (comma separated)')),
      TextField(controller: _methods, decoration: const InputDecoration(labelText: 'Methods (comma separated)')),
      TextField(controller: _topics, decoration: const InputDecoration(labelText: 'Topics (comma separated)')),
      TextField(controller: _availability, decoration: const InputDecoration(labelText: 'Availability')),
      const SizedBox(height: 8),
      const Text('Who sees each field: Settings > Profile visibility.'),
    ]));
}
