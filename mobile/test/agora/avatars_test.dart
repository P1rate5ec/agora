import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:image/image.dart' as img;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/photos/photos.dart';
import 'package:zulip/agora/screens/avatar_builder.dart';
import 'package:zulip/agora/screens/profile.dart';
import 'package:zulip/agora/widgets/avatar_art.dart';
import 'package:zulip/agora/widgets/member_avatar.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _me = '/v1/avatars/me';
Map<String, Object?> get _file => (jsonDecode(File('../services/agora/modules/avatars/data/catalogue.json')
  .readAsStringSync()) as Map).cast();
List<Map<String, Object?>> get _slots => [for (final s in _file['slots'] as List) (s as Map).cast()];
List<Map<String, Object?>> _options(Map<String, Object?> slot) =>
  [for (final o in slot['options'] as List) (o as Map).cast()];

Map<String, Object?> _mine({String mode = 'builder', Map<String, String> spec = const {'bg': 'dusk', 'skin': 'lilac'},
    bool photo = false, String? removed, int v = 1}) => {'user_id': 'u1', 'mode': mode, 'spec': spec,
  'has_photo': photo, 'photo_url': photo ? '$_me/photo?v=$v' : null, 'photo_removed_reason': removed, 'step': 8};

final _png = Uint8List.fromList(img.encodePng(img.Image(width: 8, height: 8)));
http.Response _picture() => http.Response.bytes(_png, 200, headers: {'content-type': 'image/png'});

/// The real catalogue, locked for a member at step 8, and a member with a built avatar.
FakeBackend _backend({Map<String, Object?>? mine}) => FakeBackend()
  ..on('GET /v1/avatars/catalogue', {'slots': [for (final s in _slots) {...s, 'options': [for (final o in _options(s))
    {...o, 'locked': ((o['min_step'] as int?) ?? 1) > 8}]}]})
  ..on('GET $_me', mine ?? _mine())
  ..on('GET $_me/photo-visibility', {'photo_visibility': 'matches', 'default': 'matches',
    'levels': ['public', 'followers', 'matches', 'private']})
  ..routes['GET $_me/photo'] = (_) => _picture();

void main() {
  test('every part the server offers can be drawn, in the same colours', () {
    for (final slot in _slots) {
      final id = slot['id']! as String;
      check(because: id, avatarDefault).containsKey(id);
      for (final o in _options(slot)) {
        final option = o['id']! as String;
        if (o['color'] case final String colour) {
          check(because: '$id $option', avatarColors[id]?[option])
            .equals(int.parse(colour.replaceFirst('#', 'ff'), radix: 16));
        } else {
          check(because: id, avatarShapes[id]!).contains(option);
        }
      }
    }
  });

  test('rank steps have their names', () {
    check(rankWords(1)).equals((tier: 'Scholar', level: 'Rama'));
    check(rankWords(8)).equals((tier: 'Encyclopedist', level: 'Baxter'));
    check(rankWords(25)).equals((tier: 'Bombadil', level: 'Parallax'));
    check(rankWords(99)).equals((tier: 'Bombadil', level: 'Parallax'));
  });

  test('the token only ever goes to avatar addresses', () {
    final api = FakeBackend().services().agora.avatars;
    check(() => api.photo('https://elsewhere.test/x')).throws<ArgumentError>();
    check(() => api.photo('/v1/security/export')).throws<ArgumentError>();
  });

  group('next to a name', () {
    Widget people(List<String> ids) => Column(children: [
      for (final id in ids) MemberAvatar(key: Key(id), userId: id, name: 'Ada Byron Lovelace')]);

    testWidgets('all on screen are asked for once, together, and drawn as this viewer may see them', (tester) async {
      final fake = _backend()..on('GET /v1/avatars/batch', {'items': {
        'a': {'mode': 'builder', 'spec': {'bg': 'moss'}, 'photo_url': null},
        'b': {'mode': 'photo', 'spec': {'bg': 'sky'}, 'photo_url': '/v1/avatars/user/b/photo?v=2'}, 'c': null}})
        ..routes['GET /v1/avatars/user/b/photo'] = (_) => _picture();
      final s = fake.services();
      await tester.pumpWidget(screen(s, people(['a', 'b', 'c'])));
      check(find.text('AL').evaluate()).isEmpty(); // no initials while it is still loading
      await tester.pumpAndSettle();
      check(count(fake, 'GET /v1/avatars/batch')).equals(1);
      check(fake.last('GET /v1/avatars/batch').url.queryParameters['ids']).equals('a,b,c');
      Finder inside(String id, Type t) => find.descendant(of: find.byKey(Key(id)), matching: find.byType(t));
      check(inside('a', AvatarArt).evaluate()).length.equals(1);
      check(inside('b', Image).evaluate()).length.equals(1);
      check(find.text('AL').evaluate()).length.equals(1);
      check(fake.last('GET /v1/avatars/user/b/photo').headers['Authorization']).equals('Bearer dev:alice');

      // Shown again: from memory. After a change of one's own: asked again, for that one.
      await tester.pumpWidget(screen(s, const SizedBox()));
      await tester.pumpWidget(screen(s, people(['a'])));
      await tester.pumpAndSettle();
      check(count(fake, 'GET /v1/avatars/batch')).equals(1);
      s.avatars.forget('a');
      await tester.pumpAndSettle();
      check(fake.last('GET /v1/avatars/batch').url.queryParameters['ids']).equals('a');
      check(count(fake, 'GET /v1/avatars/batch')).equals(2);
    });

    testWidgets('a server without avatars leaves initials and is not asked for every row', (tester) async {
      final fake = FakeBackend();
      final s = fake.services();
      await tester.pumpWidget(screen(s, people(['a'])));
      await tester.pumpAndSettle();
      await tester.pumpWidget(screen(s, people(['a', 'b'])));
      await tester.pumpAndSettle();
      check(find.text('AL').evaluate()).length.equals(2);
      check(count(fake, 'GET /v1/avatars/batch')).equals(1);
    });

    testWidgets('sign-out drops them from memory', (tester) async {
      final fake = _backend()..on('GET /v1/avatars/batch', {'items': {'a': {'mode': 'builder', 'spec': {'bg': 'moss'}}}});
      final s = fake.services();
      await tester.pumpWidget(screen(s, people(['a'])));
      await tester.pumpAndSettle();
      await tester.pumpWidget(screen(s, const SizedBox()));
      await tester.runAsync(() => signOutAndWipe(s));
      await tester.pumpWidget(screen(s, people(['a'])));
      await tester.pumpAndSettle();
      check(count(fake, 'GET /v1/avatars/batch')).equals(2);
    });
  });

  group('the builder', () {
    testWidgets('own profile leads to it; a pick shows at once, saves, and can be undone', (tester) async {
      usePhone(tester);
      final fake = _backend()
        ..on('GET /v1/profile/me', {'user_id': 'u1', 'display_name': 'Alice'})
        ..routes['PUT $_me/builder'] = (r) => _mine(spec: ((jsonDecode(r.body) as Map)['spec'] as Map).cast());
      await tester.pumpWidget(screen(fake.services(), const Scaffold(body: ProfileScreen())));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('profile-avatar')));
      check(find.text('Saved').evaluate()).length.equals(1);
      check(find.byKey(const Key('avatar-save')).evaluate()).isEmpty();

      await tester.tap(find.byKey(const Key('option-bg-moss')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('avatar-undo')));
      await tester.pumpAndSettle();
      check(find.text('Saved').evaluate()).length.equals(1);

      await tester.tap(find.byKey(const Key('option-bg-moss')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('avatar-save')));
      await tester.pumpAndSettle();
      check(fake.lastBody('PUT $_me/builder')).deepEquals({'spec': {'bg': 'moss', 'skin': 'lilac'}, 'use': true});
      check(find.text('Saved').evaluate()).length.equals(1);
      check(find.text('Avatar saved. It now shows next to your name.').evaluate()).length.equals(1);
    });

    testWidgets('a locked part says when it opens and cannot be picked', (tester) async {
      usePhone(tester);
      final semantics = tester.ensureSemantics();
      await tester.pumpWidget(screen(_backend().services(), const AvatarScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('part-cosmos')));
      check(tester.getSemantics(find.byKey(const Key('option-cosmos-star'))))
        .has((n) => n.label, 'label').equals('Star. Unlocks at Psychohistorian');
      await tester.tap(find.byKey(const Key('option-cosmos-star')), warnIfMissed: false);
      await tester.pumpAndSettle();
      check(find.text('Save avatar', skipOffstage: false).evaluate()).isEmpty();
      await tester.tap(find.byKey(const Key('option-cosmos-planet')));
      await tester.pumpAndSettle();
      check(find.text('Save avatar', skipOffstage: false).evaluate()).length.equals(1);
      await tester.scrollUntilVisible(find.textContaining('Your rank is'), 100, scrollable: find.byType(Scrollable).first);
      check(find.textContaining('Your rank is Encyclopedist · Baxter').evaluate()).length.equals(1);
      semantics.dispose();
    });

    testWidgets('a refused save keeps the picks and says why; leaving asks first', (tester) async {
      usePhone(tester);
      final fake = _backend()..routes['PUT $_me/builder'] =
        (_) => http.Response('{"detail":"slow down: too many changes in a short time, try again later"}', 400);
      await tester.pumpWidget(screen(fake.services(), Builder(builder: (context) => TextButton(
        onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const AvatarScreen())),
        child: const Text('go')))));
      await tester.tap(find.text('go'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('option-bg-moss')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('avatar-save')));
      await tester.pumpAndSettle();
      check(find.textContaining('Slow down').evaluate()).length.equals(1);
      check(find.byKey(const Key('avatar-save')).evaluate()).length.equals(1);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      check(find.text('Leave without saving?').evaluate()).length.equals(1);
      await tester.tap(find.byKey(const Key('avatar-leave')));
      await tester.pumpAndSettle();
      check(find.text('go').evaluate()).length.equals(1);
    });
  });

  group('your own picture', () {
    late Future<List<PickedPhoto>> Function(int) real;
    setUp(() => real = pickPhotos);
    tearDown(() => pickPhotos = real);

    testWidgets('upload, use, delete', (tester) async {
      usePhone(tester);
      pickPhotos = (_) async => [(name: 'me.png', bytes: _png)];
      final fake = _backend(mine: _mine(removed: 'not a picture of you'))
        ..on('POST $_me/photo', _mine(mode: 'photo', photo: true))
        ..on('PUT $_me/builder', _mine(photo: true))
        ..on('PUT $_me/mode', _mine(mode: 'photo', photo: true))
        ..on('DELETE $_me/photo', _mine());
      await tester.pumpWidget(screen(fake.services(), const AvatarScreen()));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('photo-upload')));
      check(latin1.decode(fake.last('POST $_me/photo').bodyBytes)).contains('filename="me.png"');
      check(find.text('Showing: your picture.').evaluate()).length.equals(1);
      check(find.bySemanticsLabel('Your uploaded picture').evaluate()).length.equals(1);
      check(find.text('Replace picture').evaluate()).length.equals(1);

      await tester.drag(find.byType(ListView), const Offset(0, 900));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Use this avatar'));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('photo-use')));
      check(fake.lastBody('PUT $_me/mode')).deepEquals({'mode': 'photo'});
      await tapShown(tester, find.byKey(const Key('photo-delete')));
      check(count(fake, 'DELETE $_me/photo')).equals(0);
      await tester.tap(find.byKey(const Key('confirm-run')));
      await tester.pumpAndSettle();
      check(count(fake, 'DELETE $_me/photo')).equals(1);
      check(find.text('Upload a picture').evaluate()).length.equals(1);
      check(find.text('Showing: your built avatar.').evaluate()).length.equals(1);
    });

    testWidgets('a moderator\'s reason is shown; an animated GIF is said to become a still', (tester) async {
      usePhone(tester);
      final gif = img.Image(width: 8, height: 8)..addFrame(img.Image(width: 8, height: 8));
      pickPhotos = (_) async => [(name: 'me.gif', bytes: img.encodeGif(gif))];
      final fake = _backend(mine: _mine(removed: 'not a picture of you'))..on('POST $_me/photo', _mine(mode: 'photo', photo: true));
      await tester.pumpWidget(screen(fake.services(), const AvatarScreen()));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(find.text('A moderator removed your picture: not a picture of you'), 200,
        scrollable: find.byType(Scrollable).first);
      await tapShown(tester, find.byKey(const Key('photo-upload')));
      check(find.textContaining('Only its first frame is shown').evaluate()).length.equals(1);
    });

    testWidgets('who sees it: the choice is saved, and goes back when refused', (tester) async {
      usePhone(tester);
      var refuse = false;
      final fake = _backend()..routes['PUT $_me/photo-visibility'] = (r) => refuse ? http.Response('{}', 500)
        : {...(jsonDecode(r.body) as Map).cast<String, Object?>(), 'levels': ['public', 'followers', 'matches', 'private']};
      await tester.pumpWidget(screen(fake.services(), const AvatarScreen()));
      await tester.pumpAndSettle();
      Future<void> choose(String word) async {
        await tapShown(tester, find.byKey(const Key('photo-audience')));
        await tester.tap(find.text(word).last);
        await tester.pumpAndSettle();
      }
      await choose('Followers');
      check(fake.lastBody('PUT $_me/photo-visibility')).deepEquals({'photo_visibility': 'followers'});
      check(find.textContaining('followers who are not connections still see your built avatar').evaluate()).length.equals(1);
      refuse = true;
      await choose('Public');
      check(find.textContaining('followers who are not connections').evaluate()).length.equals(1);
    });
  });

  testWidgets('fits a small phone at twice the text size', (tester) async {
    await checkLargeText(tester, _backend(mine: _mine(mode: 'photo', photo: true, removed: 'a reason')).services(),
      const AvatarScreen());
  });
}
