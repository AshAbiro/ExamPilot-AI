import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../application/resource_providers.dart';
import '../domain/resource.dart';
import 'paged_list.dart';
import 'resource_labels.dart';

/// Directory of official and open sources (descriptive metadata only).
class SourcesScreen extends ConsumerStatefulWidget {
  const SourcesScreen({super.key});

  @override
  ConsumerState<SourcesScreen> createState() => _SourcesScreenState();
}

class _SourcesScreenState extends ConsumerState<SourcesScreen> {
  final TextEditingController _search = TextEditingController();
  ListQuery _query = const ListQuery();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final provider = sourceListProvider(_query);
    final list = ref.watch(provider);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.sourcesTitle), actions: const <Widget>[SettingsButton()]),
      body: Column(
        children: <Widget>[
          SearchAndFilters(
            controller: _search,
            hint: l10n.sourcesSearchHint,
            allLabel: l10n.sourcesFilterAll,
            filters: sourceCategoryFilters,
            labelFor: (value) => sourceCategoryLabel(l10n, value),
            selected: _query.category,
            onSubmitted: (value) => setState(() => _query = _query.copyWith(search: value.trim())),
            onSelected: (value) => setState(
              () => _query = value == null
                  ? _query.copyWith(clearCategory: true)
                  : _query.copyWith(category: value),
            ),
          ),
          Expanded(
            child: list.when(
              loading: () => const LoadingView(),
              error: (error, stackTrace) =>
                  FailureView(error: error, onRetry: () => ref.invalidate(provider)),
              data: (state) {
                if (state.items.isEmpty) {
                  return _query.isFiltered
                      ? MessageView(
                          icon: Icons.search_off,
                          title: l10n.sourcesNoMatchTitle,
                          body: l10n.sourcesNoMatchBody,
                        )
                      : MessageView(
                          icon: Icons.inbox_outlined,
                          title: l10n.sourcesEmptyTitle,
                          body: l10n.sourcesEmptyBody,
                        );
                }
                return RefreshIndicator(
                  onRefresh: () async {
                    ref.invalidate(provider);
                    try {
                      await ref.read(provider.future);
                    } on Object {
                      // Rendered from the provider's AsyncError.
                    }
                  },
                  child: PagedList<SourceSummary>(
                    state: state,
                    header: InfoBanner(text: l10n.sourcesUnverifiedNote),
                    countLabel: l10n.sourcesCount,
                    onLoadMore: () => ref.read(provider.notifier).loadMore(),
                    itemBuilder: (context, item) => _SourceCard(source: item),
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

class _SourceCard extends StatelessWidget {
  const _SourceCard({required this.source});

  final SourceSummary source;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => context.push(AppRoutes.sourceDetail(source.slug)),
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(source.name, style: theme.textTheme.titleMedium),
              const SizedBox(height: AppSpacing.xs),
              Text(
                '${source.organization} · ${sourceCategoryLabel(l10n, source.category)}',
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: AppSpacing.md),
              sourceReviewTag(context, source.reviewStatus),
            ],
          ),
        ),
      ),
    );
  }
}
