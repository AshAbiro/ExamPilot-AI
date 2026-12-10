import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../settings/app_settings.dart';
import 'api_client.dart';

final apiBaseUrlProvider = Provider<String>(
  (ref) => ref.watch(settingsControllerProvider.select((s) => s.apiBaseUrl)),
);

/// Rebuilt whenever the base URL changes; the old client is closed.
final dioProvider = Provider<Dio>((ref) {
  final dio = createDio(ref.watch(apiBaseUrlProvider));
  ref.onDispose(dio.close);
  return dio;
});

final apiClientProvider = Provider<ApiClient>((ref) => ApiClient(ref.watch(dioProvider)));
