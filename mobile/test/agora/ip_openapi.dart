/// Checks a request against the web's copy of the server's contract (web/src/lib/__tests__/fixtures/openapi.json):
/// the route exists, only declared query parameters are sent, and the body fits its schema.
library;

import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:zulip/agora/api/json_http.dart';

final Json _spec = obj(jsonDecode(File('../web/src/lib/__tests__/fixtures/openapi.json').readAsStringSync()));

/// Null when [r] fits the contract, else what is wrong.
String? contractProblem(http.Request r) {
  final method = r.method.toLowerCase();
  final asked = r.url.path.split('/');
  Json? op;
  var best = -1;
  for (final e in obj(_spec['paths']).entries) {
    final parts = e.key.split('/');
    if (parts.length != asked.length || obj(e.value)[method] == null) continue;
    var fixed = 0, fits = true;
    for (var i = 0; i < parts.length; i++) {
      if (parts[i].startsWith('{')) {
        if (asked[i].isEmpty) fits = false;
      } else if (parts[i] == asked[i]) {
        fixed++;
      } else {
        fits = false;
      }
    }
    if (fits && fixed > best) {
      best = fixed;
      op = obj(obj(e.value)[method]);
    }
  }
  if (op == null) return 'no route ${r.method} ${r.url.path}';
  final params = [for (final p in objList(op['parameters'])) if (p['in'] == 'query') p];
  for (final q in r.url.queryParameters.keys) {
    if (!params.any((p) => p['name'] == q)) return 'undeclared query "$q" on ${r.url.path}';
  }
  for (final p in params) {
    if (p['required'] == true && !r.url.queryParameters.containsKey(p['name'])) return 'missing query "${p['name']}" on ${r.url.path}';
  }
  final content = obj(obj(op['requestBody'])['content']);
  if (content.isEmpty) return r.body.isEmpty ? null : 'a body where none is taken: ${r.url.path}';
  if (r.body.isEmpty) return obj(op['requestBody'])['required'] == true ? 'missing body: ${r.url.path}' : null;
  final problem = _fits(jsonDecode(r.body), obj(obj(content['application/json'])['schema']), 'body');
  return problem == null ? null : '${r.method} ${r.url.path}: $problem';
}

String? _fits(Object? v, Json schema, String at) {
  final ref = schema[r'$ref'];
  if (ref is String) return _fits(v, obj(obj(obj(_spec['components'])['schemas'])[ref.split('/').last]), at);
  final any = schema['anyOf'];
  if (any is List) {
    String? first;
    for (final s in any) {
      final p = _fits(v, obj(s), at);
      if (p == null) return null;
      first ??= p;
    }
    return first;
  }
  final values = schema['enum'];
  if (values is List && !values.contains(v)) return '$at: "$v" is not one of $values';
  switch (schema['type']) {
    case 'null':
      return v == null ? null : '$at should be null';
    case 'string':
      if (v is! String) return '$at should be a string, is $v';
      final min = schema['minLength'], max = schema['maxLength'];
      if (min is int && v.length < min) return '$at is shorter than $min';
      if (max is int && v.length > max) return '$at is longer than $max';
    case 'integer':
      if (v is! int) return '$at should be a whole number, is $v';
      if (schema['minimum'] case final num min when v < min) return '$at is below $min';
      if (schema['maximum'] case final num max when v > max) return '$at is above $max';
    case 'boolean':
      if (v is! bool) return '$at should be true or false, is $v';
    case 'array':
      if (v is! List) return '$at should be a list';
      for (final (i, x) in v.indexed) {
        final p = _fits(x, obj(schema['items']), '$at[$i]');
        if (p != null) return p;
      }
    case 'object':
      if (v is! Map) return '$at should be an object, is $v';
      final props = obj(schema['properties']);
      for (final k in strList(schema['required'])) {
        if (!v.containsKey(k)) return '$at.$k is missing';
      }
      final extra = schema['additionalProperties'];
      for (final e in v.entries) {
        if (props['${e.key}'] != null) {
          final p = _fits(e.value, obj(props['${e.key}']), '$at.${e.key}');
          if (p != null) return p;
        } else if (extra is Map) {
          final p = _fits(e.value, obj(extra), '$at.${e.key}');
          if (p != null) return p;
        } else if (props.isNotEmpty) {
          return '$at.${e.key} is not a field the server takes';
        }
      }
  }
  return null;
}
