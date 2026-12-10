import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

Map<String, Object?> readArb(String locale) {
  final file = File('lib/core/localization/arb/app_$locale.arb');
  return (jsonDecode(file.readAsStringSync()) as Map<String, Object?>);
}

Set<String> messageKeys(Map<String, Object?> arb) =>
    arb.keys.where((key) => !key.startsWith('@')).toSet();

Set<String> placeholders(String message) =>
    RegExp(r'\{(\w+)[,}]').allMatches(message).map((m) => m.group(1)!).toSet();

void main() {
  test('every English message has a Bangla translation and vice versa', () {
    final en = readArb('en');
    final bn = readArb('bn');

    expect(messageKeys(bn), messageKeys(en));
  });

  test('translations use the same placeholders', () {
    final en = readArb('en');
    final bn = readArb('bn');

    for (final key in messageKeys(en)) {
      expect(placeholders(bn[key]! as String), placeholders(en[key]! as String), reason: key);
    }
  });
}
