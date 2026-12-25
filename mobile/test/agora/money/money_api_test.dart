import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/money/deals_api.dart';
import 'package:zulip/agora/money/ideamarket_api.dart';
import 'package:zulip/agora/money/lookthenpay_api.dart';
import 'package:zulip/agora/money/payments_api.dart';

import '../fake_http.dart';
import 'money_fixtures.dart';

typedef _Spec = Map<String, dynamic>;

/// The server's own description of its routes, as the web's tests use it.
final _Spec _spec = jsonDecode(File('../web/src/lib/__tests__/fixtures/openapi.json').readAsStringSync()) as _Spec;

_Spec _resolve(Object? schema) {
  final s = schema as _Spec;
  if (s[r'$ref'] case final String ref) return (_spec['components']['schemas'] as _Spec)[ref.split('/').last] as _Spec;
  if (s['anyOf'] case final List<dynamic> any) {
    return _resolve(any.firstWhere((x) => (x as _Spec)['type'] != 'null'));
  }
  return s;
}

/// The route of a request in the description; fails when there is none.
({String route, _Spec op}) _find(String method, String path) {
  for (final MapEntry(key: route, value: ops) in (_spec['paths'] as _Spec).entries) {
    final op = (ops as _Spec)[method.toLowerCase()];
    if (op != null && RegExp('^${route.replaceAll(RegExp(r'\{\w+\}'), '[^/]+')}\$').hasMatch(path)
        // "/disputes/mine" is a route of its own, not a dispute called "mine".
        && (route == path || !(_spec['paths'] as _Spec).containsKey(path))) {
      return (route: route, op: op as _Spec);
    }
  }
  fail('$method $path is not a route of the server');
}

/// Runs [call] and checks the one request it makes against the description.
Future<(String, Object?)> _sent(Future<Object?> Function(FakeBackend fake) call, {Object? answer = const <String, Object?>{}}) async {
  final fake = FakeBackend();
  final all = _Any(fake, answer);
  await call(all.fake);
  final req = fake.requests.single;
  final (:route, :op) = _find(req.method, req.url.path);
  final names = {for (final p in (op['parameters'] as List? ?? const [])) if ((p as _Spec)['in'] == 'query') p['name']};
  check(because: '$route query', names.containsAll(req.url.queryParameters.keys)).isTrue();
  final schema = op['requestBody'] == null ? null
    : _resolve(((op['requestBody'] as _Spec)['content'] as _Spec)['application/json']['schema']);
  final body = req.body.isEmpty ? null : jsonDecode(req.body);
  if (schema == null) {
    check(because: '$route takes no body', body).isNull();
  } else {
    final sent = (body as Map? ?? const {}).keys.toSet();
    final known = (schema['properties'] as _Spec);
    check(because: '$route fields $sent', known.keys.toSet().containsAll(sent)).isTrue();
    check(because: '$route needs', sent.containsAll(schema['required'] as List? ?? const [])).isTrue();
    for (final e in (body as Map? ?? const {}).entries) {
      if (e.value == null) continue;
      final type = _resolve(known[e.key])['type'];
      check(because: '$route ${e.key}', switch (type) { 'string' => e.value is String, 'integer' => e.value is int,
        'number' => e.value is num, 'boolean' => e.value is bool, 'array' => e.value is List, 'object' => e.value is Map,
        _ => true }).isTrue();
    }
  }
  return ('${req.method} $route${req.url.query.isEmpty ? '' : '?${req.url.query}'}', body);
}

/// Answers whatever is asked with [answer].
class _Any {
  _Any(this.fake, Object? answer) {
    for (final m in ['GET', 'POST', 'PATCH', 'DELETE', 'PUT']) {
      for (final p in (_spec['paths'] as _Spec).keys) {
        fake.on('$m ${p.replaceAll(RegExp(r'\{\w+\}'), 'x')}', answer);
      }
    }
  }

  final FakeBackend fake;
}

void main() {
  PaymentsApi pay(FakeBackend f) => PaymentsApi(f.services().agora.http);
  DealsApi deals(FakeBackend f) => DealsApi(f.services().agora.http);
  LookThenPayApi ltp(FakeBackend f) => LookThenPayApi(f.services().agora.http);
  IdeaMarketApi ideas(FakeBackend f) => IdeaMarketApi(f.services().agora.http);

  test('payments requests fit the server', () async {
    final asked = <String, Object?>{};
    Future<void> go(Future<Object?> Function(FakeBackend) call, {Object? answer = const <String, Object?>{}}) async {
      final (r, b) = await _sent(call, answer: answer);
      asked[r] = b;
    }
    await go((f) => pay(f).config());
    await go((f) => pay(f).myWallets(), answer: const <Object>[]);
    await go((f) => pay(f).groupWallets('x'));
    await go((f) => pay(f).pool());
    await go((f) => pay(f).statement('x', filter: const StatementFilter(direction: 'in', kind: 'credit',
      since: '2026-12-01', until: '2026-12-24'), cursor: '7'));
    await go((f) => pay(f).topups('x'), answer: const <Object>[]);
    await go((f) => pay(f).myShares(), answer: const <Object>[]);
    await go((f) => pay(f).groupShares('x'), answer: const <Object>[]);
    await go((f) => pay(f).plans('x'), answer: const <Object>[]);
    await go((f) => pay(f).waive('x'));
    await go((f) => pay(f).askPool('x'));
    await go((f) => pay(f).setPlanActive('x', active: false));
    await go((f) => pay(f).cancelPlan('x'));
    check(asked['PATCH /v1/payments/plans/{plan_id}']).isA<Map<String, dynamic>>().deepEquals({'active': false});
    check(asked.keys).any((r) => r.equals('GET /v1/payments/wallets/{wallet_id}/statement?kind=credit&direction=in'
      '&since=2026-12-01&until=2026-12-24&cursor=7&limit=25'));
  });

  test('deal requests fit the server', () async {
    Future<Object?> body(Future<Object?> Function(FakeBackend) call) async => (await _sent(call)).$2;
    final list = const <Object>[];
    await _sent((f) => deals(f).deals(), answer: list);
    await _sent((f) => deals(f).deal('x'));
    await _sent((f) => deals(f).history('x'), answer: list);
    await _sent((f) => deals(f).receipts('x'), answer: list);
    await _sent((f) => deals(f).mediatorCases(), answer: list);
    check(await _sent((f) => deals(f).maxChangeRounds())).has((r) => r.$1, 'route').equals('GET /v1/escrow/options');
    check(await body((f) => deals(f).propose('x'))).isNull();
    check(await body((f) => deals(f).sign('x', 'abc'))).isA<Map<String, dynamic>>()
      .deepEquals({'terms_digest': 'abc'});
    check(await body((f) => deals(f).cancel('x', 'late'))).isA<Map<String, dynamic>>().deepEquals({'reason': 'late'});
    check(await body((f) => deals(f).deliver('x', 'x', 'here', [hash]))).isA<Map<String, dynamic>>()
      .deepEquals({'note': 'here', 'file_hashes': [hash]});
    check(await body((f) => deals(f).approve('x', 'x'))).isNull();
    check(await body((f) => deals(f).askForChanges('x', 'x', 'more'))).isA<Map<String, dynamic>>()
      .deepEquals({'note': 'more'});
    await body((f) => deals(f).releaseOnCheck('x', 'x'));
    await body((f) => deals(f).retryPayout('x', 'x'));
    check(await body((f) => deals(f).openDispute('x', 'why', []))).isA<Map<String, dynamic>>()
      .deepEquals({'statement': 'why', 'file_hashes': <String>[]});
    await body((f) => deals(f).addToCase('x', 'more', [hash]));
    await body((f) => deals(f).withdrawDispute('x'));
    check(await body((f) => deals(f).offer('x', 4000, 'n'))).isA<Map<String, dynamic>>()
      .deepEquals({'buyer_bps': 4000, 'note': 'n'});
    check(await body((f) => deals(f).acceptOffer('x', 'o1'))).isA<Map<String, dynamic>>()
      .deepEquals({'offer_id': 'o1'});
    await body((f) => deals(f).withdrawOffer('x'));
    await body((f) => deals(f).nameArbiter('x', 'u3'));
    await body((f) => deals(f).drawArbiters('x'));
    await body((f) => deals(f).strikeArbiter('x', 'u3'));
    check(await body((f) => deals(f).answerArbiter('x', accept: false))).isA<Map<String, dynamic>>()
      .deepEquals({'accept': false});
    check(await body((f) => deals(f).decide('x', 'split', buyerBps: 2500))).isA<Map<String, dynamic>>()
      .deepEquals({'outcome': 'split', 'buyer_bps': 2500});
    check(await body((f) => deals(f).decide('x', 'pay_seller'))).isA<Map<String, dynamic>>()
      .deepEquals({'outcome': 'pay_seller'});
    check(await body((f) => deals(f).resolve('x', 2500, 'r'))).isA<Map<String, dynamic>>()
      .deepEquals({'buyer_bps': 2500, 'seller_bps': 7500, 'reason': 'r'});
  });

  test('Look Then Pay requests fit the server', () async {
    check((await _sent((f) => ltp(f).listings(q: 'sea', kind: 'code', sort: 'price_low', cursor: '20'))).$1)
      .equals('GET /v1/lookthenpay/listings?q=sea&kind=code&sort=price_low&cursor=20');
    await _sent((f) => ltp(f).listings(mine: true));
    await _sent((f) => ltp(f).listing('x'));
    final (_, body) = await _sent((f) => ltp(f).edit(Listing(listing({'id': 'x'})), title: 'New', description: 'd',
      licence: 'l', price: 990));
    // The server replaces the description of the file as a whole, so the rest of it is sent back as it was.
    check(body).isA<Map<String, dynamic>>().deepEquals({'title': 'New', 'price_minor': 990, 'descriptor': {
      'description': 'd', 'kind': 'dataset', 'format': 'csv', 'licence': 'l', 'file_name': 'plankton.csv',
      'file_size': 4710}});
    await _sent((f) => ltp(f).withdraw('x'));
    await _sent((f) => ltp(f).relist('x'));
    await _sent((f) => ltp(f).remove('x'));
    await _sent((f) => ltp(f).report('x', 'spam', ''));
    await _sent((f) => ltp(f).purchases(role: 'seller', listingId: 'l1', cursor: '3'));
    await _sent((f) => ltp(f).purchase('x'));
    await _sent((f) => ltp(f).check('x'));
    await _sent((f) => ltp(f).stop('x'));
    await _sent((f) => ltp(f).key('x'));
    await _sent((f) => ltp(f).file('x'));
    await _sent((f) => ltp(f).received('x'));
  });

  test('Idea Market requests fit the server', () async {
    check((await _sent((f) => ideas(f).ideas(q: 'sea', forMe: true, sort: 'score'))).$1)
      .equals('GET /v1/ideamarket/ideas?q=sea&for_me=true&sort=score');
    await _sent((f) => ideas(f).idea('x'));
    await _sent((f) => ideas(f).leakCheck('public', 'sealed'));
    await _sent((f) => ideas(f).create(title: 'T', teaser: 't', fullText: 'f', fields: ['Ecology'], terms: terms));
    final (_, again) = await _sent((f) => ideas(f).edit('x', title: 'T', teaser: 't', fields: ['Ecology'], terms: terms,
      confirmOverlap: true));
    check((again as Map)['confirm_public_overlap']).equals(true);
    await _sent((f) => ideas(f).withdraw('x'));
    await _sent((f) => ideas(f).reopen('x'));
    await _sent((f) => ideas(f).report('x', 'spam', 'd'));
    await _sent((f) => ideas(f).findSimilar('x'));
    await _sent((f) => ideas(f).score('x', novelty: 1, specificity: 2, feasibility: 3, note: 'n'));
    await _sent((f) => ideas(f).removeScore('x'));
    await _sent((f) => ideas(f).scoresReceived('x'));
    await _sent((f) => ideas(f).scoresGiven());
    await _sent((f) => ideas(f).builders('x'));
    await _sent((f) => ideas(f).invite('x', 'u2'));
    await _sent((f) => ideas(f).interest('x', 'pitch'));
    await _sent((f) => ideas(f).matches(ideaId: 'i1'));
    await _sent((f) => ideas(f).match('x'));
    await _sent((f) => ideas(f).accept('x'));
    await _sent((f) => ideas(f).decline('x'));
    await _sent((f) => ideas(f).stepBack('x'));
    await _sent((f) => ideas(f).changeTerms('x', terms));
    check((await _sent((f) => ideas(f).sign('x', 'sha-1'))).$2).isA<Map<String, dynamic>>()
      .deepEquals({'agreement_sha256': 'sha-1'});
    await _sent((f) => ideas(f).overlap('x', 'notes'));
  });

  test('ids are encoded, so an odd id cannot reach another route', () async {
    final fake = FakeBackend();
    await check(deals(fake).deal('a/../b')).throws<Object>();
    check('${fake.requests.single.url}').equals('http://api.test/v1/escrow/deals/a%2F..%2Fb');
  });

  test('half an answer does not break a model', () {
    final d = Deal(const {});
    check(d.steps).isEmpty();
    check(d.arbiterStatus).isNull();
    check(d.needsMySignature).isFalse();
    check(Purchase(const {}).next).equals('done');
    check(Idea(const {}).fullText).isNull();
    check(IdeaMatch(const {'terms': null}).terms).isNull();
  });
}
