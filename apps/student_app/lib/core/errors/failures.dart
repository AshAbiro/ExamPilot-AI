/// Typed failures shown to users. The network layer returns them as values
/// ([Result]); providers rethrow them so Riverpod exposes them as
/// `AsyncError`, and every screen maps them to a localized message.
sealed class AppFailure implements Exception {
  const AppFailure();
}

/// The server could not be reached (offline, wrong address, connection refused).
final class NetworkFailure extends AppFailure {
  const NetworkFailure();
}

/// The server did not answer in time.
final class TimeoutFailure extends AppFailure {
  const TimeoutFailure();
}

final class NotFoundFailure extends AppFailure {
  const NotFoundFailure(this.message);

  final String message;
}

/// The server answered with an error envelope (`{"error": {...}}`).
final class ServerFailure extends AppFailure {
  const ServerFailure({
    required this.statusCode,
    required this.code,
    required this.message,
    this.requestId,
  });

  final int statusCode;
  final String code;
  final String message;
  final String? requestId;
}

/// The response could not be understood (malformed JSON or unexpected shape).
final class InvalidResponseFailure extends AppFailure {
  const InvalidResponseFailure(this.detail);

  final String detail;
}

/// Either a value or a failure.
sealed class Result<T> {
  const Result();
}

final class Success<T> extends Result<T> {
  const Success(this.value);

  final T value;
}

final class Failure<T> extends Result<T> {
  const Failure(this.failure);

  final AppFailure failure;
}

extension ResultUnwrap<T> on Result<T> {
  /// Returns the value or throws the [AppFailure].
  T unwrap() {
    return switch (this) {
      Success<T>(:final value) => value,
      Failure<T>(:final failure) => throw failure,
    };
  }
}

/// Converts a raw JSON result into a typed one. Parsing errors become
/// [InvalidResponseFailure] instead of crashing the UI.
Result<R> parseResult<R>(Result<Object?> raw, R Function(Object? json) parse) {
  switch (raw) {
    case Success<Object?>(:final value):
      try {
        return Success<R>(parse(value));
      } on FormatException catch (error) {
        return Failure<R>(InvalidResponseFailure(error.message));
      }
    case Failure<Object?>(:final failure):
      return Failure<R>(failure);
  }
}
