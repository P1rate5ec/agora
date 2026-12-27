import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../auth/token_provider.dart';

/// Error from an Agora or Mastodon HTTP call.
class AgoraApiException implements Exception {
  AgoraApiException(this.statusCode, this.message, [this.detail]);

  final int statusCode;
  final String message;

  /// The server's `detail` when it is structured (a JSON object), e.g.
  /// `{"code": "reauth_required", ...}`, or a `code` sent beside a plain `detail`; null otherwise.
  final Json? detail;

  /// `detail.code` when the server sent one.
  String? get code => detail?['code'] is String ? detail!['code'] as String : null;

  bool get isUnauthorized => statusCode == 401;

  /// The account has not passed the sign-up age check (services/agora/core/auth.py AGE_CHECK_DETAIL).
  bool get isAgeCheckRequired => statusCode == 403 && message.startsWith('finish the age check first');

  @override
  String toString() => 'AgoraApiException($statusCode): $message';
}

typedef Json = Map<String, Object?>;

/// Small JSON-over-HTTP helper with bearer auth and one retry after 401.
class JsonHttp {
  JsonHttp({required this.baseUrl, required this.tokens, http.Client? client})
    : _client = client ?? http.Client();

  final Uri baseUrl;
  final TokenProvider tokens;
  final http.Client _client;

  /// The largest answer the app reads into memory; pictures are at most 8 MB on the server.
  static const maxBytes = 16 * 1024 * 1024;
  static const _maxRedirects = 3;

  /// Called when the server answers that this account has not passed the sign-up age check
  /// (403 "finish the age check first"), so the app can show the age step (app.dart).
  void Function()? onAgeCheckRequired;

  Uri url(String path, [Map<String, Object?>? query]) {
    final base = baseUrl.toString().replaceAll(RegExp(r'/+$'), '');
    final q = <String, String>{
      for (final e in (query ?? const <String, Object?>{}).entries)
        if (e.value != null) e.key: '${e.value}',
    };
    final u = Uri.parse('$base$path');
    return q.isEmpty ? u : u.replace(queryParameters: q);
  }

  Future<Object?> get(String path, {Map<String, Object?>? query}) =>
    send('GET', path, query: query);

  Future<Object?> post(String path, {Object? body, Map<String, Object?>? query}) =>
    send('POST', path, body: body, query: query);

  Future<Object?> put(String path, {Object? body}) => send('PUT', path, body: body);

  Future<Object?> patch(String path, {Object? body}) => send('PATCH', path, body: body);

  Future<Object?> delete(String path, {Map<String, Object?>? query}) =>
    send('DELETE', path, query: query);

  Future<Object?> send(String method, String path,
      {Object? body, Map<String, Object?>? query}) async {
    return _answer(() => _once(method, path, body, query));
  }

  /// One file with form fields (`multipart/form-data`, the file under `file`).
  Future<Object?> upload(String path, {required List<int> bytes, required String fileName,
      Map<String, String> fields = const {}}) => _answer(() async {
    final req = http.MultipartRequest('POST', url(path))
      ..headers['Accept'] = 'application/json'
      ..fields.addAll(fields)
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: fileName));
    final token = await tokens.accessToken();
    if (token != null) req.headers['Authorization'] = 'Bearer $token';
    return _send(req);
  });

  /// A file behind the member's sign-in (a profile picture), as it is. [path] may carry its own query.
  Future<Uint8List> bytes(String path) async =>
    (await _checked(() => _get(url(path), {}))).bodyBytes;

  /// Sends [req], whose headers carry the member's token: never on to an address the answer names.
  Future<http.Response> _send(http.BaseRequest req) async {
    req.followRedirects = false;
    final resp = await _client.send(req);
    final bytes = BytesBuilder(copy: false);
    if ((resp.contentLength ?? 0) <= maxBytes) {
      await for (final chunk in resp.stream) {
        bytes.add(chunk);
        if (bytes.length > maxBytes) break;
      }
    }
    if ((resp.contentLength ?? 0) > maxBytes || bytes.length > maxBytes) {
      throw AgoraApiException(resp.statusCode, 'the answer is too large');
    }
    return http.Response.bytes(bytes.takeBytes(), resp.statusCode, headers: resp.headers,
      request: resp.request, reasonPhrase: resp.reasonPhrase);
  }

  /// A GET that may be moved, but only within the same server: the token goes nowhere else.
  Future<http.Response> _get(Uri from, Map<String, String> headers) async {
    var at = from;
    for (var hop = 0;; hop++) {
      final req = http.Request('GET', at)..headers.addAll(headers);
      final token = await tokens.accessToken();
      if (token != null) req.headers['Authorization'] = 'Bearer $token';
      final resp = await _send(req);
      final to = resp.headers['location'];
      if (to == null || !const {301, 302, 303, 307, 308}.contains(resp.statusCode)) return resp;
      at = at.resolve(to);
      if (hop >= _maxRedirects || at.origin != baseUrl.origin) {
        throw AgoraApiException(resp.statusCode, 'the server sent the app somewhere else');
      }
    }
  }

  Future<Object?> _answer(Future<http.Response> Function() once) async {
    final resp = await _checked(once);
    if (resp.bodyBytes.isEmpty) return null;
    try {
      return jsonDecode(utf8.decode(resp.bodyBytes));
    } on FormatException {
      throw AgoraApiException(resp.statusCode, 'the answer could not be read');
    }
  }

  Future<http.Response> _checked(Future<http.Response> Function() once) async {
    var resp = await once();
    if (resp.statusCode == 401 && await tokens.refresh()) resp = await once();
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      final error = AgoraApiException(resp.statusCode, _errorMessage(resp), _errorDetail(resp));
      if (error.isAgeCheckRequired) onAgeCheckRequired?.call();
      throw error;
    }
    return resp;
  }

  Future<http.Response> _once(
      String method, String path, Object? body, Map<String, Object?>? query) async {
    if (method == 'GET' && body == null) return _get(url(path, query), {'Accept': 'application/json'});
    final req = http.Request(method, url(path, query));
    req.headers['Accept'] = 'application/json';
    final token = await tokens.accessToken();
    if (token != null) req.headers['Authorization'] = 'Bearer $token';
    if (body != null) {
      req.headers['Content-Type'] = 'application/json';
      req.body = jsonEncode(body);
    }
    return _send(req);
  }

  static Json? _errorDetail(http.Response resp) {
    try {
      final decoded = jsonDecode(resp.body);
      final d = decoded is Map ? decoded['detail'] : null;
      if (d is Map) return d.cast<String, Object?>();
      // Some answers send the sentence and the machine-readable reason side by side: {"detail": "...", "code": "..."}.
      if (d is String && decoded is Map && decoded['code'] is String) return {'code': decoded['code'], 'message': d};
      return null;
    } on FormatException {
      return null;
    }
  }

  static String _errorMessage(http.Response resp) {
    try {
      final decoded = jsonDecode(resp.body);
      if (decoded is Map) {
        final d = decoded['detail'] ?? decoded['error'] ?? decoded['message'];
        if (d is Map && d['message'] is String) return d['message'] as String;
        if (d != null) return '$d';
      }
    } on FormatException {
      // fall through
    }
    return 'HTTP ${resp.statusCode}';
  }
}

// Tolerant readers for JSON fields (servers are still being written).
String str(Object? v, [String fallback = '']) => v == null ? fallback : '$v';

String? strOrNull(Object? v) => v == null ? null : '$v';

bool boolean(Object? v) => v == true;

int integer(Object? v) => v is num ? v.toInt() : int.tryParse('${v ?? ''}') ?? 0;

double number(Object? v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}') ?? 0;

List<String> strList(Object? v) =>
  v is List ? [for (final x in v) if (x != null) '$x'] : const [];

Json obj(Object? v) => v is Map ? v.cast<String, Object?>() : <String, Object?>{};

List<Json> objList(Object? v) => v is List ? [for (final x in v) obj(x)] : const [];

DateTime? date(Object? v) => v == null ? null : DateTime.tryParse('$v');
