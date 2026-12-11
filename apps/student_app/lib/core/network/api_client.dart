import 'dart:convert';

import 'package:dio/dio.dart';

import '../config/app_config.dart';
import '../errors/failures.dart';
import 'json_reader.dart';

/// Creates the HTTP client. Every status code is delivered to [ApiClient]
/// (no exceptions for 4xx/5xx) so error envelopes can be parsed uniformly.
Dio createDio(String baseUrl) {
  return Dio(
    BaseOptions(
      baseUrl: baseUrl,
      connectTimeout: AppConfig.connectTimeout,
      receiveTimeout: AppConfig.receiveTimeout,
      responseType: ResponseType.plain,
      headers: <String, Object>{'Accept': 'application/json'},
      validateStatus: (status) => status != null,
    ),
  );
}

/// Thin JSON client for the ExamPilot API. Returns [Result]s, never throws
/// for network or server problems.
class ApiClient {
  ApiClient(this._dio);

  final Dio _dio;

  String get baseUrl => _dio.options.baseUrl;

  Future<Result<Object?>> getJson(
    String path, {
    Map<String, Object?>? query,
    Set<int> acceptStatus = const <int>{200},
    String? bearer,
  }) {
    return send('GET', path, query: query, acceptStatus: acceptStatus, bearer: bearer);
  }

  Future<Result<Object?>> postJson(
    String path, {
    Object? body,
    Set<int> acceptStatus = const <int>{200, 201},
    String? bearer,
  }) {
    return send('POST', path, body: body, acceptStatus: acceptStatus, bearer: bearer);
  }

  Future<Result<Object?>> putJson(
    String path, {
    Object? body,
    Set<int> acceptStatus = const <int>{200},
    String? bearer,
  }) {
    return send('PUT', path, body: body, acceptStatus: acceptStatus, bearer: bearer);
  }

  /// Sends a request. A 204 response (or an accepted empty body when
  /// [allowEmpty] is set) succeeds with `null`.
  Future<Result<Object?>> send(
    String method,
    String path, {
    Map<String, Object?>? query,
    Object? body,
    Set<int> acceptStatus = const <int>{200},
    String? bearer,
    bool allowEmpty = false,
  }) async {
    final Response<String> response;
    try {
      response = await _dio.request<String>(
        path,
        queryParameters: query,
        data: body == null ? null : jsonEncode(body),
        options: Options(
          method: method,
          contentType: body == null ? null : Headers.jsonContentType,
          headers: <String, Object>{'Authorization': ?(bearer == null ? null : 'Bearer $bearer')},
        ),
      );
    } on DioException catch (error) {
      return Failure<Object?>(_fromDioException(error));
    }

    final status = response.statusCode ?? 0;
    final text = response.data ?? '';
    Object? decoded;
    var validJson = true;
    try {
      decoded = text.isEmpty ? null : jsonDecode(text);
    } on FormatException {
      validJson = false;
    }

    if (acceptStatus.contains(status)) {
      if (text.isEmpty && (status == 204 || allowEmpty)) {
        return const Success<Object?>(null);
      }
      if (!validJson || decoded == null) {
        return const Failure<Object?>(
          InvalidResponseFailure('The response body is not valid JSON'),
        );
      }
      return Success<Object?>(decoded);
    }
    return Failure<Object?>(
      _fromErrorResponse(
        status,
        validJson ? decoded : null,
        response.headers.value('x-request-id'),
      ),
    );
  }

  AppFailure _fromDioException(DioException error) {
    return switch (error.type) {
      DioExceptionType.connectionTimeout ||
      DioExceptionType.sendTimeout ||
      DioExceptionType.receiveTimeout ||
      DioExceptionType.transformTimeout => const TimeoutFailure(),
      // Everything else (connection refused, DNS failure, TLS problems and
      // any type added by future Dio versions) means the server could not
      // be reached. On Windows a closed port can also surface as a
      // connection timeout (handled above).
      _ => const NetworkFailure(),
    };
  }

  AppFailure _fromErrorResponse(int status, Object? body, String? headerRequestId) {
    var code = 'http_$status';
    var message = 'HTTP $status';
    var requestId = headerRequestId;
    try {
      final error = JsonReader.from(body, 'error response').optionalObject('error');
      if (error != null) {
        code = error.string('code');
        message = error.string('message');
        requestId = error.optionalString('request_id') ?? requestId;
      }
    } on FormatException {
      // Not an ExamPilot error envelope (e.g. a proxy page); keep the defaults.
    }
    if (status == 404) {
      return NotFoundFailure(message);
    }
    return ServerFailure(statusCode: status, code: code, message: message, requestId: requestId);
  }
}
