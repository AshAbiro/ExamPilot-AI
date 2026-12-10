import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../data/exam_repository.dart';
import '../domain/exam.dart';

final examRepositoryProvider = Provider<ExamRepository>(
  (ref) => ExamRepository(ref.watch(apiClientProvider)),
);

@immutable
class ExamListQuery {
  const ExamListQuery({this.search = '', this.category});

  final String search;
  final String? category;

  bool get isFiltered => search.isNotEmpty || category != null;

  @override
  bool operator ==(Object other) =>
      other is ExamListQuery && other.search == search && other.category == category;

  @override
  int get hashCode => Object.hash(search, category);
}

@immutable
class ExamListState {
  const ExamListState({
    required this.items,
    required this.page,
    required this.totalPages,
    required this.total,
    this.isLoadingMore = false,
    this.loadMoreFailure,
  });

  factory ExamListState.fromPage(PageResult<ExamSummary> page) => ExamListState(
    items: List<ExamSummary>.unmodifiable(page.items),
    page: page.page,
    totalPages: page.totalPages,
    total: page.total,
  );

  final List<ExamSummary> items;
  final int page;
  final int totalPages;
  final int total;
  final bool isLoadingMore;
  final AppFailure? loadMoreFailure;

  bool get hasMore => page < totalPages;

  ExamListState append(PageResult<ExamSummary> next) => ExamListState(
    items: List<ExamSummary>.unmodifiable(<ExamSummary>[...items, ...next.items]),
    page: next.page,
    totalPages: next.totalPages,
    total: next.total,
  );

  ExamListState loadingMore() => ExamListState(
    items: items,
    page: page,
    totalPages: totalPages,
    total: total,
    isLoadingMore: true,
  );

  ExamListState withLoadMoreFailure(AppFailure failure) => ExamListState(
    items: items,
    page: page,
    totalPages: totalPages,
    total: total,
    loadMoreFailure: failure,
  );
}

/// Paginated exam list for one search/filter combination.
class ExamListController extends AsyncNotifier<ExamListState> {
  ExamListController(this.query);

  final ExamListQuery query;

  @override
  Future<ExamListState> build() async {
    final repository = ref.watch(examRepositoryProvider);
    final result = await repository.listExams(
      page: 1,
      search: query.search,
      category: query.category,
    );
    return ExamListState.fromPage(result.unwrap());
  }

  Future<void> loadMore() async {
    final current = state.value;
    if (current == null || !current.hasMore || current.isLoadingMore) {
      return;
    }
    state = AsyncData<ExamListState>(current.loadingMore());
    final result = await ref
        .read(examRepositoryProvider)
        .listExams(page: current.page + 1, search: query.search, category: query.category);
    if (!ref.mounted) {
      return;
    }
    state = AsyncData<ExamListState>(switch (result) {
      Success<PageResult<ExamSummary>>(:final value) => current.append(value),
      Failure<PageResult<ExamSummary>>(:final failure) => current.withLoadMoreFailure(failure),
    });
  }
}

final examListControllerProvider = AsyncNotifierProvider.autoDispose
    .family<ExamListController, ExamListState, ExamListQuery>(ExamListController.new);

final examDetailProvider = FutureProvider.autoDispose.family<ExamDetail, String>((ref, slug) async {
  final result = await ref.watch(examRepositoryProvider).getExam(slug);
  return result.unwrap();
});
