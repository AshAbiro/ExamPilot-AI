import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../domain/tutor.dart';

/// Talks to `/api/v1/tutor`. Every call needs the learner's access token.
class TutorRepository {
  TutorRepository(this._api);

  /// The server's limit on the learner's question.
  static const int maxQuestionLength = 500;

  final ApiClient _api;

  Future<Result<TutorStatus>> status(String token) async =>
      parseResult(await _api.getJson('/api/v1/tutor/status', bearer: token), TutorStatus.fromJson);

  Future<Result<TutorAnswer>> explain(
    String token, {
    required String attemptId,
    required int position,
    String? question,
  }) async {
    final raw = await _api.postJson(
      '/api/v1/tutor/attempts/${Uri.encodeComponent(attemptId)}/items/$position/explain',
      bearer: token,
      body: <String, Object?>{'question': ?question},
      acceptStatus: const <int>{200},
    );
    return parseResult(raw, TutorAnswer.fromJson);
  }
}
