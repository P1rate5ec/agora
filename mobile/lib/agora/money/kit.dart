import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../screens/profile.dart' show ProfileScreen, ReportDialog;
import '../services.dart';
import '../theme.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

export 'asking.dart';

/// Pieces shared by the wallet, deal, Look Then Pay and Idea Market screens.

/// Shows [child] only while `GET /v1/features` lists [feature]. A push can open the app straight on such a screen, before
/// that answer is in: then it asks once more before it says no.
class FeatureGate extends StatefulWidget {
  const FeatureGate({super.key, required this.feature, required this.title, required this.child});

  final String feature;
  final String title;
  final Widget child;

  @override
  State<FeatureGate> createState() => _FeatureGateState();
}

class _FeatureGateState extends State<FeatureGate> {
  LaunchFeatures? _features;
  bool _asking = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_features != null) return;
    final f = _features = AgoraScope.of(context).launchFeatures;
    if (f.isOn(widget.feature)) return;
    _asking = true;
    f.refresh().whenComplete(() {
      if (mounted) setState(() => _asking = false);
    });
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: _features!, builder: (context, _) {
    if (_features!.isOn(widget.feature)) return widget.child;
    return Scaffold(appBar: AppBar(title: Text(widget.title)), body: Center(child: _asking
      ? const CircularProgressIndicator(semanticsLabel: 'Loading')
      : SingleChildScrollView(padding: const EdgeInsets.all(32), child: Text(
          '${widget.title} is not open for your account.', textAlign: TextAlign.center))));
  });
}

Future<void> openScreen(BuildContext context, Widget screen) =>
  Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));

/// A titled card. [lead] is one quiet sentence under the title.
class MoneySection extends StatelessWidget {
  const MoneySection({super.key, this.title, this.glyph, this.lead, required this.children, this.accent = false});

  final String? title;
  final String? glyph;
  final String? lead;
  final List<Widget> children;

  /// Waits for this member: a stronger border.
  final bool accent;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(padding: const EdgeInsets.fromLTRB(12, 6, 12, 6), child: Card(
      shape: accent ? RoundedRectangleBorder(borderRadius: BorderRadius.circular(AgoraBrand.radiusMd),
        side: BorderSide(color: theme.colorScheme.primary, width: 2)) : null,
      child: Padding(padding: const EdgeInsets.all(16), child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (title != null) Semantics(header: true, child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (glyph != null) Padding(padding: const EdgeInsetsDirectional.only(end: 8),
              child: AgoraGlyph(glyph!, size: 20, color: theme.colorScheme.primary)),
            Expanded(child: Text(title!, style: theme.textTheme.titleMedium)),
          ])),
          if (lead != null) Quiet(lead!, top: 4),
          for (final (i, c) in children.indexed)
            Padding(padding: EdgeInsets.only(top: i == 0 && title == null && lead == null ? 0 : 12), child: c),
        ]))));
  }
}

/// A quiet explanation.
class Quiet extends StatelessWidget {
  const Quiet(this.text, {super.key, this.top = 0});

  final String text;
  final double top;

  @override
  Widget build(BuildContext context) => HelpText(text, padding: EdgeInsets.only(top: top));
}

/// One term and its value, read out together.
class Fact extends StatelessWidget {
  const Fact(this.name, this.value, {super.key});

  final String name;
  final String value;

  @override
  Widget build(BuildContext context) => MergeSemantics(child: Column(
    crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(name, style: Theme.of(context).textTheme.bodySmall
        ?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)),
      Text(value),
    ]));
}

/// Words on the left, an exact amount on the right; underneath when there is no room beside.
class AmountLine extends StatelessWidget {
  const AmountLine(this.label, this.amount, {super.key, this.detail, this.color, this.strong = false});

  final String label;
  final String amount;
  final String? detail;
  final Color? color;
  final bool strong;

  @override
  Widget build(BuildContext context) => MergeSemantics(child: Padding(
    padding: const EdgeInsets.symmetric(vertical: 4), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(alignment: WrapAlignment.spaceBetween, spacing: 16, children: [
          Text(label), Text(amount, style: TextStyle(color: color, fontWeight: strong ? FontWeight.w700 : FontWeight.w500)),
        ]),
        if (detail != null && detail!.isNotEmpty) Quiet(detail!),
      ])));
}

/// A state in a word or two.
class StateTag extends StatelessWidget {
  const StateTag(this.text, {super.key, this.accent = false});

  final String text;
  final bool accent;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return DecoratedBox(
      decoration: BoxDecoration(color: accent ? scheme.primary : scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(AgoraBrand.radiusSm), border: Border.all(color: scheme.outlineVariant)),
      child: Padding(padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2), child: Text(text,
        style: Theme.of(context).textTheme.bodySmall?.copyWith(color: accent ? scheme.onPrimary : scheme.onSurface))));
  }
}

/// What happens next, in one title and a sentence or two; announced when it changes.
class NextCard extends StatelessWidget {
  const NextCard({super.key, required this.title, required this.text, required this.mine, this.children = const []});

  final String title;
  final String text;
  final bool mine;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => MoneySection(accent: mine, children: [
    Semantics(liveRegion: true, container: true, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (mine) const Padding(padding: EdgeInsets.only(bottom: 8), child: StateTag('Your turn', accent: true)),
      Text(title, style: Theme.of(context).textTheme.titleMedium),
      if (text.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4), child: Text(text)),
    ])),
    ...children,
  ]);
}

/// A step that costs or moves money into Agora, or needs a file or a wallet a phone does not have: said plainly, with no
/// link and no button (store rules).
class OnTheWebsite extends StatelessWidget {
  const OnTheWebsite(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
    Padding(padding: const EdgeInsetsDirectional.only(end: 8, top: 2), child: Icon(Icons.language_rounded, size: 18,
      color: Theme.of(context).colorScheme.onSurfaceVariant)),
    Expanded(child: Text(text)),
  ]);
}

enum PathState { done, now, ahead, stopped }

/// The story so far and what is still to come.
class Timeline extends StatelessWidget {
  const Timeline(this.items, {super.key});

  final List<(String label, String detail, PathState state)> items;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final (label, detail, state) in items) MergeSemantics(child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 4), child: Row(crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(padding: const EdgeInsetsDirectional.only(end: 12, top: 1), child: switch (state) {
              PathState.done => AgoraGlyph('done', size: 18, color: scheme.primary, semanticLabel: 'Done'),
              PathState.now => AgoraGlyph('wait', size: 18, color: scheme.primary, semanticLabel: 'Now'),
              PathState.ahead => Icon(Icons.circle_outlined, size: 18, color: scheme.onSurfaceVariant,
                semanticLabel: 'Later'),
              PathState.stopped => AgoraGlyph('stop', size: 18, color: scheme.error, semanticLabel: 'Stopped'),
            }),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(label, style: state == PathState.now ? const TextStyle(fontWeight: FontWeight.w700) : null),
              if (detail.isNotEmpty) Quiet(detail),
            ])),
          ]))),
    ]);
  }
}

/// Words somebody wrote, set apart from Agora's own.
class QuoteText extends StatelessWidget {
  const QuoteText(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(border: BorderDirectional(
      start: BorderSide(color: Theme.of(context).colorScheme.outline, width: 3))),
    child: Padding(padding: const EdgeInsetsDirectional.only(start: 12), child: Text(text)));
}

/// Buttons that wrap under each other when there is no room.
class Buttons extends StatelessWidget {
  const Buttons(this.children, {super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Wrap(spacing: 8, runSpacing: 4, children: children);
}

/// Names behind member ids, asked for once per screen. "A member" when the profile cannot be read.
class Names {
  Names(this._services);

  final AgoraServices _services;
  final Map<String, Future<String>> _known = {};

  static const unknown = 'A member';

  Future<String> of(String id) => _known[id] ??= _services.agora.profileOf(id)
    .then((p) => p.displayName.isEmpty ? unknown : p.displayName, onError: (Object _) => unknown);
}

/// [before] and the member's name; taps open the profile when [link].
class NameText extends StatelessWidget {
  const NameText({super.key, required this.names, required this.id, this.before = '', this.link = false});

  final Names names;
  final String id;
  final String before;
  final bool link;

  @override
  Widget build(BuildContext context) => FutureBuilder<String>(future: names.of(id), builder: (context, snap) {
    final text = Text('$before${snap.data ?? Names.unknown}',
      style: link ? TextStyle(color: Theme.of(context).colorScheme.primary) : null);
    return link ? SmallTap(onTap: () => openScreen(context, ProfileScreen(userId: id)), child: text) : text;
  });
}

/// Asks why, then sends the report with [send].
Future<void> reportWith(BuildContext context, Future<void> Function(String reason, String details) send) async {
  final r = await showDialog<(String, String)>(context: context, builder: (_) => const ReportDialog());
  if (r == null || !context.mounted) return;
  try {
    await send(r.$1, r.$2);
    if (context.mounted) showAgoraSnack(context, 'Report sent to moderators');
  } catch (e) {
    if (context.mounted) showAgoraError(context, e);
  }
}

/// Nothing here: why, and what to do about it. Still pulls to refresh.
class EmptyNote extends StatelessWidget {
  const EmptyNote({super.key, required this.glyph, required this.title, this.text = ''});

  final String glyph;
  final String title;
  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.all(32), child: Column(children: [
    AgoraGlyph(glyph, size: 40, color: Theme.of(context).colorScheme.onSurfaceVariant),
    const SizedBox(height: 12),
    Text(title, textAlign: TextAlign.center, style: Theme.of(context).textTheme.titleMedium),
    if (text.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(text, textAlign: TextAlign.center)),
  ]));
}

/// A card that opens something, read out as one button.
class RowCard extends StatelessWidget {
  const RowCard({super.key, required this.title, this.amount, this.text, this.tags = const [], this.footer,
    required this.onTap});

  final String title;
  final String? amount;
  final String? text;
  final List<Widget> tags;
  final Widget? footer;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(padding: const EdgeInsets.fromLTRB(12, 6, 12, 6), child: Card(clipBehavior: Clip.antiAlias,
      child: MergeSemantics(child: InkWell(onTap: onTap, child: Semantics(button: true, child: Padding(
        padding: const EdgeInsets.all(16), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(title, style: theme.textTheme.titleMedium),
          if (amount != null) Text(amount!, style: const TextStyle(fontWeight: FontWeight.w700)),
          if (text != null && text!.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4),
            child: Text(text!, maxLines: 3, overflow: TextOverflow.ellipsis)),
          if (tags.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8),
            child: Wrap(spacing: 6, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: tags)),
          if (footer != null) Padding(padding: const EdgeInsets.only(top: 6), child: DefaultTextStyle.merge(
            style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant), child: footer!)),
        ])))))));
  }
}
