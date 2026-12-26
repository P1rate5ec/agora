import 'fake_http.dart';

const _when = '2026-12-20T10:00:00Z';

const reputationOfU2 = {'user_id': 'u2', 'visible': true,
  'rank': {'name': 'Bright Nova', 'step': 8, 'steps': 25, 'radiants': 420, 'parsecs': 0},
  'radiants': {'post': 300, 'comment': 80, 'total': 420}, 'awards': [{'id': 'a1', 'name': 'Clear Signal', 'visible': true}]};

const openVote = {'id': 'p1', 'group_id': 'g1', 'proposer_id': 'u2', 'action': 'custom', 'title': 'Meet every second week',
  'status': 'open', 'payload': <String, Object?>{}, 'closes_at': '2027-01-02T10:00:00Z', 'my_vote': null, 'result': null};

const dispute = {'id': 'd1', 'group_id': 'g1', 'subject_kind': 'authorship', 'subject_id': 'The soil paper',
  'parties': ['u1', 'u2'], 'statement': 'The order of names was changed.', 'status': 'mediation', 'mediator_assigned': true,
  'you_mediate': false, 'resolution': 'Names in order of work done.', 'responses': {'u2': 'accept'}};

/// Papers, reputation, group rules, dead ends, what others see, why Discover is empty.
void onMore(FakeBackend fake) {
  void on(String path, Object? body) => fake.on('GET $path', body);
  on('/v1/integrations/works', [{'id': 'w1', 'title': 'Soil fungi in a warmer world', 'year': 2024, 'doi': '10.1/x',
    'source': 'orcid'}]);
  on('/v1/integrations/verified', {'orcid': '0000-0002-1825-0097', 'available': true});
  on('/v1/integrations/identity', {'claim': null});
  on('/v1/reputation/me', {...reputationOfU2, 'user_id': 'u1',
    'rank': {'name': 'Bright Nova', 'step': 8, 'steps': 25, 'radiants': 420, 'parsecs': 0, 'next_at': 600,
      'next_name': 'Steady Nova', 'progress': 0.4},
    'radiants': {'post': 300, 'comment': 80, 'awardee': 20, 'awarder': 5, 'help': 15, 'total': 420}, 'chronons': 4,
    'peer_awards_left': 2, 'vectors': [{'field': 'Ecology', 'share': 0.7}], 'settings': {'rank_visibility': 'public'},
    'recent': [{'id': 'c1', 'amount': 5, 'requested': 5, 'source_event': 'assists.confirmed', 'created_at': _when}],
    'awards': [{'id': 'a1', 'name': 'Clear Signal', 'note': 'Well explained', 'visible': true, 'created_at': _when}]});
  for (final id in ['u1', 'u2', 'u5', 'u7']) {
    on('/v1/reputation/user/$id', {...reputationOfU2, 'user_id': id});
  }
  on('/v1/reputation/settings', {'rank_visibility': 'public'});
  on('/v1/reputation/ladder', {'steps': [for (var i = 0; i < 25; i++) {'radiants': i * i * 10}]});
  on('/v1/governance/groups/g1/charter', {'version': 1, 'template': 'standard', 'adopted': true, 'rules': {'quorum': 0.5,
    'threshold': 'majority', 'duration_hours': 72, 'voting': 'One member, one vote.', 'membership': 'By vote.',
    'credit': 'As agreed.', 'money': 'By vote.'}});
  on('/v1/governance/groups/g1/proposals', [openVote, {...openVote, 'id': 'p2', 'title': 'Admit Dana', 'action': 'admit_member',
    'status': 'passed', 'my_vote': 'yes', 'result': {'yes': 2, 'no': 0, 'abstain': 0, 'eligible': 2}}]);
  on('/v1/governance/disputes', [dispute]);
  on('/v1/governance/disputes/d1', dispute);
  on('/v1/feed/dead-ends', {'items': [
    {'id': 'e1', 'author_id': 'u1', 'title': 'Drying cores at 105 degrees', 'body': 'The clay cracks.', 'methods': ['cores'],
      'visibility': 'public', 'created_at': _when},
    {'id': 'e2', 'author_id': 'u2', 'title': 'Cheap moisture probes', 'body': '', 'methods': <String>[],
      'visibility': 'private', 'created_at': _when}]});
  fake.on('POST /v1/profile/onboarding/preview', {'audiences': [
    {'audience': 'signed_out', 'profile': null},
    for (final a in ['member', 'group_member', 'follower', 'connection']) {'audience': a, 'profile': {'user_id': 'u1',
      'display_name': 'Ada Byron', 'fields': ['Mathematics'], if (a == 'connection') 'bio': 'Engines and numbers.'}}]});
  on('/v1/matching/empty-state', emptyState);
  on('/v1/matching/new-fit', {'enabled': true, 'wanted': false});
  on('/v1/matching/saved', {'items': [{'user_id': 'u5', 'display_name': 'Dana Kim', 'fields': ['Biology']}]});
  on('/v1/notifications/unread-count', {'unread_count': 3});
  on('/v1/chat/unread', {'total': 120, 'conversations': 2});
}

const emptyState = {'reason': 'all_seen', 'title': 'You have seen everyone for now', 'text': 'New people join every week.',
  'facts': [{'kind': 'skipped', 'count': 2, 'text': 'You skipped 2 people in the last 30 days.'}],
  'steps': [
    {'kind': 'complete_profile', 'label': 'Complete your profile', 'hint': 'Still missing: papers.', 'path': '/settings/papers'},
    {'kind': 'undo_skips', 'label': 'Bring back the people you skipped', 'hint': 'They are never told.', 'path': null},
    {'kind': 'new_fit_notice', 'label': 'Tell me when new people fit my work', 'hint': 'Once a week at most.', 'path': null},
    {'kind': 'questions', 'label': 'Read the open questions', 'hint': '', 'path': '/questions'},
    {'kind': 'from_the_future', 'label': 'Not known here', 'hint': '', 'path': null},
    {'kind': 'check_again', 'label': 'Check again', 'hint': '', 'path': null}],
  'new_fit': {'enabled': true, 'wanted': false}};
