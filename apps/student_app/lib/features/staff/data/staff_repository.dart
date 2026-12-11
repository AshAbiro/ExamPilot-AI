import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../../exams/domain/exam.dart';
import '../domain/staff_models.dart';

/// Talks to `/api/v1/admin`. Every call needs a staff token issued on the
/// server with the admin command-line tool.
class StaffRepository {
  StaffRepository(this._api);

  static const int pageSize = 20;

  final ApiClient _api;

  Future<Result<StaffIdentity>> me(String token) async =>
      parseResult(await _api.getJson('/api/v1/admin/me', bearer: token), StaffIdentity.fromJson);

  Future<Result<PageResult<StaffQuestion>>> pendingQuestions(String token) async {
    final raw = await _api.getJson(
      '/api/v1/admin/questions',
      bearer: token,
      query: <String, Object?>{'status': 'pending_review', 'page_size': pageSize},
    );
    return parseResult(
      raw,
      (json) => PageResult<StaffQuestion>.fromJson(json, StaffQuestion.fromReader),
    );
  }

  Future<Result<Object?>> reviewQuestion(
    String token,
    String id, {
    required bool approve,
    String? notes,
  }) => _api.postJson(
    '/api/v1/admin/questions/${Uri.encodeComponent(id)}/review',
    bearer: token,
    body: <String, Object?>{'approve': approve, 'notes': ?notes},
    acceptStatus: const <int>{200},
  );

  Future<Result<StaffOverview>> overview(String token) async => parseResult(
    await _api.getJson('/api/v1/admin/analytics/overview', bearer: token),
    StaffOverview.fromJson,
  );

  Future<Result<PageResult<StaffLearner>>> learners(String token, {String? search}) async {
    final raw = await _api.getJson(
      '/api/v1/admin/learners',
      bearer: token,
      query: <String, Object?>{'page_size': pageSize, 'search': ?search},
    );
    return parseResult(
      raw,
      (json) => PageResult<StaffLearner>.fromJson(json, StaffLearner.fromReader),
    );
  }

  Future<Result<Object?>> setLearnerEnabled(
    String token,
    String id, {
    required bool enabled,
    required String reason,
  }) => _api.postJson(
    '/api/v1/admin/learners/${Uri.encodeComponent(id)}/${enabled ? 'enable' : 'disable'}',
    bearer: token,
    body: <String, Object?>{'reason': reason},
    acceptStatus: const <int>{200},
  );

  /// Submitted responses still waiting for feedback, oldest first.
  Future<Result<PageResult<StaffWritingItem>>> writingQueue(String token) async {
    final raw = await _api.getJson(
      '/api/v1/admin/writing/submissions',
      bearer: token,
      query: <String, Object?>{'awaiting_feedback': true, 'page_size': pageSize},
    );
    return parseResult(
      raw,
      (json) => PageResult<StaffWritingItem>.fromJson(json, StaffWritingItem.fromReader),
    );
  }

  Future<Result<Object?>> giveFeedback(
    String token,
    String id, {
    required String overall,
    required Map<String, String> comments,
    String? estimatedBand,
  }) => _api.postJson(
    '/api/v1/admin/writing/submissions/${Uri.encodeComponent(id)}/feedback',
    bearer: token,
    body: <String, Object?>{
      'overall': overall,
      'comments': comments,
      'estimated_band': ?estimatedBand,
    },
    acceptStatus: const <int>{201},
  );

  Future<Result<PageResult<StaffContentItem>>> pendingContent(
    String token,
    StaffContentKind kind,
  ) async {
    final raw = await _api.getJson(
      kind.path,
      bearer: token,
      query: <String, Object?>{'status': 'pending_review', 'page_size': pageSize},
    );
    final parse = switch (kind) {
      StaffContentKind.passage => StaffContentItem.passage,
      StaffContentKind.writingTask => StaffContentItem.writingTask,
    };
    return parseResult(raw, (json) => PageResult<StaffContentItem>.fromJson(json, parse));
  }

  Future<Result<Object?>> reviewContent(
    String token,
    StaffContentKind kind,
    String id, {
    required bool approve,
    String? notes,
  }) => _api.postJson(
    '${kind.path}/${Uri.encodeComponent(id)}/review',
    bearer: token,
    body: <String, Object?>{'approve': approve, 'notes': ?notes},
    acceptStatus: const <int>{200},
  );

  /// Creates original ExamPilot content; it starts in the review queue.
  Future<Result<Object?>> createContent(
    String token,
    StaffContentKind kind,
    Map<String, Object?> body,
  ) => _api.postJson(
    kind.path,
    bearer: token,
    body: <String, Object?>{...body, 'origin': 'original'},
    acceptStatus: const <int>{201},
  );
}
