import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:student_app/core/errors/failures.dart';
import 'package:student_app/core/network/network_providers.dart';
import 'package:student_app/features/account/application/auth_controller.dart';

import '../support/fake_http.dart';
import '../support/practice_fixtures.dart';

void main() {
  test('an expired access token is refreshed once, even for concurrent requests', () async {
    var refreshes = 0;
    final adapter = FakeHttpAdapter((request) {
      final path = request.uri.path;
      if (path == '/api/v1/auth/login') {
        return FakeResponse.json(200, tokenJson());
      }
      if (path == '/api/v1/auth/refresh') {
        refreshes++;
        expect(requestBody(request)['refresh_token'], 'refresh-1');
        return FakeResponse.json(200, tokenJson(access: 'access-2', refresh: 'refresh-2'));
      }
      if (request.headers['Authorization'] == 'Bearer access-2') {
        return FakeResponse.json(200, <String, Object?>{'ok': true});
      }
      return errorEnvelope(401, 'unauthorized', 'The session is invalid or has expired.');
    });
    final container = ProviderContainer(
      overrides: [dioProvider.overrideWithValue(fakeDio(adapter))],
    );
    addTearDown(container.dispose);
    final auth = container.read(authControllerProvider.notifier);
    final api = container.read(apiClientProvider);

    expect(await auth.signIn(email: 'learner@example.org', password: 'pw'), isNull);
    final results = await Future.wait(<Future<Result<Object?>>>[
      auth.authorized((token) => api.getJson('/api/v1/attempts', bearer: token)),
      auth.authorized((token) => api.getJson('/api/v1/attempts', bearer: token)),
    ]);

    expect(results, everyElement(isA<Success<Object?>>()));
    expect(refreshes, 1);
    expect(container.read(authControllerProvider)?.accessToken, 'access-2');
  });

  test('a failed refresh signs the learner out', () async {
    final adapter = FakeHttpAdapter((request) {
      if (request.uri.path == '/api/v1/auth/login') {
        return FakeResponse.json(200, tokenJson());
      }
      return errorEnvelope(401, 'unauthorized', 'The session is invalid or has expired.');
    });
    final container = ProviderContainer(
      overrides: [dioProvider.overrideWithValue(fakeDio(adapter))],
    );
    addTearDown(container.dispose);
    final auth = container.read(authControllerProvider.notifier);
    final api = container.read(apiClientProvider);

    await auth.signIn(email: 'learner@example.org', password: 'pw');
    final result = await auth.authorized((token) => api.getJson('/api/v1/attempts', bearer: token));

    expect(result, isA<Failure<Object?>>());
    expect(container.read(authControllerProvider), isNull);
  });
}
