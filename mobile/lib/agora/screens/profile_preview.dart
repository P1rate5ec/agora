import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../features/feature_forms.dart' show Choice;
import '../features/feature_parts.dart' show EmptyNote;
import '../services.dart';
import '../widgets/loader.dart';
import 'profile.dart' show ProfileDetails;

/// Who may be looking (`POST /v1/profile/onboarding/preview`), in words.
const previewAudiences = {'signed_out': 'Anyone on the web', 'member': 'Any member', 'group_member': 'Someone in your group',
  'follower': 'A follower', 'connection': 'A connection'};

/// "What others see": the member's own profile through somebody else's eyes, filtered by the server itself.
class ProfilePreviewScreen extends StatefulWidget {
  const ProfilePreviewScreen({super.key});

  @override
  State<ProfilePreviewScreen> createState() => _ProfilePreviewScreenState();
}

class _ProfilePreviewScreenState extends State<ProfilePreviewScreen> {
  String _who = 'member';

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('What others see')),
    body: AgoraLoader<Map<String, AgoraProfile?>>(load: AgoraScope.of(context).agora.profilePreview,
      builder: (context, views, _) {
        final seen = views[_who];
        final nothing = seen == null || (seen.displayName.isEmpty && seen.bio.isEmpty && seen.fields.isEmpty);
        return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 32), children: [
          Choice<String>(key: const Key('preview-who'), label: 'Seen by', value: _who, options: {
            for (final e in previewAudiences.entries) if (views.containsKey(e.key)) e.key: e.value,
            if (!views.containsKey(_who)) _who: previewAudiences[_who]!}, onChanged: (v) => setState(() => _who = v)),
          const SizedBox(height: 16),
          if (nothing) const EmptyNote(title: 'They see nothing', text: 'Your profile is hidden from them.')
          else ProfileDetails(profile: seen),
        ]);
      }));
}
