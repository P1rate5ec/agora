/// Tells Agora's API that the app broke: the kind of error and a code for where
/// in the app's code it happened, plus this build's version. Nothing else: no
/// message, no stack text, no sign-in, nothing on screen. The member can switch
/// it off (Settings, Privacy). Server side: services/agora/modules/support/crashes.py.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../model/binding.dart';
import 'auth/token_store.dart';

/// Where the switch is remembered. A setting of the phone, so sign-out keeps it.
const errorReportsKey = 'agora.error_reports';

/// A short code for an error: its type and the first two places in the app's own
/// code. The message is never read (it may quote what somebody typed).
String crashCode(Object error, StackTrace? stack) {
  final type = error.runtimeType.toString().replaceAll(RegExp('[^A-Za-z0-9_]'), '');
  final places = RegExp(r'package:(?:zulip|agora)/[A-Za-z0-9_/]+\.dart[: ]\d+')
    .allMatches(stack?.toString() ?? '').take(2).map((m) => m[0]!).join(' ');
  var h = 0x811c9dc5;
  for (final c in '$type $places'.codeUnits) {
    h = ((h ^ c) * 0x01000193) & 0xffffffff;
  }
  final name = type.length > 28 ? type.substring(0, 28) : type;
  return '$name-${h.toRadixString(16)}';
}

class CrashReporter {
  CrashReporter({required this.apiBaseUrl, required this.store, http.Client? client,
    this.platform, this.release})
    : _client = client ?? http.Client();

  /// Null until [install]; the Privacy screen hides the switch then.
  static CrashReporter? instance;

  static const maxPerRun = 5;

  final Uri apiBaseUrl;
  final TokenStore store;
  final http.Client _client;
  final String? platform;
  final String? release;
  final _sent = <String>{};

  Future<bool> get enabled async => await store.read(errorReportsKey) != 'off';

  Future<void> setEnabled(bool on) =>
    on ? store.delete(errorReportsKey) : store.write(errorReportsKey, 'off');

  String get _platform => platform ?? (defaultTargetPlatform == TargetPlatform.iOS ? 'ios' : 'android');

  Future<String> _release() async {
    if (release != null) return release!;
    final info = await ZulipBinding.instance.packageInfo;
    final v = info == null ? '' : '${info.version}+${info.buildNumber}';
    return v.replaceAll(RegExp('[^A-Za-z0-9._+-]'), '');
  }

  /// [kind] is `screen` (drawing or handling a screen) or `background`.
  /// Never throws: counting is not worth another error.
  Future<void> report(String kind, Object error, StackTrace? stack) async {
    try {
      final code = crashCode(error, stack);
      if (_sent.length >= maxPerRun || !_sent.add('$kind $code')) return;
      if (!await enabled) return;
      final version = await _release();
      await _client.post(apiBaseUrl.replace(path: '${apiBaseUrl.path.replaceAll(RegExp(r'/$'), '')}/v1/support/crash'),
        headers: {'content-type': 'application/json'},
        body: jsonEncode({'route': '/phone/$kind', 'digest': code, 'platform': _platform,
          'release': version.length > 40 ? version.substring(0, 40) : version}),
      ).timeout(const Duration(seconds: 10));
    } catch (_) {
      // Offline or refused: the count is lost, nothing else.
    }
  }

  /// Listens to the two places Flutter hands over errors, keeping what was there.
  void listen() {
    final flutter = FlutterError.onError;
    FlutterError.onError = (details) {
      flutter?.call(details);
      if (!details.silent) unawaited(report('screen', details.exception, details.stack));
    };
    final other = PlatformDispatcher.instance.onError;
    PlatformDispatcher.instance.onError = (error, stack) {
      unawaited(report('background', error, stack));
      return other?.call(error, stack) ?? false;
    };
  }

  /// Release builds only: a developer's own crashes are on their screen.
  static void install(Uri apiBaseUrl) {
    if (!kReleaseMode) return;
    instance = CrashReporter(apiBaseUrl: apiBaseUrl, store: SecureTokenStore())..listen();
  }
}
