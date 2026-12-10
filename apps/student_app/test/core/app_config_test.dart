import 'package:flutter_test/flutter_test.dart';
import 'package:student_app/core/config/app_config.dart';

void main() {
  group('normalizeApiBaseUrl', () {
    test('accepts http and https URLs and strips trailing slashes', () {
      expect(normalizeApiBaseUrl(' http://127.0.0.1:8000/ '), 'http://127.0.0.1:8000');
      expect(normalizeApiBaseUrl('https://api.example.org'), 'https://api.example.org');
      expect(
        normalizeApiBaseUrl('https://example.org/exampilot//'),
        'https://example.org/exampilot',
      );
    });

    test('rejects other schemes, relative values, queries, fragments and credentials', () {
      for (final value in <String>[
        '',
        'localhost:8000',
        'ftp://example.org',
        'javascript:alert(1)',
        'file:///etc/passwd',
        'http://example.org/?a=1',
        'http://example.org/#top',
        'http://user:secret@example.org',
        '/api',
      ]) {
        expect(normalizeApiBaseUrl(value), isNull, reason: value);
      }
    });
  });

  test('default base URL is a loopback or emulator address', () {
    final url = AppConfig.defaultApiBaseUrl();
    expect(
      url == 'http://127.0.0.1:8000' ||
          url == 'http://10.0.2.2:8000' ||
          AppConfig.buildTimeApiBaseUrl.isNotEmpty,
      isTrue,
    );
  });
}
