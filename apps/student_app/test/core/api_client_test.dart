import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:student_app/core/errors/failures.dart';
import 'package:student_app/core/network/api_client.dart';

import '../support/fake_http.dart';

ApiClient clientFor(FakeHandler handler) => ApiClient(fakeDio(FakeHttpAdapter(handler)));

void main() {
  test('returns decoded JSON for 200 and sends query parameters', () async {
    final adapter = FakeHttpAdapter(
      (request) => FakeResponse.json(200, <String, Object?>{'ok': true}),
    );
    final client = ApiClient(fakeDio(adapter));

    final result = await client.getJson('/api/v1/exams', query: <String, Object?>{'page': 2});

    expect(result, isA<Success<Object?>>());
    expect((result as Success<Object?>).value, <String, Object?>{'ok': true});
    expect(adapter.requests.single.path, '/api/v1/exams');
    expect(adapter.requests.single.queryParameters['page'], '2');
  });

  test('maps a 404 error envelope to NotFoundFailure with the server message', () async {
    final client = clientFor((request) => errorEnvelope(404, 'not_found', 'Exam not found'));

    final result = await client.getJson('/api/v1/exams/missing');

    final failure = (result as Failure<Object?>).failure;
    expect(failure, isA<NotFoundFailure>());
    expect((failure as NotFoundFailure).message, 'Exam not found');
  });

  test('maps a 500 error envelope to ServerFailure with code and request id', () async {
    final client = clientFor(
      (request) =>
          errorEnvelope(500, 'internal_error', 'Unexpected error', requestId: 'req-12345678'),
    );

    final failure = ((await client.getJson('/x')) as Failure<Object?>).failure as ServerFailure;

    expect(failure.statusCode, 500);
    expect(failure.code, 'internal_error');
    expect(failure.requestId, 'req-12345678');
  });

  test('non-envelope error bodies fall back to the HTTP status', () async {
    final client = clientFor(
      (request) => const FakeResponse.raw(
        502,
        '<html>Bad gateway</html>',
        headers: <String, String>{'x-request-id': 'proxy-request-1'},
      ),
    );

    final failure = ((await client.getJson('/x')) as Failure<Object?>).failure as ServerFailure;

    expect(failure.code, 'http_502');
    expect(failure.requestId, 'proxy-request-1');
  });

  test('invalid JSON on success is an InvalidResponseFailure', () async {
    final client = clientFor((request) => const FakeResponse.raw(200, 'not json'));

    final failure = ((await client.getJson('/x')) as Failure<Object?>).failure;

    expect(failure, isA<InvalidResponseFailure>());
  });

  test('accepted non-200 statuses are returned as data', () async {
    final client = clientFor(
      (request) => FakeResponse.json(503, <String, Object?>{'status': 'not_ready'}),
    );

    final result = await client.getJson('/ready', acceptStatus: const <int>{200, 503});

    expect(result, isA<Success<Object?>>());
  });

  test('connection errors become NetworkFailure', () async {
    final client = clientFor(
      (request) => const FakeResponse.transportError(DioExceptionType.connectionError),
    );

    final failure = ((await client.getJson('/x')) as Failure<Object?>).failure;

    expect(failure, isA<NetworkFailure>());
  });

  test('timeouts become TimeoutFailure', () async {
    for (final type in <DioExceptionType>[
      DioExceptionType.connectionTimeout,
      DioExceptionType.receiveTimeout,
    ]) {
      final client = clientFor((request) => FakeResponse.transportError(type));

      final failure = ((await client.getJson('/x')) as Failure<Object?>).failure;

      expect(failure, isA<TimeoutFailure>(), reason: type.name);
    }
  });
}
