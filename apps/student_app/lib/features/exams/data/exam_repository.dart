import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../domain/exam.dart';

/// Reads the examination registry from `/api/v1/exams`.
class ExamRepository {
  ExamRepository(this._api);

  static const int pageSize = 20;

  final ApiClient _api;

  Future<Result<PageResult<ExamSummary>>> listExams({
    required int page,
    String? search,
    String? category,
  }) async {
    final query = <String, Object?>{
      'page': page,
      'page_size': pageSize,
      if (search != null && search.isNotEmpty) 'q': search,
      'category': ?category,
    };
    final raw = await _api.getJson('/api/v1/exams', query: query);
    return parseResult(
      raw,
      (json) => PageResult<ExamSummary>.fromJson(json, ExamSummary.fromReader),
    );
  }

  Future<Result<ExamDetail>> getExam(String slug) async {
    final raw = await _api.getJson('/api/v1/exams/${Uri.encodeComponent(slug)}');
    return parseResult(raw, ExamDetail.fromJson);
  }
}
