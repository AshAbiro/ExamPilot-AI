import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/state_views.dart';
import '../application/resource_providers.dart';

/// Search field plus single-choice filter chips, width-limited.
class SearchAndFilters extends StatelessWidget {
  const SearchAndFilters({
    required this.controller,
    required this.hint,
    required this.allLabel,
    required this.filters,
    required this.labelFor,
    required this.selected,
    required this.onSubmitted,
    required this.onSelected,
    super.key,
  });

  final TextEditingController controller;
  final String hint;
  final String allLabel;
  final List<String> filters;
  final String Function(String value) labelFor;
  final String? selected;
  final ValueChanged<String> onSubmitted;
  final ValueChanged<String?> onSelected;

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
                  hintText: hint,
                  prefixIcon: const Icon(Icons.search),
                  counterText: '',
                  suffixIcon: ListenableBuilder(
                    listenable: controller,
                    builder: (context, _) => controller.text.isEmpty
                        ? const SizedBox.shrink()
                        : IconButton(
                            tooltip: l10n.examsSearchClear,
                            icon: const Icon(Icons.clear),
                            onPressed: () {
                              controller.clear();
                              onSubmitted('');
                            },
                          ),
                  ),
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: <Widget>[
                    ChoiceChip(
                      label: Text(allLabel),
                      selected: selected == null,
                      onSelected: (_) => onSelected(null),
                    ),
                    for (final value in filters) ...<Widget>[
                      const SizedBox(width: AppSpacing.sm),
                      ChoiceChip(
                        label: Text(labelFor(value)),
                        selected: selected == value,
                        onSelected: (_) => onSelected(value),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// List of loaded items with a footer for the count and "load more".
class PagedList<T> extends StatelessWidget {
  const PagedList({
    required this.state,
    required this.itemBuilder,
    required this.countLabel,
    required this.onLoadMore,
    this.header,
    super.key,
  });

  final PagedState<T> state;
  final Widget Function(BuildContext context, T item) itemBuilder;
  final String Function(int total) countLabel;
  final VoidCallback onLoadMore;
  final Widget? header;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final offset = header == null ? 0 : 1;
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: AppBreakpoints.maxContentWidth),
        child: ListView.separated(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(AppSpacing.lg),
          itemCount: state.items.length + 1 + offset,
          separatorBuilder: (context, index) => const SizedBox(height: AppSpacing.md),
          itemBuilder: (context, index) {
            if (header != null && index == 0) {
              return header!;
            }
            final position = index - offset;
            if (position < state.items.length) {
              return itemBuilder(context, state.items[position]);
            }
            return Column(
              children: <Widget>[
                Text(
                  state.hasMore
                      ? l10n.examsShowingOf(state.items.length, state.total)
                      : countLabel(state.total),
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

/// Informational banner (not interactive).
class InfoBanner extends StatelessWidget {
  const InfoBanner({required this.text, super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return DecoratedBox(
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerLow,
        borderRadius: AppRadius.card,
      ),
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Icon(Icons.info_outline, color: theme.colorScheme.onSurfaceVariant),
            const SizedBox(width: AppSpacing.md),
            Expanded(
              child: Text(
                text,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Label above a selectable value (URLs are selectable, never auto-opened).
class LabelledValue extends StatelessWidget {
  const LabelledValue({required this.label, required this.value, this.hint, super.key});

  final String label;
  final String value;
  final String? hint;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(label, style: theme.textTheme.labelMedium),
          SelectableText(value, style: theme.textTheme.bodyMedium),
          if (hint != null)
            Text(
              hint!,
              style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
        ],
      ),
    );
  }
}
