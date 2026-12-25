import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/career_stages.dart';

void main() {
  test("the phone's stages are the API's, ids and labels", () {
    final py = File('../services/agora/modules/profile/stages.py').readAsStringSync();
    final from = py.indexOf('STAGES: dict[str, str] = {');
    final block = py.substring(from, py.indexOf('}', from));
    final api = {for (final m in RegExp('"([a-z_]+)": "([^"]*)"').allMatches(block)) m[1]!: m[2]!};
    check(api).isNotEmpty();
    check(careerStages).deepEquals(api);
  });

  test('older spellings and unknown values read well', () {
    check(careerStageLabel('phd_student')).equals('PhD');
    check(careerStageLabel('retired')).equals('Retired');
    check(careerStageLabel('lab_manager')).equals('Lab manager');
  });
}
