/// Small pieces shared by Outside Ear, the Anomaly Drawer, Handover, Human Hand Record and Fine-tuning labs.
library;

import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../../api/agora_models.dart';
import '../../api/json_http.dart';
import '../../services.dart';
import '../../widgets/errors.dart';
import '../../widgets/loader.dart';

/// Shows [child] only while the server lists [module] for this member (`GET /v1/features`). A screen reached from an
/// old notification after the module was switched off says so and asks for nothing.
class FeatureGate extends StatelessWidget {
  const FeatureGate({super.key, required this.module, required this.title, required this.child});

  final String module;
  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final on = AgoraScope.of(context).launchFeatures;
    return ListenableBuilder(listenable: on, builder: (context, _) => on.isOn(module) ? child
      : Scaffold(appBar: AppBar(title: Text(title)),
          body: const Center(child: Padding(padding: EdgeInsets.all(24),
            child: Text('This isn’t available right now.', textAlign: TextAlign.center)))));
  }
}

/// A screen that loads something, gated on its module.
class LoadedPage<T> extends StatelessWidget {
  const LoadedPage({super.key, required this.module, required this.title, required this.load, required this.builder,
    this.actionButton});

  final String module;
  final String title;
  final Future<T> Function() load;

  /// The rows of the page. Rebuilt with new data after `reload`; rows with their own state need a key.
  final List<Widget> Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final Widget? actionButton;

  @override
  Widget build(BuildContext context) => FeatureGate(module: module, title: title, child: Scaffold(
    appBar: AppBar(title: Text(title)),
    floatingActionButton: actionButton,
    body: SafeArea(child: AgoraLoader<T>(load: load, builder: (context, data, reload) => PageBody(
      children: builder(context, data, reload))))));
}

/// A scrolling column that keeps every row alive, so that typed text survives scrolling away from it.
class PageBody extends StatelessWidget {
  const PageBody({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    physics: const AlwaysScrollableScrollPhysics(),
    keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
    padding: const EdgeInsets.fromLTRB(12, 8, 12, 96),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children));
}

/// A titled card. The title is announced as a heading.
class Section extends StatelessWidget {
  const Section({super.key, this.title, required this.children});

  final String? title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Card(margin: const EdgeInsets.symmetric(vertical: 6), child: Padding(
    padding: const EdgeInsets.all(12),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (title case final t?) Padding(padding: const EdgeInsets.only(bottom: 8),
        child: Semantics(header: true, child: Text(t, style: Theme.of(context).textTheme.titleMedium))),
      ...children,
    ])));
}

/// Body text with room below it.
class Para extends StatelessWidget {
  const Para(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(text));
}

/// A quiet explanation.
class Hint extends StatelessWidget {
  const Hint(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(text,
    style: Theme.of(context).textTheme.bodySmall?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)));
}

/// "• item" lines.
class Bullets extends StatelessWidget {
  const Bullets(this.items, {super.key});

  final List<String> items;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    for (final i in items) Padding(padding: const EdgeInsets.only(bottom: 6),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const ExcludeSemantics(child: Text('•  ')), Expanded(child: Text(i))]))]);
}

/// A short status or label that wraps instead of overflowing.
class Tag extends StatelessWidget {
  const Tag(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: colors.secondaryContainer, borderRadius: BorderRadius.circular(6)),
      child: Text(text, style: Theme.of(context).textTheme.labelMedium?.copyWith(color: colors.onSecondaryContainer)));
  }
}

/// A heading that opens to show more.
class More extends StatelessWidget {
  const More({super.key, required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => ExpansionTile(title: Text(title), tilePadding: EdgeInsets.zero,
    childrenPadding: const EdgeInsets.only(bottom: 8), expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
    shape: const Border(), collapsedShape: const Border(), maintainState: true, children: children);
}

/// Buttons side by side, wrapping onto new lines when they do not fit.
class Buttons extends StatelessWidget {
  const Buttons(this.children, {super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 8),
    child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: children));
}

/// A text field for private writing: the keyboard is asked not to correct, suggest or learn from it.
class PrivateField extends StatelessWidget {
  const PrivateField({super.key, required this.controller, required this.label, this.help, this.lines = 1,
    this.max, this.onChanged, this.keyboard, this.enabled = true});

  final TextEditingController controller;
  final String label;
  final String? help;
  final int lines;
  final int? max;
  final ValueChanged<String>? onChanged;
  final TextInputType? keyboard;
  final bool enabled;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(bottom: 12),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      // The label stands above the box, so that a long one wraps and is never cut off.
      Padding(padding: const EdgeInsets.only(bottom: 4), child: ExcludeSemantics(child: Text(label))),
      Semantics(label: label, child: TextField(controller: controller, enabled: enabled, onChanged: onChanged,
        minLines: lines, maxLines: lines == 1 ? 1 : lines + 4, maxLength: max, keyboardType: keyboard,
        autocorrect: false, enableSuggestions: false, enableIMEPersonalizedLearning: false,
        textCapitalization: TextCapitalization.sentences,
        decoration: const InputDecoration(border: OutlineInputBorder()))),
      if (help case final h?) Hint(h),
    ]));
}

/// These features' servers answer a refusal with a sentence written for the member, often a long one: show it. Anything
/// else gets [friendlyError].
String serverWords(Object e) {
  if (e is AgoraApiException && const {400, 403, 409, 422, 429}.contains(e.statusCode)) {
    final m = e.message.trim();
    // Not a list or object of field errors, and no internal names.
    if (m.isNotEmpty && m.length <= 400 && !RegExp(r'^[\[{]|_|/v\d|^HTTP \d').hasMatch(m)) {
      final s = '${m[0].toUpperCase()}${m.substring(1)}';
      return RegExp(r'[.!?]$').hasMatch(s) ? s : '$s.';
    }
  }
  return friendlyError(e);
}

/// Runs one action at a time, keeps its reason on screen when it fails.
mixin Busy<T extends StatefulWidget> on State<T> {
  bool busy = false;
  String? problem;

  /// True when [action] finished. [words] turns a failure into a sentence.
  Future<bool> run(Future<void> Function() action, {String Function(Object e)? words}) async {
    if (busy) return false;
    setState(() { busy = true; problem = null; });
    try {
      await action();
      if (mounted) setState(() => busy = false);
      return true;
    } catch (e) {
      if (mounted) setState(() { busy = false; problem = (words ?? serverWords)(e); });
      return false;
    }
  }
}

/// The last word of the server, announced when it appears.
class Problem extends StatelessWidget {
  const Problem(this.text, {super.key});

  final String? text;

  @override
  Widget build(BuildContext context) => text == null ? const SizedBox.shrink()
    : Padding(padding: const EdgeInsets.only(top: 8), child: Semantics(liveRegion: true,
        child: Text(text!, style: TextStyle(color: Theme.of(context).colorScheme.error))));
}

const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/// "Dec 25, 2026" from the start of a server date or time; empty when there is none. The day is shown as sent, so
/// that a day-only value never moves with the phone's time zone.
String dayWords(Object? iso) {
  final m = RegExp(r'^(\d{4})-(\d{2})-(\d{2})').firstMatch('${iso ?? ''}');
  if (m == null) return '';
  return '${_months[(int.parse(m[2]!) - 1).clamp(0, 11)]} ${int.parse(m[3]!)}, ${m[1]}';
}

/// The phone's share sheet, for saving or sending a copy of one's own text.
Future<void> shareText(BuildContext context, String text, {required String subject}) async {
  final box = context.findRenderObject() as RenderBox?;
  try {
    await SharePlus.instance.share(ShareParams(text: text, subject: subject,
      sharePositionOrigin: box == null ? null : box.localToGlobal(Offset.zero) & box.size));
  } catch (_) {
    if (context.mounted) showAgoraSnack(context, 'Couldn’t open sharing on this phone.');
  }
}

/// The share sheet for a file made from one's own record, under its own [name].
Future<void> shareFile(BuildContext context, List<int> bytes, {required String name, required String mimeType}) async {
  final box = context.findRenderObject() as RenderBox?;
  try {
    await SharePlus.instance.share(ShareParams(
      files: [XFile.fromData(Uint8List.fromList(bytes), mimeType: mimeType, name: name)], fileNameOverrides: [name],
      sharePositionOrigin: box == null ? null : box.localToGlobal(Offset.zero) & box.size));
  } catch (_) {
    if (context.mounted) showAgoraSnack(context, 'Couldn’t open sharing on this phone.');
  }
}

/// Asks which of the member's groups, then shows what [builder] makes of it.
class GroupPick extends StatefulWidget {
  const GroupPick({super.key, required this.groups, required this.prompt, required this.builder});

  final List<AgoraGroup> groups;
  final String prompt;
  final Widget Function(AgoraGroup group) builder;

  @override
  State<GroupPick> createState() => _GroupPickState();
}

class _GroupPickState extends State<GroupPick> {
  String? _id;

  @override
  Widget build(BuildContext context) {
    final picked = widget.groups.where((g) => g.id == _id).firstOrNull;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Section(title: 'Group', children: [
        if (widget.groups.isEmpty) const Para('You are not in a group yet.')
        else RadioGroup<String>(groupValue: _id, onChanged: (v) => setState(() => _id = v), child: Column(children: [
          for (final g in widget.groups) RadioListTile<String>(contentPadding: EdgeInsets.zero, value: g.id,
            title: Text(g.name)),
        ])),
        if (picked == null && widget.groups.isNotEmpty) Hint(widget.prompt),
      ]),
      if (picked != null) KeyedSubtree(key: ValueKey(picked.id), child: widget.builder(picked)),
    ]);
  }
}

/// Opens [screen] and, on the way back, runs [then] (usually a reload).
Future<void> push(BuildContext context, Widget screen, [Future<void> Function()? then]) async {
  await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));
  await then?.call();
}

/// Holds typed text: leaving with unsent words asks first.
class KeepTyped extends StatelessWidget {
  const KeepTyped({super.key, required this.typed, required this.child});

  /// Whether there is anything to lose.
  final bool Function() typed;
  final Widget child;

  @override
  Widget build(BuildContext context) => PopScope(canPop: false, onPopInvokedWithResult: (didPop, _) async {
    if (didPop) return;
    final navigator = Navigator.of(context);
    if (typed()) {
      final leave = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
        title: const Text('Leave without saving?'),
        content: const Text('What you typed here is not saved.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Stay')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Leave')),
        ]));
      if (leave != true) return;
    }
    navigator.pop();
  }, child: child);
}
