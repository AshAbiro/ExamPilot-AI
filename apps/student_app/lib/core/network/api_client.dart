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
  }) async {
    final Response<String> response;
    try {
      response = await _dio.get<String>(path, queryParameters: query);
    } on DioException catch (error) {
      return Failure<Object?>(_fromDioException(error));
    }

    final status = response.statusCode ?? 0;
    final body = response.data ?? '';
    Object? decoded;
    var validJson = true;
    try {
      decoded = body.isEmpty ? null : jsonDecode(body);
    } on FormatException {
      validJson = false;
    }

    if (acceptStatus.contains(status)) {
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
