import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../../exams/domain/exam.dart' show PageResult;
import '../data/resource_repository.dart';
import '../domain/resource.dart';

final resourceRepositoryProvider = Provider<ResourceRepository>(
  (ref) => ResourceRepository(ref.watch(apiClientProvider)),
);

/// Search text and one category filter; [scope] narrows resources to a source.
@immutable
class ListQuery {
  const ListQuery({this.search = '', this.category, this.scope});

  final String search;
  final String? category;
  final String? scope;

  bool get isFiltered => search.isNotEmpty || category != null;

  ListQuery copyWith({String? search, String? category, bool clearCategory = false}) => ListQuery(
    search: search ?? this.search,
    category: clearCategory ? null : (category ?? this.category),
    scope: scope,
  );

  @override
  bool operator ==(Object other) =>
      other is ListQuery &&
      other.search == search &&
      other.category == category &&
      other.scope == scope;

  @override
  int get hashCode => Object.hash(search, category, scope);
}

/// Items loaded so far plus paging and "load more" state.
@immutable
class PagedState<T> {
  const PagedState({
    required this.items,
    required this.page,
    required this.totalPages,
    required this.total,
    this.isLoadingMore = false,
    this.loadMoreFailure,
  });

  factory PagedState.fromPage(PageResult<T> page) => PagedState<T>(
    items: List<T>.unmodifiable(page.items),
    page: page.page,
    totalPages: page.totalPages,
    total: page.total,
  );

  final List<T> items;
  final int page;
  final int totalPages;
  final int total;
  final bool isLoadingMore;
  final AppFailure? loadMoreFailure;

  bool get hasMore => page < totalPages;

  PagedState<T> append(PageResult<T> next) => PagedState<T>(
    items: List<T>.unmodifiable(<T>[...items, ...next.items]),
    page: next.page,
    totalPages: next.totalPages,
    total: next.total,
  );

  PagedState<T> loadingMore() => PagedState<T>(
    items: items,
    page: page,
    totalPages: totalPages,
    total: total,
    isLoadingMore: true,
  );

  PagedState<T> failed(AppFailure failure) => PagedState<T>(
    items: items,
    page: page,
    totalPages: totalPages,
    total: total,
    loadMoreFailure: failure,
  );
}

abstract class _PagedController<T> extends AsyncNotifier<PagedState<T>> {
  _PagedController(this.query);

  final ListQuery query;

  Future<Result<PageResult<T>>> fetch(ResourceRepository repository, int page);

  @override
  Future<PagedState<T>> build() async {
    final result = await fetch(ref.watch(resourceRepositoryProvider), 1);
    return PagedState<T>.fromPage(result.unwrap());
  }

  Future<void> loadMore() async {
    final current = state.value;
    if (current == null || !current.hasMore || current.isLoadingMore) {
      return;
    }
    state = AsyncData<PagedState<T>>(current.loadingMore());
    final result = await fetch(ref.read(resourceRepositoryProvider), current.page + 1);
    if (!ref.mounted) {
      return;
    }
    state = AsyncData<PagedState<T>>(switch (result) {
      Success<PageResult<T>>(:final value) => current.append(value),
      Failure<PageResult<T>>(:final failure) => current.failed(failure),
    });
  }
}

class ResourceListController extends _PagedController<ResourceSummary> {
  ResourceListController(super.query);

  @override
  Future<Result<PageResult<ResourceSummary>>> fetch(ResourceRepository repository, int page) =>
      repository.listResources(
        page: page,
        search: query.search,
        category: query.category,
        source: query.scope,
      );
}

class SourceListController extends _PagedController<SourceSummary> {
  SourceListController(super.query);

  @override
  Future<Result<PageResult<SourceSummary>>> fetch(ResourceRepository repository, int page) =>
      repository.listSources(page: page, search: query.search, category: query.category);
}

final resourceListProvider = AsyncNotifierProvider.autoDispose
    .family<ResourceListController, PagedState<ResourceSummary>, ListQuery>(
      ResourceListController.new,
    );

final sourceListProvider = AsyncNotifierProvider.autoDispose
    .family<SourceListController, PagedState<SourceSummary>, ListQuery>(SourceListController.new);

final resourceDetailProvider = FutureProvider.autoDispose.family<ResourceDetail, String>((
  ref,
  id,
) async {
  final result = await ref.watch(resourceRepositoryProvider).getResource(id);
  return result.unwrap();
});

final sourceDetailProvider = FutureProvider.autoDispose.family<SourceDetail, String>((
  ref,
  slug,
) async {
  final result = await ref.watch(resourceRepositoryProvider).getSource(slug);
  return result.unwrap();
});
