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

/// Resources a reviewer approved for public display. [sourceSlug] narrows the
/// list to one source (opened from a source's page).
class ResourcesScreen extends ConsumerStatefulWidget {
  const ResourcesScreen({this.sourceSlug, super.key});

  final String? sourceSlug;

  @override
  ConsumerState<ResourcesScreen> createState() => _ResourcesScreenState();
}

class _ResourcesScreenState extends ConsumerState<ResourcesScreen> {
  final TextEditingController _search = TextEditingController();
  late ListQuery _query = ListQuery(scope: widget.sourceSlug);

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final provider = resourceListProvider(_query);
    final list = ref.watch(provider);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.resourcesTitle), actions: const <Widget>[SettingsButton()]),
      body: Column(
        children: <Widget>[
          SearchAndFilters(
            controller: _search,
            hint: l10n.resourcesSearchHint,
            allLabel: l10n.resourcesFilterAll,
            filters: resourceTypeFilters,
            labelFor: (value) => resourceTypeLabel(l10n, value),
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
                          title: l10n.resourcesNoMatchTitle,
                          body: l10n.resourcesNoMatchBody,
                        )
                      : MessageView(
                          icon: Icons.library_books_outlined,
                          title: l10n.resourcesEmptyTitle,
                          body: l10n.resourcesEmptyBody,
                          action: FilledButton.tonalIcon(
                            onPressed: () => context.push(AppRoutes.sources),
                            icon: const Icon(Icons.account_balance_outlined),
                            label: Text(l10n.resourcesOpenSources),
                          ),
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
                  child: PagedList<ResourceSummary>(
                    state: state,
                    countLabel: l10n.resourcesCount,
                    onLoadMore: () => ref.read(provider.notifier).loadMore(),
                    itemBuilder: (context, item) => _ResourceCard(resource: item),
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

class _ResourceCard extends StatelessWidget {
  const _ResourceCard({required this.resource});

  final ResourceSummary resource;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => context.push(AppRoutes.resourceDetail(resource.id)),
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(resource.title, style: theme.textTheme.titleMedium),
              const SizedBox(height: AppSpacing.xs),
              Text(
                '${resource.sourceOrganization} · ${resourceTypeLabel(l10n, resource.category)}',
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              if (resource.description != null) ...<Widget>[
                const SizedBox(height: AppSpacing.sm),
                Text(
                  resource.description!,
                  maxLines: 3,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodySmall,
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
