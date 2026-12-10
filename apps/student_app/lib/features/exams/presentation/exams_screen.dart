import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../../shared/widgets/status_labels.dart';
import '../application/exam_providers.dart';
import '../domain/exam.dart';

class ExamsScreen extends ConsumerStatefulWidget {
  const ExamsScreen({super.key});

  @override
  ConsumerState<ExamsScreen> createState() => _ExamsScreenState();
}

class _ExamsScreenState extends ConsumerState<ExamsScreen> {
  final TextEditingController _search = TextEditingController();
  ExamListQuery _query = const ExamListQuery();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  void _submitSearch(String value) {
    setState(() => _query = ExamListQuery(search: value.trim(), category: _query.category));
  }

  void _clearSearch() {
    _search.clear();
    _submitSearch('');
  }

  void _selectCategory(String? category) {
    setState(() => _query = ExamListQuery(search: _query.search, category: category));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final provider = examListControllerProvider(_query);
    final examList = ref.watch(provider);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.examsTitle), actions: const <Widget>[SettingsButton()]),
      body: Column(
        children: <Widget>[
          _Filters(
            controller: _search,
            selectedCategory: _query.category,
            onSubmitted: _submitSearch,
            onClear: _clearSearch,
            onCategorySelected: _selectCategory,
          ),
          Expanded(
            child: examList.when(
              loading: () => const LoadingView(),
              error: (error, stackTrace) =>
                  FailureView(error: error, onRetry: () => ref.invalidate(provider)),
              data: (state) {
                if (state.items.isEmpty) {
                  return _query.isFiltered
                      ? MessageView(
                          icon: Icons.search_off,
                          title: l10n.examsNoMatchTitle,
                          body: l10n.examsNoMatchBody,
                        )
                      : MessageView(
                          icon: Icons.inbox_outlined,
                          title: l10n.examsEmptyTitle,
                          body: l10n.examsEmptyBody,
                          action: FilledButton.tonalIcon(
                            onPressed: () => ref.invalidate(provider),
                            icon: const Icon(Icons.refresh),
                            label: Text(l10n.retry),
                          ),
                        );
                }
                return RefreshIndicator(
                  onRefresh: () async {
                    ref.invalidate(provider);
                    try {
                      await ref.read(provider.future);
                    } on Object {
                      // The failure is rendered from the provider's AsyncError.
                    }
                  },
                  child: _ExamList(
                    state: state,
                    onLoadMore: () => ref.read(provider.notifier).loadMore(),
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _Filters extends StatelessWidget {
  const _Filters({
    required this.controller,
    required this.selectedCategory,
    required this.onSubmitted,
    required this.onClear,
    required this.onCategorySelected,
  });

  final TextEditingController controller;
  final String? selectedCategory;
  final ValueChanged<String> onSubmitted;
  final VoidCallback onClear;
  final ValueChanged<String?> onCategorySelected;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: AppBreakpoints.maxContentWidth),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            AppSpacing.sm,
            AppSpacing.lg,
            AppSpacing.sm,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              TextField(
                controller: controller,
                textInputAction: TextInputAction.search,
                maxLength: 100,
                onSubmitted: onSubmitted,
                decoration: InputDecoration(
                  hintText: l10n.examsSearchHint,
                  prefixIcon: const Icon(Icons.search),
                  counterText: '',
                  suffixIcon: ListenableBuilder(
                    listenable: controller,
                    builder: (context, _) => controller.text.isEmpty
                        ? const SizedBox.shrink()
                        : IconButton(
                            tooltip: l10n.examsSearchClear,
                            icon: const Icon(Icons.clear),
                            onPressed: onClear,
                          ),
                  ),
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
              Wrap(
                spacing: AppSpacing.sm,
                runSpacing: AppSpacing.xs,
                children: <Widget>[
                  ChoiceChip(
                    label: Text(l10n.examsFilterAll),
                    selected: selectedCategory == null,
                    onSelected: (_) => onCategorySelected(null),
                  ),
                  for (final category in examCategoryFilters)
                    ChoiceChip(
                      label: Text(categoryLabel(l10n, category)),
                      selected: selectedCategory == category,
                      onSelected: (_) => onCategorySelected(category),
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ExamList extends StatelessWidget {
  const _ExamList({required this.state, required this.onLoadMore});

  final ExamListState state;
  final VoidCallback onLoadMore;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    // One extra row for the footer (count, load more, load-more errors).
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: AppBreakpoints.maxContentWidth),
        child: ListView.separated(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(AppSpacing.lg),
          itemCount: state.items.length + 1,
          separatorBuilder: (context, index) => const SizedBox(height: AppSpacing.md),
          itemBuilder: (context, index) {
            if (index < state.items.length) {
              return _ExamCard(exam: state.items[index]);
            }
            return Column(
              children: <Widget>[
                Text(
                  state.hasMore
                      ? l10n.examsShowingOf(state.items.length, state.total)
                      : l10n.examsCount(state.total),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                if (state.loadMoreFailure != null) ...<Widget>[
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    describeFailure(context, state.loadMoreFailure!).title,
                    style: TextStyle(color: Theme.of(context).colorScheme.error),
                  ),
                ],
                if (state.hasMore) ...<Widget>[
                  const SizedBox(height: AppSpacing.sm),
                  if (state.isLoadingMore)
                    const CircularProgressIndicator()
                  else
                    OutlinedButton(
                      onPressed: onLoadMore,
                      child: Text(state.loadMoreFailure == null ? l10n.examsLoadMore : l10n.retry),
                    ),
                ],
              ],
            );
          },
        ),
      ),
    );
  }
}

class _ExamCard extends StatelessWidget {
  const _ExamCard({required this.exam});

  final ExamSummary exam;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => context.go(AppRoutes.examDetail(exam.slug)),
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(exam.name, style: theme.textTheme.titleMedium),
              const SizedBox(height: AppSpacing.xs),
              Text(
                '${exam.providerName} · ${categoryLabel(l10n, exam.category)}',
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: AppSpacing.md),
              Wrap(
                spacing: AppSpacing.sm,
                runSpacing: AppSpacing.xs,
                children: <Widget>[
                  StatusTag.verification(context, exam.verificationStatus),
                  StatusTag(
                    label: availabilityLabel(l10n, exam.availabilityStatus),
                    icon: Icons.schedule,
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
