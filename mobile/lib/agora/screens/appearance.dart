import 'package:material_ui/material_ui.dart';

import '../appearance.dart';
import '../services.dart';
import '../widgets/parts.dart';

/// Settings > Appearance.
class AppearanceScreen extends StatelessWidget {
  const AppearanceScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final appearance = AgoraScope.of(context).appearance;
    return Scaffold(appBar: AppBar(title: const Text('Appearance')),
      body: ValueListenableBuilder<AgoraLook>(valueListenable: appearance, builder: (context, look, _) =>
        RadioGroup<AgoraLook>(groupValue: look, onChanged: (v) { if (v != null) appearance.choose(v); },
          child: ListView(padding: const EdgeInsets.only(bottom: 32), children: [
            for (final l in AgoraLook.values) RadioListTile<AgoraLook>(key: Key('look-${l.name}'), value: l,
              title: Text(l.label), subtitle: Text(l.words)),
            const HelpText('Kept on this phone only. Text size follows your phone’s own setting.'),
          ]))));
  }
}
