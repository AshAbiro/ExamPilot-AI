import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../../exams/domain/exam.dart';
import '../domain/writing.dart';

/// Talks to `/api/v1/writing`. Every call needs the learner's access token.
class WritingRepository {
  WritingRepository(this._api);

  static const int pageSize = 20;

  final ApiClient _api;

  String _path(String id) => '/api/v1/writing/submissions/${Uri.encodeComponent(id)}';

  Future<Result<PageResult<WritingTask>>> tasks(String token) async {
    final raw = await _api.getJson(
      '/api/v1/writing/tasks',
      bearer: token,
      query: <String, Object?>{'page_size': pageSize},
    );
    return parseResult(
      raw,
      (json) => PageResult<WritingTask>.fromJson(json, WritingTask.fromReader),
    );
  }

  Future<Result<PageResult<WritingSubmission>>> submissions(String token) async {
    final raw = await _api.getJson(
      '/api/v1/writing/submissions',
      bearer: token,
      query: <String, Object?>{'page_size': pageSize},
    );
    return parseResult(
      raw,
      (json) => PageResult<WritingSubmission>.fromJson(json, WritingSubmission.fromReader),
    );
  }

  Future<Result<WritingSubmission>> start(String token, String taskId) async {
    final raw = await _api.postJson(
      '/api/v1/writing/submissions',
      bearer: token,
      body: <String, Object?>{'task_id': taskId},
      acceptStatus: const <int>{201},
    );
    return parseResult(raw, WritingSubmission.fromJson);
  }

  Future<Result<WritingSubmission>> get(String token, String id) async {
    return parseResult(await _api.getJson(_path(id), bearer: token), WritingSubmission.fromJson);
  }

  Future<Result<WritingSubmission>> save(String token, String id, String body) async {
    final raw = await _api.putJson(_path(id), bearer: token, body: <String, Object?>{'body': body});
    return parseResult(raw, WritingSubmission.fromJson);
  }

  Future<Result<WritingSubmission>> submit(String token, String id) async {
    final raw = await _api.postJson('${_path(id)}/submit', bearer: token);
    return parseResult(raw, WritingSubmission.fromJson);
  }

  Future<Result<void>> delete(String token, String id) async {
    final raw = await _api.send('DELETE', _path(id), bearer: token, acceptStatus: const <int>{204});
    return switch (raw) {
      Success<Object?>() => const Success<void>(null),
      Failure<Object?>(:final failure) => Failure<void>(failure),
    };
  }
}
