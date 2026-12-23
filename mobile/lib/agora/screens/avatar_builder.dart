import 'package:flutter/foundation.dart' show mapEquals;
import 'package:material_ui/material_ui.dart';

import '../api/avatars.dart';
import '../services.dart';
import '../widgets/avatar_art.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'avatar_photo.dart';

const _tiers = ['Scholar', 'Encyclopedist', 'Psychohistorian', 'First Speaker', 'Bombadil'];
const _levels = ['Rama', 'Delta-V', 'Baxter', 'Axiom', 'Parallax'];

/// Rank step 1 to 25 to its tier and level (web/src/components/rank/CosmicBadge.tsx).
({String tier, String level}) rankWords(int step) {
  final i = step.clamp(1, 25) - 1;
  return (tier: _tiers[i ~/ 5], level: _levels[i % 5]);
}

/// Profile > Your avatar: build one from parts, or show your own picture.
class AvatarScreen extends StatelessWidget {
  const AvatarScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora.avatars;
    return Scaffold(appBar: AppBar(title: const Text('Your avatar')), body: AgoraLoader<(MyAvatar, List<AvatarSlot>)>(
      load: () async {
        final both = await Future.wait<Object>([api.mine(), api.catalogue()]);
        return (both[0] as MyAvatar, both[1] as List<AvatarSlot>);
      },
      builder: (context, data, _) => AvatarEditor(mine: data.$1, slots: data.$2)));
  }
}

class AvatarEditor extends StatefulWidget {
  const AvatarEditor({super.key, required this.mine, required this.slots});

  final MyAvatar mine;
  final List<AvatarSlot> slots;

  @override
  State<AvatarEditor> createState() => _AvatarEditorState();
}

class _AvatarEditorState extends State<AvatarEditor> {
  late MyAvatar _mine = widget.mine;
  late AvatarSpec _spec = {...widget.mine.spec};
  late String? _slot = widget.slots.firstOrNull?.id;
  bool _busy = false;
  String? _problem;

  bool get _dirty => !mapEquals(_spec, _mine.spec);

  /// Every change to the avatar answers with the whole of it. Picks not saved yet survive a change to the picture.
  Future<void> _run(Future<MyAvatar> Function() call, String done, {bool built = false}) async {
    if (_busy) return;
    final avatars = AgoraScope.of(context).avatars;
    setState(() { _busy = true; _problem = null; });
    try {
      final next = await call();
      avatars.forget(next.userId);
      if (!mounted) return;
      setState(() {
        final keep = _dirty && !built;
        _mine = next;
        if (!keep) _spec = {...next.spec};
      });
      showAgoraSnack(context, done);
    } catch (e) {
      if (mounted) setState(() => _problem = photoProblemText(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _leave() async {
    final leave = await showDialog<bool>(context: context, builder: (context) => AlertDialog(
      title: const Text('Leave without saving?'), content: const Text('Your changes to the avatar are not saved yet.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Keep editing')),
        FilledButton(key: const Key('avatar-leave'), onPressed: () => Navigator.pop(context, true),
          child: const Text('Leave')),
      ]));
    if (leave == true && mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final slot = widget.slots.where((s) => s.id == _slot).firstOrNull;
    final rank = rankWords(_mine.step);
    final api = AgoraScope.of(context).agora.avatars;
    final saved = !_dirty && !_mine.showsPhoto;
    return PopScope(canPop: !_dirty && !_busy, onPopInvokedWithResult: (popped, _) {
      if (!popped && !_busy) _leave();
    }, child: ListView(padding: const EdgeInsets.only(bottom: 32), children: [
      const HelpText('Build an avatar or upload your own picture. It shows next to your name across Agora.',
        padding: EdgeInsets.fromLTRB(16, 16, 16, 16)),
      Center(child: ClipRRect(borderRadius: BorderRadius.circular(24),
        child: AvatarArt(spec: _spec, size: 176, label: 'Your avatar preview'))),
      const SizedBox(height: 12),
      Wrap(alignment: WrapAlignment.center, crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, runSpacing: 4,
        children: [
          // Nothing to save: a quiet status, not a disabled button that looks like an action.
          if (saved) const Padding(padding: EdgeInsets.symmetric(vertical: 14), child: Text('Saved'))
          else FilledButton(key: const Key('avatar-save'), onPressed: _busy ? null
            : () => _run(() => api.saveBuilt(_spec), 'Avatar saved. It now shows next to your name.', built: true),
            child: Text(_mine.showsPhoto ? 'Use this avatar' : 'Save avatar')),
          if (_dirty) TextButton(key: const Key('avatar-undo'), onPressed: _busy ? null
            : () => setState(() => _spec = {..._mine.spec}), child: const Text('Undo changes')),
        ]),
      if (_problem case final problem?) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: Center(child: ProblemText(problem))),
      const SectionTitle('Build'),
      if (slot != null) ...[
        // Side by side in one scrolling line, like tabs: ten parts would fill half a phone when wrapped.
        SingleChildScrollView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Row(children: [for (final s in widget.slots) Padding(padding: const EdgeInsets.only(right: 8),
            child: ChoiceChip(key: Key('part-${s.id}'), label: Text(s.label), selected: s.id == _slot,
              onSelected: (_) => setState(() => _slot = s.id)))])),
        const SizedBox(height: 12),
        Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: Semantics(container: true,
          explicitChildNodes: true, label: slot.label, child: Wrap(spacing: 4, runSpacing: 4, children: [
            for (final o in slot.options) _Option(key: Key('option-${slot.id}-${o.id}'), slot: slot, option: o,
              spec: _spec, onPick: () => setState(() => _spec = {..._spec, slot.id: o.id})),
          ]))),
      ],
      HelpText('Your rank is ${rank.tier} · ${rank.level}. Sky objects and a few extras unlock as you climb the cosmic '
        'ladder.', padding: const EdgeInsets.fromLTRB(16, 12, 16, 8)),
      AvatarPhotoSection(mine: _mine, busy: _busy, run: _run),
    ]));
  }
}

/// One choice: its colour, or the avatar as it would look with it.
class _Option extends StatelessWidget {
  const _Option({super.key, required this.slot, required this.option, required this.spec, required this.onPick});

  final AvatarSlot slot;
  final AvatarOption option;
  final AvatarSpec spec;
  final VoidCallback onPick;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context), colors = theme.colorScheme;
    final o = option;
    final on = spec[slot.id] == o.id;
    final colour = int.tryParse((o.color ?? '').replaceFirst('#', 'ff'), radix: 16);
    final unlock = o.locked ? 'Unlocks at ${rankWords(o.minStep).tier}' : null;
    final wide = MediaQuery.textScalerOf(context).scale(10) > 13;
    return Semantics(button: true, inMutuallyExclusiveGroup: true, checked: on, enabled: !o.locked,
      label: unlock == null ? o.label : '${o.label}. $unlock', onTap: o.locked ? null : onPick, excludeSemantics: true,
      child: InkWell(onTap: o.locked ? null : onPick, borderRadius: BorderRadius.circular(12), child: Container(
        width: wide ? (o.locked ? 280 : 150) : o.locked ? 132 : 78, // the longest tier name on one line
        padding: const EdgeInsets.all(6),
        decoration: BoxDecoration(borderRadius: BorderRadius.circular(12),
          border: Border.all(width: 2, color: on ? colors.primary : Colors.transparent)),
        child: Column(children: [
          Opacity(opacity: o.locked ? 0.4 : 1, child: colour != null
            ? Container(width: 44, height: 44, decoration: BoxDecoration(color: Color(colour), shape: BoxShape.circle,
                border: Border.all(color: colors.outline)))
            : ClipRRect(borderRadius: BorderRadius.circular(12),
                child: AvatarArt(spec: {...spec, slot.id: o.id}, size: 56))),
          const SizedBox(height: 4),
          Text(o.label, textAlign: TextAlign.center, style: theme.textTheme.bodySmall),
          if (unlock != null) Text(unlock, textAlign: TextAlign.center,
            style: theme.textTheme.bodySmall?.copyWith(color: colors.onSurfaceVariant)),
        ]))));
  }
}
