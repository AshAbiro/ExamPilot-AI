import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:student_app/core/network/api_client.dart';

/// A canned HTTP response, or a transport error, for [FakeHttpAdapter].
class FakeResponse {
  FakeResponse.json(this.status, Object? body, {this.headers = const <String, String>{}})
    : body = jsonEncode(body),
      error = null;

  const FakeResponse.raw(this.status, this.body, {this.headers = const <String, String>{}})
    : error = null;

  const FakeResponse.transportError(DioExceptionType this.error)
    : status = 0,
      body = '',
      headers = const <String, String>{};

  final int status;
  final String body;
  final Map<String, String> headers;
  final DioExceptionType? error;
}

typedef FakeHandler = FakeResponse Function(RequestOptions request);

/// Serves responses from a handler instead of the network. Tests never open
/// real sockets.
class FakeHttpAdapter implements HttpClientAdapter {
  FakeHttpAdapter(this.handler);

  final FakeHandler handler;
  final List<Uri> requests = <Uri>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options.uri);
    final response = handler(options);
    final error = response.error;
    if (error != null) {
      throw DioException(requestOptions: options, type: error);
    }
    return ResponseBody.fromString(
      response.body,
      response.status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>[Headers.jsonContentType],
        for (final entry in response.headers.entries) entry.key: <String>[entry.value],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

const String testBaseUrl = 'http://api.test.invalid';

Dio fakeDio(FakeHttpAdapter adapter) {
  return createDio(testBaseUrl)..httpClientAdapter = adapter;
}

FakeResponse errorEnvelope(int status, String code, String message, {String? requestId}) {
  return FakeResponse.json(status, <String, Object?>{
    'error': <String, Object?>{'code': code, 'message': message, 'request_id': requestId},
  });
}
