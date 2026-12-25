import 'package:http/http.dart' as http;
import 'package:zulip/agora/api/feed_models.dart';

import 'fake_http.dart';

const _when = '2026-12-20T10:00:00Z';

Map<String, Object?> _post(String id, {Map<String, Object?> more = const {}}) => {
  'id': id, 'account_id': 'acc-u2', 'text': 'Soil moisture sensors, calibrated.', 'created_at': _when, 'replies': 1,
  'reblogs': 1, 'favourites': 2, 'author': {'user_id': 'u2', 'display_name': 'Bob Reyes'}, 'visibility': 'public',
  'spoiler_text': '', 'in_reply_to_id': null, 'media': <Object>[], 'mine': false, 'favourited': true, 'reblogged': true,
  'bookmarked': true, ...more};

final _posts = [_post('s1'), _post('s2', more: {'visibility': 'private', 'spoiler_text': 'Fieldwork', 'favourited': false,
  'reblogged': false, 'bookmarked': false}), _post('s3', more: {'mine': true, 'in_reply_to_id': 's1', 'reblogged': false})];

FeedStatus somePost() => FeedStatus.fromJson(_post('s1'));

const _author = {'user_id': 'u2', 'display_name': 'Bob Reyes', 'anonymous': false, 'mine': false,
  'flair': {'label': 'Scholar · Rama'}};

Map<String, Object?> community({String? role = 'admin', String status = 'approved'}) => {'slug': 'soil',
  'name': 'Soil science', 'description': 'All about soil', 'rules': 'Be kind.\nCite.', 'fields': ['Ecology'],
  'status': status, 'members': 12, 'joined': true, 'questions': 3, 'role': role, 'from_profile': false};

Map<String, Object?> _question(String id) => {'id': id, 'title': 'How do you sample soil cores?', 'excerpt': 'Details',
  'fields': ['Ecology'], 'communities': [{'slug': 'soil', 'name': 'Soil science'}], 'tags': ['field-work'],
  'audience': 'members', 'anonymous': false, 'author': _author, 'status': 'open', 'answer_count': 1, 'score': 2,
  'answered': true, 'created_at': _when, 'last_activity_at': _when, 'my_vote': 1, 'following': true, 'mine': false};

Map<String, Object?> _answer(String id, {String kind = 'answer', bool accepted = false,
    List<Object> replies = const []}) => {'id': id, 'kind': kind, 'depth': kind == 'answer' ? 0 : 1, 'body': 'Use a ring.',
  'status': 'visible', 'author': _author, 'score': 3, 'my_vote': -1, 'accepted': accepted, 'created_at': _when,
  'edited_at': _when, 'mine': false, 'replies': replies,
  'can': {'reply': true, 'edit': true, 'delete': true, 'vote': true, 'accept': true, 'moderate': true}};

Map<String, Object?> groupOf({String role = 'admin'}) => {'id': 'g1', 'name': 'Bayes club', 'description': 'Priors',
  'member_count': 2, 'my_role': role, 'visibility': 'public', 'chat_channel_id': '42', 'ai_policy': 'read',
  'max_members': 12};

const _profile = {'user_id': 'u1', 'display_name': 'Ada Byron', 'bio': 'Engines and numbers.', 'fields': ['Mathematics'],
  'methods': ['Proof'], 'topics': ['Computation'], 'career_stage': 'independent', 'goals': ['mentor'],
  'languages': ['English'], 'open_questions': ['Can it compose?'], 'availability': 'Weekends',
  'visibility': {'bio': 'matches'},
  'onboarding': {'steps': <Object>[], 'completed': false, 'completeness': 0.6, 'next_step': 'basics'}};

/// A server that has something to show on every screen, for the checks that go over all of them.
FakeBackend everything() {
  final fake = FakeBackend();
  void on(String path, Object? body) => fake.on('GET $path', body);
  on('/v1/features', {'features': <String, Object?>{for (final f in const ['agents', 'assists', 'collision', 'coldread',
    'frontdesk', 'missingpiece', 'overmyshoulder', 'secondopinion', 'securemsg', 'vault']) f: {'enabled': true}}});
  // Account
  on('/v1/account/me', {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': true, 'status': 'active',
    'admission': {'admitted': true, 'state': 'open'},
    'terms': {'version': 'v2', 'needs_acceptance': true, 'required': false}});
  on('/v1/account/privacy', {'appear_in_search': true, 'discoverable_by_email': false, 'search_engine_indexing': false,
    'show_online_status': true, 'read_receipts': true});
  on('/v1/security/overview', {'password': true, 'password_set_at': _when, 'authenticator_app': true, 'passkeys': 1,
    'recovery_codes': true, 'recovery_codes_left': 2, 'two_factor': true, 'checkup': [
      {'key': 'password', 'title': 'Use a password', 'done': true},
      {'key': 'two_factor', 'title': 'Turn on two-step sign-in', 'done': false}]});
  on('/v1/security/known-devices', {'items': [{'device': 'Firefox on Linux', 'first_seen': _when, 'last_seen': _when}]});
  on('/v1/security/sessions', {'items': [
    {'id': 's1', 'device': 'Agora on a phone', 'current': true, 'last_active_at': _when},
    {'id': 's2', 'device': 'Agora on the web', 'current': false, 'last_active_at': _when}]});
  // Profile, avatar, matching
  on('/v1/profile/me', _profile);
  on('/v1/profile/onboarding', {'steps': <Object>[], 'completed': true, 'deferred': true, 'needs_onboarding': false});
  for (final id in ['u2', 'u5', 'u7']) {
    on('/v1/profile/$id', {..._profile, 'user_id': id, 'display_name': 'Dana Kim'});
    on('/v1/assists/user/$id', {'user_id': id, 'count': 3, 'by_kind': {'code': 2, 'data': 1}});
  }
  on('/v1/assists/user/u1', {'user_id': 'u1', 'count': 3, 'by_kind': {'code': 2, 'data': 1}});
  on('/v1/avatars/batch', {'items': {'u1': null, 'u2': {'mode': 'builder', 'spec': {'bg': 'moss'}}}});
  on('/v1/avatars/me', {'user_id': 'u1', 'mode': 'photo', 'spec': {'bg': 'dusk'}, 'has_photo': true,
    'photo_url': '/v1/avatars/me/photo?v=1', 'photo_removed_reason': 'not a picture of you', 'step': 8});
  on('/v1/avatars/me/photo', http.Response('', 404));
  on('/v1/avatars/me/photo-visibility', {'photo_visibility': 'matches',
    'levels': ['public', 'followers', 'matches', 'private']});
  on('/v1/avatars/catalogue', {'slots': [
    {'id': 'bg', 'label': 'Background', 'options': [{'id': 'dusk', 'label': 'Dusk', 'color': '#2a2140'},
      {'id': 'moss', 'label': 'Moss', 'color': '#3f7a52', 'min_step': 11, 'locked': true}]},
    {'id': 'hair', 'label': 'Hair', 'options': [{'id': 'short', 'label': 'Short'}]}]});
  on('/v1/matching/suggestions', {'items': [{'user_id': 'u2', 'display_name': 'Bob Reyes', 'why': 'Same methods',
    'headline': 'Postdoc, biology', 'cross_field': true, 'shared_methods': ['MCMC'], 'shared_topics': ['Soil'],
    'evidence': [{'kind': 'offers', 'text': 'They offer Cryo-EM.'}]}]});
  on('/v1/matching/colleagues', {'items': [{'user_id': 'u5', 'display_name': 'Dana Kim', 'headline': 'Biology'}]});
  on('/v1/matching/answers', {'enabled': true, 'offers': ['MCMC'], 'wants': ['Cryo-EM'],
    'importance': {'Cryo-EM': 'high'}, 'distance': 3, 'limits': {'items': 8, 'length': 80},
    'levels': {'offers': 'shown', 'wants': 'matching', 'importance': 'matching', 'distance': 'off'}});
  on('/v1/matching/overlap', {'enabled': true, 'shown': true});
  on('/v1/matching/recognition', {'enabled': true, 'recognised': true});
  on('/v1/matching/collision/current', {'opted_in': true, 'collision': {'week': '2026-W49', 'user_id': 'u7',
    'display_name': 'Dana Kim', 'bridge': 'Both model diffusion', 'score': 0.4}});
  // Requests
  on('/v1/requests/incoming', [{'id': 'r1', 'from_user_id': 'u5', 'to_user_id': 'u1', 'note': 'Hi', 'status': 'pending',
    'filtered': false}]);
  on('/v1/requests/outgoing', [{'id': 'r2', 'from_user_id': 'u1', 'to_user_id': 'u2', 'note': 'Hi', 'status': 'pending'}]);
  on('/v1/requests/interviews', [{'id': 'iv1', 'kind': 'pair', 'other_user_id': 'u5', 'other_display_name': 'Dana Kim',
    'my_rating_done': false, 'jitsi_url': 'https://meet.test/a', 'conversation_id': '7'},
    {'id': 'iv2', 'kind': 'group', 'group_id': 'g1', 'newcomer_id': 'u3', 'conversation_id': '77',
      'jitsi_url': 'https://meet.test/b'}]);
  on('/v1/requests/group-interviews/iv2/ratings', {'yes': 1, 'no': 0});
  on('/v1/requests/connections', [{'user_id': 'u5', 'display_name': 'Dana Kim', 'conversation_id': '7'}]);
  // Feed
  final page = {'items': _posts, 'feed_linked': true, 'next_max_id': null};
  for (final p in ['home', 'for-you', 'bookmarks', 'users/u1/posts', 'users/u2/posts', 'users/u5/posts']) {
    on('/v1/feed/$p', page);
  }
  on('/v1/feed/posts/s1', {'status': _posts.first, 'ancestors': [_post('s0')], 'descendants': [_post('s4')],
    'post': _posts.first});
  on('/v1/feed/preferences', {'personalised': true});
  on('/v1/feed/following', {'following': {'u5': false}});
  on('/v1/feed/suggestions', {'people': [{'user_id': 'u5', 'display_name': 'Dana Kim', 'why': 'Same field'}],
    'groups': [{'id': 'g2', 'name': 'Soil lab'}]});
  // Groups
  on('/v1/groups', [groupOf()]);
  on('/v1/groups/g1', groupOf());
  on('/v1/groups/memberships/mine', <Object>[]);
  on('/v1/groups/invites/mine', [{'id': 'i1', 'group_id': 'g3', 'group_name': 'Soil lab'}]);
  on('/v1/groups/explore', {'groups': [
    {'id': 'g1', 'name': 'Bayes club', 'description': 'Priors', 'member_count': 1, 'my_state': 'member'},
    {'id': 'g2', 'name': 'Soil lab', 'member_count': 4, 'my_state': 'none'}], 'total': 2});
  on('/v1/groups/g1/members', [{'user_id': 'u1', 'display_name': 'Ada Byron', 'role': 'admin'},
    {'user_id': 'u2', 'display_name': 'Bob Reyes', 'role': 'member'},
    {'user_id': 'a1', 'display_name': 'Scribe', 'role': 'member', 'is_agent': true}]);
  on('/v1/groups/g1/join-requests', [{'id': 'r1', 'user_id': 'u3', 'display_name': 'Cleo', 'note': 'I work on priors',
    'was_removed': true, 'created_at': _when}]);
  on('/v1/groups/g1/bans', [{'user_id': 'u8', 'display_name': 'Hal'}]);
  on('/v1/groups/g1/links', [{'id': 'l1', 'token': groupToken, 'path': '/join/$groupToken', 'max_uses': 5, 'uses': 1,
    'status': 'active', 'expires_at': '2027-12-30T10:00:00Z'}]);
  on('/v1/groups/links/$groupToken', {'status': 'active', 'my_state': 'none',
    'group': {'id': 'g1', 'name': 'Bayes club', 'description': 'Priors', 'member_count': 3}});
  on('/v1/bots/groups/g1', [{'id': 'b1', 'name': 'Scribe', 'enabled': true}]);
  // Questions
  on('/v1/questions', {'items': [_question('q1'), _question('q2')], 'next_cursor': null});
  on('/v1/questions/saved', {'items': [_question('q1')], 'next_cursor': null});
  on('/v1/questions/similar', {'items': [_question('q2')]});
  on('/v1/questions/q1', {..._question('q1'), 'body': 'Which core size?', 'accepted_post_id': 'p1', 'comment_sort': 'best',
    'answers': [_answer('p1', accepted: true, replies: [_answer('p2', kind: 'reply')])], 'replies': <Object>[],
    'can': {'answer': true, 'reply': true, 'edit': true, 'close': true, 'delete': true, 'vote': true, 'accept': true,
      'follow': true, 'moderate': true}});
  on('/v1/questions/communities', {'items': [community()], 'mine': [community(status: 'pending')]});
  on('/v1/questions/communities/soil', community());
  on('/v1/questions/communities/soil/bans', {'items': [{'id': 'b1', 'user_id': 'u8', 'display_name': 'Hal',
    'reason': 'Spam', 'created_at': _when}]});
  on('/v1/questions/communities/soil/admins', {'items': [{'user_id': 'u1', 'display_name': 'Ada Byron'}]});
  // Secure messages (with a device set up: securemsg/ui_layout_test.dart)
  on('/v1/securemsg/config', {'suites': ['openpgp'], 'retention_days': 14, 'max_group_members': 10, 'recovery_wait_hours': 24});
  // Notifications
  on('/v1/notifications', {'items': [
    {'id': 'n1', 'kind': 'connect_request', 'title': 'Dana wants to connect', 'body': 'Hi', 'created_at': _when,
      'data': {'request_id': 'r1'}},
    {'id': 'n2', 'kind': 'questions.answer', 'title': 'New answer', 'body': '', 'created_at': _when, 'read_at': _when,
      'data': {'question_id': 'q1'}}]});
  on('/v1/notifications/preferences', {'kinds': {'connect_request': {'email': true}}, 'push_content': true,
    'defaults': {'push': true, 'email': false}, 'email_kinds': ['connect_request'], 'language': 'en'});
  on('/v1/notifications/controls', {'paused_until': null, 'quiet_hours': {'enabled': true, 'start': '22:00',
    'end': '07:00', 'timezone': 'Europe/Paris'}, 'email': {'digest': 'daily', 'language': 'en'},
    'push_previews': false});
  // Safety, support, search, agents
  on('/v1/moderation/blocks', [{'blocked_id': 'u9', 'display_name': 'Rae'}]);
  on('/v1/moderation/mutes', [{'user_id': 'u9', 'display_name': 'Rae'}]);
  on('/v1/moderation/restricts', [{'user_id': 'u9', 'display_name': 'Rae'}]);
  on('/v1/moderation/contact-prefs', {'who_can_request': 'everyone', 'who_can_message': 'connections'});
  on('/v1/moderation/muted-words', [{'id': 'w1', 'phrase': 'crypto', 'expires_at': '2027-12-26T00:00:00Z'}]);
  on('/v1/moderation/policy', {'summary': ['Be kind.', 'Cite.'], 'report_sla_hours': 24, 'contact': 'safety@example.org'});
  on('/v1/moderation/reports/mine', [{'id': 'r1', 'kind': 'post', 'reason': 'spam', 'status': 'resolved',
    'outcome': 'content_removed', 'created_at': _when}]);
  on('/v1/moderation/me/actions', [{'id': 'a1', 'kind': 'remove_content', 'reason': '', 'active': true,
    'reason_category': 'spam', 'created_at': _when, 'appeal': null}]);
  on('/v1/support/tickets', {'items': [{'id': 't1', 'subject': 'Cannot link my feed', 'status': 'waiting'}]});
  on('/v1/support/tickets/t1', {'id': 't1', 'subject': 'Feed', 'status': 'waiting', 'messages': [
    {'from_staff': false, 'body': 'It fails.'}, {'from_staff': true, 'body': 'Try again now.'}]});
  on('/v1/search', {'results': [{'type': 'people', 'id': 'u5', 'title': 'Dana Kim', 'snippet': 'soil fungi'}]});
  on('/v1/agents/settings', {'enabled': true, 'personal_ai': true});
  // Tools
  on('/v1/overmyshoulder/requests/mine', [{'id': 'h1', 'state': 'matched', 'instrument': 'Microscope',
    'problem': 'Blurry', 'urgency': 'high', 'role': 'requester', 'helper_id': 'u5', 'helper_name': 'Dana Kim',
    'notices': {'privacy': 'No patient data on camera.'}}]);
  on('/v1/overmyshoulder/pings', [{'id': 'h2', 'state': 'dispatching', 'instrument': 'Laser', 'problem': 'Drifts',
    'role': 'pinged', 'ping_status': 'pinged', 'notices': {'privacy': 'No patient data on camera.'}}]);
  on('/v1/overmyshoulder/helped', [{'id': 'h3', 'state': 'completed', 'instrument': 'Centrifuge', 'problem': 'Noise',
    'role': 'helper', 'requester_id': 'u6', 'requester_name': 'Sam Lee'}]);
  on('/v1/overmyshoulder/helper', {'skills_text': 'confocal', 'languages': ['en'], 'timezone': 'Europe/Paris',
    'windows': [{'days': [0, 1], 'start': '09:00', 'end': '17:00'}], 'active': true, 'on_call': false, 'sessions': 2});
  on('/v1/secondopinion/inbox', [{'id': 'o1', 'state': 'open', 'teaser': 'A plot', 'question': 'Is it real?'}]);
  on('/v1/missingpiece/inbox', [{'id': 'm1', 'title': 'Need NMR', 'description': 'Two samples', 'skills': ['NMR'],
    'why': 'You do NMR', 'my_status': 'pinged'}]);
  on('/v1/coldread/invitations', [{'assignment_id': 'a1', 'id': 'a1', 'title': 'Abstract', 'words': 120}]);
  on('/v1/frontdesk/desks/mine', [{'id': 'd1', 'title': 'Soil desk', 'waiting': 1}]);
  on('/v1/frontdesk/desks/d1/questions', [{'id': 'fq1', 'text': 'Which core?', 'status': 'escalated'}]);
  fake.on('PUT /v1/vault/keys/me', {'ok': true});
  on('/v1/vault/entries', [{'id': 'v1', 'kind': 'idea', 'sha256': 'ab' * 32, 'timestamp': _when}]);
  return fake;
}

const groupToken = 'abc123.ZmFrZXNpZ25hdHVyZTEyMzQ1Ng';
