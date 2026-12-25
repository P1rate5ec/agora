import 'package:flutter/services.dart' show PlatformException;
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../screens/profile.dart' show ProfileScreen;
import '../screens/support.dart' show agoraWebUrl, webPage;
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart' show showAgoraSnack;
import '../widgets/member_avatar.dart';
import '../widgets/parts.dart';

/// Pieces shared by the tools screens (Missing Piece, Second Opinion, Front Desk, Cold Read, Paper Rooms, data).

Future<T?> openScreen<T>(BuildContext context, Widget screen) =>
  Navigator.of(context).push(MaterialPageRoute<T>(builder: (_) => screen));

/// Runs [run], then says [done], or why it did not work. True when it worked.
Future<bool> act(BuildContext context, Future<void> Function() run, {String? done, String? doing}) async {
  try {
    await run();
    if (done != null && context.mounted) showAgoraSnack(context, done);
    return true;
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: doing);
    return false;
  }
}

/// "1 person", "3 people".
String countOf(int n, String one, String many) => '$n ${n == 1 ? one : many}';

/// "Dec 26, 2026, 3:00 PM": in the phone's own time zone and clock style.
String dayTimeText(BuildContext context, DateTime? t) {
  if (t == null) return '';
  final l = t.toLocal();
  return '${MaterialLocalizations.of(context).formatMediumDate(l)}, ${TimeOfDay.fromDateTime(l).format(context)}';
}

/// "Doe, Roe and others · 2024"
String byline(List<String> authors, int? year) {
  final names = authors.length > 3 ? '${authors.take(3).join(', ')} and others' : authors.join(', ');
  return [names, if (year != null) '$year'].where((s) => s.isNotEmpty).join(' · ');
}

enum ButtonLook { filled, outlined, text }

/// A button that waits for [onPressed]: it cannot be pressed twice, and says so while it works.
class BusyButton extends StatefulWidget {
  const BusyButton(this.label, {super.key, required this.onPressed, this.look = ButtonLook.outlined, this.busyLabel,
    this.semanticsLabel});

  final String label;
  final String? busyLabel;

  /// When the words need what they are about to make sense on their own.
  final String? semanticsLabel;
  final Future<void> Function()? onPressed;
  final ButtonLook look;

  @override
  State<BusyButton> createState() => _BusyButtonState();
}

class _BusyButtonState extends State<BusyButton> {
  bool _busy = false;

  Future<void> _press() async {
    setState(() => _busy = true);
    try {
      await widget.onPressed!();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final press = _busy || widget.onPressed == null ? null : _press;
    final child = Text(_busy ? widget.busyLabel ?? widget.label : widget.label, semanticsLabel: widget.semanticsLabel);
    return switch (widget.look) {
      ButtonLook.filled => FilledButton(onPressed: press, child: child),
      ButtonLook.outlined => OutlinedButton(onPressed: press, child: child),
      ButtonLook.text => TextButton(onPressed: press, child: child),
    };
  }
}

/// A row of buttons that wraps when there is no room.
class Buttons extends StatelessWidget {
  const Buttons(this.children, {super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => children.isEmpty ? const SizedBox.shrink()
    : Padding(padding: const EdgeInsets.only(top: 8), child: Wrap(spacing: 8, runSpacing: 4, children: children));
}

/// A state or a kind in a word or two. Always words, never colour alone.
class Tag extends StatelessWidget {
  const Tag(this.text, {super.key, this.strong = false});

  final String text;
  final bool strong;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Container(padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: c.surfaceContainerHighest, borderRadius: BorderRadius.circular(6),
        border: Border.all(color: strong ? c.primary : c.outlineVariant)),
      child: Text(text, style: Theme.of(context).textTheme.labelMedium?.copyWith(color: c.onSurface,
        fontWeight: strong ? FontWeight.w700 : null)));
  }
}

class Tags extends StatelessWidget {
  const Tags(this.items, {super.key, this.label});

  final List<Widget> items;

  /// Said before the words, e.g. "Skills needed".
  final String? label;

  @override
  Widget build(BuildContext context) => items.isEmpty ? const SizedBox.shrink()
    : Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Semantics(label: label, container: label != null,
        child: Wrap(spacing: 6, runSpacing: 6, children: items)));
}

/// One thing in a list or a block of a page.
class Panel extends StatelessWidget {
  const Panel({super.key, required this.children, this.title, this.onTap});

  final String? title;

  /// Opens the thing: the title is then a button.
  final VoidCallback? onTap;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final style = Theme.of(context).textTheme.titleMedium;
    return Card(margin: const EdgeInsets.fromLTRB(12, 6, 12, 6), child: Padding(padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (title != null) onTap == null
          ? Semantics(header: true, child: Text(title!, style: style))
          : SmallTap(onTap: onTap, child: Text(title!, style: style?.copyWith(
              color: Theme.of(context).colorScheme.primary))),
        ...children,
      ])));
  }
}

/// Quiet small text inside a [Panel].
class Quiet extends StatelessWidget {
  const Quiet(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => text.isEmpty ? const SizedBox.shrink()
    : HelpText(text, padding: const EdgeInsets.symmetric(vertical: 2));
}

/// Text somebody wrote, with room around it. Cut after [maxLines] in lists.
class Words extends StatelessWidget {
  const Words(this.text, {super.key, this.maxLines});

  final String text;
  final int? maxLines;

  @override
  Widget build(BuildContext context) => text.isEmpty ? const SizedBox.shrink()
    : Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Text(text, maxLines: maxLines,
        overflow: maxLines == null ? null : TextOverflow.ellipsis));
}

/// "Question / answer" pairs; empty answers are left out.
class Facts extends StatelessWidget {
  const Facts(this.rows, {super.key});

  final List<(String, String?)> rows;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    for (final (label, value) in rows) if (value != null && value.isNotEmpty) Padding(
      padding: const EdgeInsets.symmetric(vertical: 4), child: MergeSemantics(child: Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: Theme.of(context).textTheme.labelMedium?.copyWith(
            color: Theme.of(context).colorScheme.onSurfaceVariant)),
          Text(value),
        ]))),
  ]);
}

/// A person with what they have to do with this; opens their profile.
class PersonRowTile extends StatelessWidget {
  const PersonRowTile({super.key, required this.userId, required this.name, this.subtitle, this.trailing,
    this.link = true, this.isAgent = false});

  final String userId;
  final String name;
  final String? subtitle;
  final Widget? trailing;
  final bool link;
  final bool isAgent;

  @override
  Widget build(BuildContext context) => ListTile(contentPadding: EdgeInsets.zero,
    leading: MemberAvatar(userId: isAgent ? null : userId, name: name),
    title: Text(name.isEmpty ? 'A member' : name),
    subtitle: subtitle == null || subtitle!.isEmpty ? null : Text(subtitle!), trailing: trailing,
    onTap: !link || isAgent || userId.isEmpty ? null : () => openScreen<void>(context, ProfileScreen(userId: userId)));
}

/// Something only a person can check, or that must not be missed.
class Notice extends StatelessWidget {
  const Notice(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Container(margin: const EdgeInsets.symmetric(vertical: 6), padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: c.surfaceContainerHighest, borderRadius: BorderRadius.circular(10),
        border: Border.all(color: c.outline)),
      child: Text(text, style: TextStyle(color: c.onSurface)));
  }
}

/// Text an AI wrote, always marked as such.
class AiWords extends StatelessWidget {
  const AiWords(this.text, {super.key, required this.note});

  final String text;
  final String note;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
      const Tag('AI', strong: true), Quiet(note)]),
    Words(text),
  ]);
}

/// Nothing here yet: what it is for, and what to do about it.
class EmptyNote extends StatelessWidget {
  const EmptyNote({super.key, required this.title, required this.text, this.action});

  final String title;
  final String text;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.all(24), child: Column(children: [
    Semantics(header: true, child: Text(title, textAlign: TextAlign.center,
      style: Theme.of(context).textTheme.titleMedium)),
    const SizedBox(height: 6),
    Text(text, textAlign: TextAlign.center,
      style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant)),
    if (action != null) Padding(padding: const EdgeInsets.only(top: 12), child: action),
  ]));
}

/// A list that loads page by page, with everything around it: loading, error, empty, pull to refresh, "Show more".
class PagedList<T> extends StatefulWidget {
  const PagedList({super.key, required this.load, required this.idOf, required this.item, required this.empty,
    this.header = const [], this.footer = const []});

  /// The rows from [offset] on, and whether there are more after them.
  final Future<(List<T>, bool)> Function(int offset) load;
  final String Function(T row) idOf;
  final Widget Function(BuildContext context, T row, Future<void> Function() reload) item;
  final Widget empty;
  final List<Widget> header;
  final List<Widget> footer;

  @override
  State<PagedList<T>> createState() => _PagedListState<T>();
}

class _PagedListState<T> extends State<PagedList<T>> {
  List<T>? _rows;
  bool _more = false;
  int _fetched = 0;
  int _seq = 0;
  Object? _error;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    final seq = ++_seq;
    try {
      final (rows, more) = await widget.load(0);
      if (mounted && seq == _seq) setState(() { _rows = rows; _fetched = rows.length; _more = more; _error = null; });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _error = e);
    }
  }

  Future<void> _next() async {
    final seq = _seq;
    await act(context, () async {
      final (rows, more) = await widget.load(_fetched);
      if (!mounted || seq != _seq) return;
      final known = {for (final r in _rows!) widget.idOf(r)};
      setState(() {
        _fetched += rows.length;
        _rows = [..._rows!, for (final r in rows) if (!known.contains(widget.idOf(r))) r];
        _more = more && rows.isNotEmpty;
      });
    }, doing: 'load more');
  }

  @override
  Widget build(BuildContext context) {
    final rows = _rows;
    if (rows == null) {
      return _error != null ? AgoraErrorState(error: _error!, onRetry: () { setState(() => _error = null); _reload(); })
        : const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading'));
    }
    // Room for the round button that floats over the end of the list.
    return RefreshIndicator(onRefresh: _reload, child: ListView(physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.only(top: 6, bottom: 96), children: [
        if (_error != null) PartProblem(text: "Couldn't refresh this list", error: _error!, onRetry: _reload),
        ...widget.header,
        if (rows.isEmpty) widget.empty,
        for (final r in rows) KeyedSubtree(key: ValueKey(widget.idOf(r)), child: widget.item(context, r, _reload)),
        if (_more) Center(child: BusyButton('Show more', busyLabel: 'Loading…', onPressed: _next)),
        ...widget.footer,
      ]));
  }
}

/// What the phone leaves to the website, said plainly, with a way there when this build knows the address.
class WebNote extends StatelessWidget {
  const WebNote(this.text, {super.key, required this.path, this.action = 'Open on the web', this.webBase = agoraWebUrl});

  final String text;
  final String path;
  final String action;
  final String webBase;

  @override
  Widget build(BuildContext context) {
    final url = webPage(path, base: webBase);
    return Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        Quiet(text),
        if (url != null) TextButton.icon(icon: const Icon(Icons.open_in_new_rounded, size: 18), label: Text(action),
          onPressed: () => openAddress(context, '$url')),
      ]));
  }
}

/// Agora's own pages stay inside the app, in the system's browser view (it has its own Done button and keeps the
/// website's sign-in); every other address goes to the member's browser.
LaunchMode launchModeFor(Uri url, {String webBase = agoraWebUrl}) {
  final own = webPage('', base: webBase);
  return own != null && url.scheme == own.scheme && url.host == own.host && url.port == own.port
    ? LaunchMode.inAppBrowserView : LaunchMode.externalApplication;
}

/// Opens a web address. Only http(s): addresses here can come from other members.
Future<void> openAddress(BuildContext context, String url) async {
  final u = Uri.tryParse(url);
  var ok = false;
  if (u != null && (u.scheme == 'https' || u.scheme == 'http') && u.host.isNotEmpty) {
    try {
      ok = await launchUrl(u, mode: launchModeFor(u));
    } on PlatformException {
      ok = false; // No browser on this phone can open it.
    }
  }
  if (!ok && context.mounted) showAgoraSnack(context, 'Could not open that link.');
}

/// Opens the chat of a group the member is in (these tools give the group, not its conversation).
Future<void> openGroupChat(BuildContext context, String groupId) => act(context, () async {
  final s = AgoraScope.of(context);
  final chat = (await s.agora.group(groupId)).chatChannelId;
  if (chat != null) {
    s.push.openChat(chat);
  } else if (context.mounted) {
    showAgoraSnack(context, 'This chat is still being set up. Try again in a moment.');
  }
}, doing: 'open the chat');

/// One tool's page: its tabs, and a button to start something.
class ToolTabs extends StatelessWidget {
  const ToolTabs({super.key, required this.title, required this.tabs, this.initial = 0, this.button});

  final String title;
  final List<(String, Widget)> tabs;
  final int initial;
  final Widget? button;

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text(title)), floatingActionButton: button,
    body: TabbedBody(tabs: tabs, initial: initial));
}

class TabbedBody extends StatelessWidget {
  const TabbedBody({super.key, required this.tabs, this.initial = 0});

  final List<(String, Widget)> tabs;
  final int initial;

  @override
  Widget build(BuildContext context) => DefaultTabController(length: tabs.length, initialIndex: initial, child: Column(children: [
    TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [for (final (label, _) in tabs) Tab(text: label)]),
    Expanded(child: TabBarView(children: [for (final (_, w) in tabs) w])),
  ]));
}
