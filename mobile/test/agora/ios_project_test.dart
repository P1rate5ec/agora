import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;

/// The iPhone project's files, as far as they can be checked without a Mac.
/// The build itself runs in .github/workflows/ios.yml.
void main() {
  const assets = 'ios/Runner/Assets.xcassets';
  Map<String, Object?> contents(String set) =>
    (jsonDecode(File('$assets/$set/Contents.json').readAsStringSync()) as Map).cast();
  List<Map<String, Object?>> images(String set) =>
    [for (final i in contents(set)['images']! as List) (i as Map).cast()];

  test('the Xcode project can be read: values with \$( ) are quoted', () {
    final bad = [for (final l in File('ios/Runner.xcodeproj/project.pbxproj').readAsLinesSync())
      if (RegExp(r'= [^";{(]*\$\(').hasMatch(l)) l.trim()];
    check(bad).isEmpty();
  });

  test('the app icon has light, dark and tinted versions, 1024 px, the first without transparency', () {
    final icons = images('AppIcon.appiconset');
    check(icons).length.equals(3);
    for (final i in icons) {
      final file = img.decodePng(File('$assets/AppIcon.appiconset/${i['filename']}').readAsBytesSync())!;
      check((file.width, file.height)).equals((1024, 1024));
      if (i['appearances'] == null) check(file.hasAlpha).isFalse();
    }
  });

  test('the launch screen shows the mark, in light and dark', () {
    final plist = File('ios/Runner/Info.plist').readAsStringSync();
    check(plist).contains('<key>UIImageName</key>\n\t\t<string>LaunchMark</string>');
    final marks = images('LaunchMark.imageset');
    check(marks).length.equals(6);
    for (final m in marks) {
      check(File('$assets/LaunchMark.imageset/${m['filename']}').existsSync()).isTrue();
    }
  });

  test('the app claims no other app\'s links, and says why it wants the camera and photos', () {
    final plist = File('ios/Runner/Info.plist').readAsStringSync();
    check(plist).contains('<string>org.agora.app</string>');
    check(plist.toLowerCase().contains('>zulip<')).isFalse();
    check(File('android/app/src/main/AndroidManifest.xml').readAsStringSync()).not((it) => it.contains('scheme="zulip"'));
    for (final use in ['NSCameraUsageDescription', 'NSPhotoLibraryUsageDescription']) {
      check(plist).contains('<key>$use</key>\n\t<string>Agora ');
    }
  });

  test('privacy manifests: no tracking, everything linked and with a purpose, both in their target', () {
    final app = File('ios/Runner/PrivacyInfo.xcprivacy').readAsStringSync();
    final extension = File('ios/NotificationService/PrivacyInfo.xcprivacy').readAsStringSync();
    int count(String s, String what) => what.allMatches(s).length;
    for (final f in [app, extension]) {
      check(RegExp(r'NSPrivacyTracking</key>\s*<false/>').hasMatch(f)).isTrue();
      check(RegExp(r'NSPrivacyTrackingDomains</key>\s*<array/>').hasMatch(f)).isTrue();
      check(f).contains('NSPrivacyAccessedAPICategoryFileTimestamp');
    }
    final types = count(app, '<key>NSPrivacyCollectedDataType</key>');
    check(types).isGreaterThan(0);
    check(RegExp(r'NSPrivacyCollectedDataTypeLinked</key>\s*<true/>').allMatches(app).length).equals(types);
    check(RegExp(r'NSPrivacyCollectedDataTypeTracking</key>\s*<false/>').allMatches(app).length).equals(types);
    check(count(app, 'PurposeAppFunctionality')).equals(types);
    check(count(extension, '<key>NSPrivacyCollectedDataType</key>')).equals(0);

    final project = File('ios/Runner.xcodeproj/project.pbxproj').readAsStringSync();
    // In the app's Resources; the extension's folder belongs to its target as a whole.
    check(project).contains('\t\t\t\tA60AA0010000000000000001 /* PrivacyInfo.xcprivacy in Resources */,');
  });

  test('the workflow and the TestFlight script build with the Flutter that pubspec.yaml names', () {
    final commit = RegExp(r'^  flutter: .*# ([0-9a-f]{40})$', multiLine: true)
      .firstMatch(File('pubspec.yaml').readAsStringSync())!.group(1)!;
    for (final path in ['ios-testflight/build-ios.sh', '../.github/workflows/ios.yml']) {
      final text = File(path).readAsStringSync();
      check(text).contains(r"s/^  flutter: .*# \([0-9a-f]\{40\}\)$/\1/p' pubspec.yaml");
      check(text).not((s) => s.contains(commit));
    }
  });
}
