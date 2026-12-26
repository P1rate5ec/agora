/// Outside Ear over `/v1/outsideear` (services/agora/modules/outsideear/router.py).
library;

import '../../api/json_http.dart';

const _v = '/v1/outsideear';
String _e(String id) => Uri.encodeComponent(id);

class EarResources {
  EarResources.fromJson(Json j)
    : framing = str(j['framing']), crisis = str(j['crisis']), topics = strList(j['topics']),
      checked = strList(j['checked']), notChecked = strList(j['not_checked']),
      readersAtOnce = integer(j['readers_at_once']), readersMax = integer(j['readers_max']),
      searchDays = integer(j['search_days']), conversationDays = integer(j['conversation_days']),
      erasedAfterDays = integer(j['erased_after_days']);

  final String framing, crisis;
  final List<String> topics, checked, notChecked;
  final int readersAtOnce, readersMax, searchDays, conversationDays, erasedAfterDays;
}

class EarRequest {
  EarRequest.fromJson(Json j)
    : id = str(j['id']), topics = str(j['topics']), situation = str(j['situation']), status = str(j['status']),
      conversationId = strOrNull(j['conversation_id']), askedOn = str(j['asked_on']),
      searchUntil = strOrNull(j['search_until']), canAskAgain = boolean(j['can_ask_again']);

  final String id, topics, situation, status, askedOn;
  final String? conversationId, searchUntil;
  final bool canAskAgain;
}

class EarAdviser {
  EarAdviser.fromJson(Json j)
    : topics = strList(j['topics']), monthlyCapacity = integer(j['monthly_capacity']), active = boolean(j['active']),
      usedThisMonth = integer(j['used_this_month']), verified = boolean(j['verified']), basis = str(j['basis']);

  final List<String> topics;
  final int monthlyCapacity, usedThisMonth;
  final bool active, verified;
  final String basis;
}

class EarPenName {
  EarPenName.fromJson(Json j)
    : name = str(j['pen_name']), enabled = boolean(j['enabled']), badges = strList(j['show_badges']);

  final String name;
  final bool enabled;
  final List<String> badges;
}

class EarOffer {
  EarOffer.fromJson(Json j)
    : id = str(j['offer_id']), topics = str(j['topics']), situation = str(j['situation']),
      answerBy = strOrNull(j['answer_by']);

  final String id, topics, situation;
  final String? answerBy;
}

class EarConversationRow {
  EarConversationRow.fromJson(Json j)
    : id = str(j['id']), role = str(j['role']), penName = str(j['pen_name']), topics = str(j['topics']),
      open = j['status'] == 'open', endsOn = str(j['ends_on']), unread = boolean(j['unread']);

  final String id, role, penName, topics, endsOn;
  final bool open, unread;
}

class EarFace {
  EarFace.fromJson(Json j)
    : pid = str(j['pid']), role = str(j['role']), penName = str(j['pen_name']), badges = strList(j['badges']),
      verified = boolean(j['verified']), basis = str(j['basis']);

  final String pid, role, penName, basis;
  final List<String> badges;
  final bool verified;
}

class EarMessage {
  EarMessage.fromJson(Json j)
    : author = str(j['author']), body = str(j['body']), sentOn = str(j['sent_on']);

  final String author, body, sentOn;
}

class EarConversation {
  EarConversation.fromJson(Json j)
    : id = str(j['id']), you = EarFace.fromJson(obj(j['you'])), other = EarFace.fromJson(obj(j['counterpart'])),
      topics = str(j['topics']), situation = str(j['situation']), open = j['status'] == 'open',
      endsOn = str(j['ends_on']), erasedOn = strOrNull(j['erased_on']),
      thanksText = j['thanks'] == null ? null : str(obj(j['thanks'])['text']),
      thanksId = strOrNull(obj(j['thanks'])['id']),
      thanksProfile = str(obj(j['thanks'])['profile'], 'none'), framing = str(j['framing']),
      crisis = str(j['crisis']), messages = [for (final m in objList(j['messages'])) EarMessage.fromJson(m)];

  final String id, topics, situation, endsOn, thanksProfile, framing, crisis;
  final EarFace you, other;
  final bool open;
  final String? erasedOn, thanksText, thanksId;
  final List<EarMessage> messages;

  bool get asker => you.role == 'requester';
}

class OutsideEarClient {
  OutsideEarClient(this.http);

  final JsonHttp http;

  /// 404 means "not set up yet", which is not an error.
  Future<T?> _orNull<T>(String path, T Function(Json) read) async {
    try {
      return read(obj(await http.get(path)));
    } on AgoraApiException catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  Future<EarResources> resources() async => EarResources.fromJson(obj(await http.get('$_v/resources')));

  Future<List<EarRequest>> requests() async =>
    [for (final r in objList(await http.get('$_v/requests'))) EarRequest.fromJson(r)];

  Future<void> ask({required String situation, required String topics, required List<String> namedParties,
      required List<String> namedPeople, required bool verifiedOnly, required bool usePenName}) =>
    http.post('$_v/requests', body: {'situation': situation, 'topics': topics, 'named_parties': namedParties,
      'named_people': namedPeople, 'verified_only': verifiedOnly, 'use_pen_name': usePenName});

  Future<void> closeRequest(String id) => http.post('$_v/requests/${_e(id)}/close');

  Future<void> askAgain(String id) => http.post('$_v/requests/${_e(id)}/again');

  Future<EarAdviser?> adviser() => _orNull('$_v/adviser/me', EarAdviser.fromJson);

  Future<void> saveAdviser({required List<String> topics, required int capacity, required bool active}) =>
    http.put('$_v/adviser', body: {'topics': topics, 'monthly_capacity': capacity, 'active': active});

  Future<void> leaveAdvising() => http.delete('$_v/adviser');

  Future<EarPenName?> penName() => _orNull('/v1/profile/persona', EarPenName.fromJson);

  /// Changes the name only: the badges the member already shows stay as they are.
  Future<void> savePenName(String name, EarPenName? now) => http.put('/v1/profile/persona',
    body: {'pen_name': name, 'enabled': true, 'show_badges': now?.badges ?? const <String>[]});

  Future<List<EarOffer>> offers() async =>
    [for (final o in objList(await http.get('$_v/offers'))) EarOffer.fromJson(o)];

  /// The conversation to open, when accepting made one.
  Future<String?> respond(String offerId, bool accept) async => strOrNull(obj(
    await http.post('$_v/offers/${_e(offerId)}/respond', body: {'accept': accept}))['conversation_id']);

  Future<List<EarConversationRow>> conversations() async =>
    [for (final c in objList(await http.get('$_v/conversations'))) EarConversationRow.fromJson(c)];

  Future<EarConversation> conversation(String id) async =>
    EarConversation.fromJson(obj(await http.get('$_v/conversations/${_e(id)}')));

  Future<void> send(String id, String body) =>
    http.post('$_v/conversations/${_e(id)}/messages', body: {'body': body});

  Future<void> close(String id, {required bool avoid}) =>
    http.post('$_v/conversations/${_e(id)}/close', body: {'avoid': avoid});

  Future<void> report(String id, {required String reason, required String note, required bool includeMessages,
      required bool close}) => http.post('$_v/conversations/${_e(id)}/report',
    body: {'reason': reason, 'note': note, 'include_messages': includeMessages, 'close': close});

  Future<void> thank(String id, {required String text, required bool onProfile, required bool ack}) =>
    http.post('$_v/conversations/${_e(id)}/thanks',
      body: {'text': text, 'count_on_profile': onProfile, 'reveal_identity_ack': ack});

  Future<void> answerProfileThanks(String id, bool accept) => http.post('$_v/conversations/${_e(id)}/thanks/profile',
    body: {'accept': accept, 'reveal_identity_ack': accept});
}
