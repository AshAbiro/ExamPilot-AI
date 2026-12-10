import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/json_reader.dart';
import '../../../core/network/network_providers.dart';

@immutable
class ServerCheck {
  const ServerCheck({required this.name, required this.ok, required this.detail});

  final String name;
  final bool ok;
  final String? detail;
}

@immutable
class ServerStatus {
  const ServerStatus({
    required this.ready,
    required this.checks,
    required this.apiVersion,
    required this.appVersion,
  });

  /// Parses the `/ready` body (sent with HTTP 200 or 503).
  factory ServerStatus.fromReadiness(Object? json, {String? apiVersion, String? appVersion}) {
    final reader = JsonReader.from(json, 'readiness');
    final status = reader.string('status');
    if (status != 'ready' && status != 'not_ready') {
      throw FormatException('Unknown readiness status "$status"');
    }
    final checks = reader.objectMap('checks').entries.map((entry) {
      return ServerCheck(
        name: entry.key,
        ok: entry.value.string('status') == 'ok',
        detail: entry.value.optionalString('detail'),
      );
    }).toList()..sort((a, b) => a.name.compareTo(b.name));
    return ServerStatus(
      ready: status == 'ready',
      checks: checks,
      apiVersion: apiVersion,
      appVersion: appVersion,
    );
  }

  final bool ready;
  final List<ServerCheck> checks;
  final String? apiVersion;
  final String? appVersion;
}

/// Queries `/ready` and `/api/v1/version`. A failure to reach the server is
/// an `AsyncError` holding an `AppFailure`.
final serverStatusProvider = FutureProvider.autoDispose<ServerStatus>((ref) async {
  final api = ref.watch(apiClientProvider);
  final readiness = (await api.getJson('/ready', acceptStatus: const <int>{200, 503})).unwrap();

  String? apiVersion;
  String? appVersion;
  final version = await api.getJson('/api/v1/version');
  if (version case Success<Object?>(:final value)) {
    try {
      final reader = JsonReader.from(value, 'version');
      apiVersion = reader.string('api_version');
      appVersion = reader.string('app_version');
    } on FormatException {
      // Version information is optional for this screen.
    }
  }

  try {
    return ServerStatus.fromReadiness(readiness, apiVersion: apiVersion, appVersion: appVersion);
  } on FormatException catch (error) {
    throw InvalidResponseFailure(error.message);
  }
});
