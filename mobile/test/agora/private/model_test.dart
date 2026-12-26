import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/features/anomaly/client.dart';
import 'package:zulip/agora/features/anomaly/words.dart';
import 'package:zulip/agora/features/humanhand/client.dart';

import 'server.dart';

void main() {
  test('a record says when it waits for me, and stops once sealed', () {
    check(HumanRecord.fromJson(one('hh_record_waiting')).waitingForMe).isTrue();
    final sealed = HumanRecord.fromJson(one('hh_sealed'));
    check(sealed.sealed).isTrue();
    check(sealed.waitingForMe).isFalse();
  });

  test('a match needs me only while it waits for my answer', () {
    final match = one('anomaly_match_introduced');
    check(AnomalyMatch.fromJson({...match, 'status': 'pending', 'my_consent': null}).needsMe).isTrue();
    check(AnomalyMatch.fromJson(match).needsMe).isFalse();
  });

  test('a direction the app does not know is never shown as a code', () {
    check(directionText('sideways_new')).equals('Something else');
  });
}
