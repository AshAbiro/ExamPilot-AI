import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/json_reader.dart';
import '../../exams/domain/exam.dart';
import '../domain/attempt.dart';

/// Talks to `/api/v1/attempts`. Every call needs the learner's access token.
class AttemptRepository {
  AttemptRepository(this._api);

  static const int pageSize = 20;

  final ApiClient _api;

  Future<Result<AttemptDetail>> start(
    String token, {
    required String mode,
    required int questionCount,
    int? durationMinutes,
    String? questionType,
    String? subjectSlug,
    bool reviewOnly = false,
  }) async {
    final raw = await _api.postJson(
      '/api/v1/attempts',
      bearer: token,
      body: <String, Object?>{
        'mode': mode,
        'question_count': questionCount,
        'duration_minutes': ?durationMinutes,
        'question_type': ?questionType,
        'subject_slug': ?subjectSlug,
        if (reviewOnly) 'review_only': true,
      },
      acceptStatus: const <int>{201},
    );
    return parseResult(raw, AttemptDetail.fromJson);
  }

  Future<Result<PageResult<AttemptSummary>>> list(String token, {int page = 1}) async {
    final raw = await _api.getJson(
      '/api/v1/attempts',
      bearer: token,
      query: <String, Object?>{'page': page, 'page_size': pageSize},
    );
    return parseResult(
      raw,
      (json) => PageResult<AttemptSummary>.fromJson(json, AttemptSummary.fromReader),
    );
  }

  Future<Result<AttemptDetail>> get(String token, String id) async {
    final raw = await _api.getJson('/api/v1/attempts/${Uri.encodeComponent(id)}', bearer: token);
    return parseResult(raw, AttemptDetail.fromJson);
  }

  Future<Result<AttemptItem>> answer(
    String token,
    String id,
    int position,
    Object? response,
  ) async {
    final raw = await _api.putJson(
      '/api/v1/attempts/${Uri.encodeComponent(id)}/items/$position',
      bearer: token,
      body: <String, Object?>{'response': response},
    );
    return parseResult(
      raw,
      (json) => AttemptItem.fromReader(JsonReader.from(json, 'attempt item')),
    );
  }

  Future<Result<AttemptDetail>> submit(String token, String id) async {
    final raw = await _api.postJson(
      '/api/v1/attempts/${Uri.encodeComponent(id)}/submit',
      bearer: token,
      acceptStatus: const <int>{200},
    );
    return parseResult(raw, AttemptDetail.fromJson);
  }
}
