import 'package:flutter/foundation.dart';

/// Static application configuration.
abstract final class AppConfig {
  static const String appVersion = '0.1.0';

  /// Optional build-time override:
  /// `flutter run --dart-define=API_BASE_URL=https://api.example.org`
  static const String buildTimeApiBaseUrl = String.fromEnvironment('API_BASE_URL');

  static const Duration connectTimeout = Duration(seconds: 8);
  static const Duration receiveTimeout = Duration(seconds: 15);

  /// Default backend address for local development.
  ///
  /// The Android emulator reaches the host machine through 10.0.2.2; desktop,
  /// iOS simulator and web use the loopback address.
  static String defaultApiBaseUrl() {
    if (buildTimeApiBaseUrl.isNotEmpty) {
      return buildTimeApiBaseUrl;
    }
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000';
    }
    return 'http://127.0.0.1:8000';
  }
}

/// Validates and normalises a user-entered backend URL.
/// Returns null when the value is not an absolute http(s) URL without
/// query or fragment.
String? normalizeApiBaseUrl(String input) {
  final trimmed = input.trim();
  final uri = Uri.tryParse(trimmed);
  if (uri == null ||
      !(uri.scheme == 'http' || uri.scheme == 'https') ||
      uri.host.isEmpty ||
      uri.hasQuery ||
      uri.hasFragment ||
      uri.userInfo.isNotEmpty) {
    return null;
  }
  var normalized = uri.toString();
  while (normalized.endsWith('/')) {
    normalized = normalized.substring(0, normalized.length - 1);
  }
  return normalized;
}
