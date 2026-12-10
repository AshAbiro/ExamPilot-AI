import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../../exams/domain/exam.dart' show PageResult;
import '../domain/resource.dart';

/// Reads approved resources and the public source directory.
class ResourceRepository {
  ResourceRepository(this._api);

  static const int pageSize = 20;

  final ApiClient _api;

  Future<Result<PageResult<ResourceSummary>>> listResources({
    required int page,
    String? search,
    String? category,
    String? source,
  }) async {
    final query = <String, Object?>{
      'page': page,
      'page_size': pageSize,
      if (search != null && search.length >= 2) 'q': search,
      'category': ?category,
      'source': ?source,
    };
    final raw = await _api.getJson('/api/v1/resources', query: query);
    return parseResult(
      raw,
      (json) => PageResult<ResourceSummary>.fromJson(json, ResourceSummary.fromReader),
    );
  }

  Future<Result<ResourceDetail>> getResource(String id) async {
    final raw = await _api.getJson('/api/v1/resources/${Uri.encodeComponent(id)}');
    return parseResult(raw, ResourceDetail.fromJson);
  }

  Future<Result<PageResult<SourceSummary>>> listSources({
    required int page,
    String? search,
    String? category,
  }) async {
    final query = <String, Object?>{
      'page': page,
      'page_size': pageSize,
      if (search != null && search.length >= 2) 'q': search,
      'category': ?category,
    };
    final raw = await _api.getJson('/api/v1/sources', query: query);
    return parseResult(
      raw,
      (json) => PageResult<SourceSummary>.fromJson(json, SourceSummary.fromReader),
    );
  }

  Future<Result<SourceDetail>> getSource(String slug) async {
    final raw = await _api.getJson('/api/v1/sources/${Uri.encodeComponent(slug)}');
    return parseResult(raw, SourceDetail.fromJson);
  }
}
