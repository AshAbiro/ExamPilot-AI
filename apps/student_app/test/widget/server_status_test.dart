import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/fake_http.dart';
import '../support/fixtures.dart';
import '../support/test_app.dart';

void main() {
  testWidgets('shows a ready server with its checks and version', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.serverStatus,
      handler: (request) => switch (request.uri.path) {
        '/ready' => FakeResponse.json(200, readinessJson()),
        '/api/v1/version' => FakeResponse.json(200, versionJson()),
        _ => throw StateError('unexpected ${request.uri}'),
      },
    );

    expect(find.text(testBaseUrl), findsOneWidget);
    expect(find.text('Server is ready'), findsOneWidget);
    expect(find.text('API v1 · server 0.1.0'), findsOneWidget);
    expect(find.text('database'), findsOneWidget);
  });

  testWidgets('a 503 readiness response is shown as not ready, not as an error', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.serverStatus,
      handler: (request) => switch (request.uri.path) {
        '/ready' => FakeResponse.json(503, readinessJson(ready: false)),
        _ => errorEnvelope(503, 'service_unavailable', 'Database unavailable'),
      },
    );

    expect(find.text('Server is running but not ready'), findsOneWidget);
    expect(find.text('Failed'), findsOneWidget);
  });

  testWidgets('an unreachable server is reported', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.serverStatus,
      handler: (request) => const FakeResponse.transportError(DioExceptionType.connectionTimeout),
    );

    expect(find.text('Server could not be reached'), findsOneWidget);
    expect(find.text('The server took too long to respond'), findsOneWidget);
  });
}
