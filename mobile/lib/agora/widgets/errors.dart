import 'dart:async';
import 'dart:io' show HttpException, SocketException;

import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';

/// The server's answer for a member who has not passed the sign-up age check
/// (services/agora/core/auth.py AGE_CHECK_DETAIL). The app shows the age step
/// instead (app.dart); this text is never shown.
bool isAgeCheckRequired(Object e) => e is AgoraApiException && e.isAgeCheckRequired;

/// The server says there is no such thing, or not for this member (it never tells which).
bool isMissing(Object e) => e is AgoraApiException && e.statusCode == 404;

/// A plain-language line for an error, for people, never the raw exception:
/// no class names, status codes, routes or stack text.
///
/// Server messages are shown only when the server wrote them for people (a
/// structured `detail.message`, or a short sentence with no route, code or
/// brackets); everything else gets a sentence chosen by the kind of failure.
String friendlyError(Object e) {
  if (e is TimeoutException) return "Agora is taking too long to answer. Try again in a moment.";
  if (e is SocketException || e is HttpException || e is http.ClientException) {
    return "Can't reach Agora. Check your connection and try again.";
  }
  if (e is! AgoraApiException) return 'Something went wrong. Try again.';
  if (isAgeCheckRequired(e)) return 'Confirm your age to continue.';
  final human = _humanServerMessage(e);
  return switch (e.statusCode) {
    401 => 'Your session has ended. Sign in again to continue.',
    403 => human ?? "You don't have access to this.",
    404 => human ?? "This isn't available any more.",
    409 || 400 || 422 => human ?? "That didn't go through. Check it and try again.",
    413 => 'That is too large to send.',
    429 => human ?? "You're doing that too often. Wait a moment and try again.",
    >= 500 => 'Agora had a problem on its side. Try again in a moment.',
    _ => human ?? 'Something went wrong. Try again.',
  };
}

String? _humanServerMessage(AgoraApiException e) {
  final structured = e.detail?['message'];
  final m = (structured is String ? structured : e.message).trim();
  if (m.isEmpty || m.length > 160) return null;
  // Developer-facing text: routes, field paths, JSON, exception names, bare status lines.
  if (RegExp(r'/v\d|[{}\[\]()<>_]|Exception|Error\b|^HTTP \d|\bnull\b').hasMatch(m)) return null;
  final sentence = '${m[0].toUpperCase()}${m.substring(1)}';
  return RegExp(r'[.!?]$').hasMatch(sentence) ? sentence : '$sentence.';
}

/// A snack bar with [friendlyError]; [doing] names the failed action, e.g.
/// 'save' -> "Couldn't save. Can't reach Agora...".
void showAgoraError(BuildContext context, Object e, {String? doing}) {
  final reason = friendlyError(e);
  final text = doing == null ? reason : "Couldn't $doing. $reason";
  final messenger = ScaffoldMessenger.maybeOf(context);
  messenger?.hideCurrentSnackBar();
  messenger?.showSnackBar(SnackBar(content: Text(text)));
}

/// A centred error state: an icon, [friendlyError] and a "Try again" button.
class AgoraErrorState extends StatelessWidget {
  const AgoraErrorState({super.key, required this.error, required this.onRetry, this.title});

  final Object error;
  final VoidCallback onRetry;

  /// Short headline, e.g. "Couldn't load suggestions"; defaults to "Couldn't load this".
  final String? title;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final offline = error is SocketException || error is http.ClientException || error is TimeoutException;
    return Center(child: SingleChildScrollView(padding: const EdgeInsets.all(32),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Icon(offline ? Icons.cloud_off_rounded : Icons.error_outline_rounded,
          size: 40, color: theme.colorScheme.onSurfaceVariant),
        const SizedBox(height: 12),
        Text(title ?? "Couldn't load this", textAlign: TextAlign.center,
          style: theme.textTheme.titleMedium),
        const SizedBox(height: 6),
        Text(friendlyError(error), textAlign: TextAlign.center,
          style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
        const SizedBox(height: 16),
        FilledButton(onPressed: onRetry, child: const Text('Try again')),
      ])));
  }
}
