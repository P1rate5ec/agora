import 'package:material_ui/material_ui.dart';

import 'errors.dart';

/// FutureBuilder with a spinner, an error-and-retry state and pull-to-refresh.
class AgoraLoader<T> extends StatefulWidget {
  const AgoraLoader({super.key, required this.load, required this.builder});

  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;

  @override
  State<AgoraLoader<T>> createState() => _AgoraLoaderState<T>();
}

class _AgoraLoaderState<T> extends State<AgoraLoader<T>> {
  late Future<T> _future = widget.load();

  Future<void> _reload() async {
    final f = widget.load();
    setState(() { _future = f; });
    try {
      await f;
    } catch (_) {
      // shown by the builder
    }
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<T>(
      future: _future,
      builder: (context, snap) {
        // A reload keeps what is on the screen (and its scroll place) until the new answer is in.
        if (snap.connectionState != ConnectionState.done && !snap.hasData) {
          return const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading'));
        }
        if (snap.hasError) {
          return AgoraErrorState(error: snap.error!, onRetry: _reload);
        }
        return RefreshIndicator(
          onRefresh: _reload,
          child: widget.builder(context, snap.data as T, _reload));
      });
  }
}

void showAgoraSnack(BuildContext context, String text) {
  ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(text)));
}

/// Empty-state list that still supports pull-to-refresh.
Widget emptyList(String text) => ListView(children: [
  Padding(padding: const EdgeInsets.all(32),
    child: Text(text, textAlign: TextAlign.center)),
]);
