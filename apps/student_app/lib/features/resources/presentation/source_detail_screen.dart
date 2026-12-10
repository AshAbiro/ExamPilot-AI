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

class SourceDetailScreen extends ConsumerWidget {
  const SourceDetailScreen({required this.slug, super.key});

  final String slug;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final detail = ref.watch(sourceDetailProvider(slug));
    return Scaffold(
      appBar: AppBar(title: Text(l10n.sourceDetailTitle)),
      body: detail.when(
        loading: () => const LoadingView(),
        error: (error, stackTrace) =>
            FailureView(error: error, onRetry: () => ref.invalidate(sourceDetailProvider(slug))),
        data: (value) => _SourceBody(detail: value),
      ),
    );
  }
}

class _SourceBody extends StatelessWidget {
  const _SourceBody({required this.detail});

  final SourceDetail detail;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final s = detail.summary;
    return PageBody(
      children: <Widget>[
        Text(s.name, style: theme.textTheme.headlineSmall),
        const SizedBox(height: AppSpacing.sm),
        Align(alignment: Alignment.centerLeft, child: sourceReviewTag(context, s.reviewStatus)),
        if (detail.description != null) ...<Widget>[
          const SizedBox(height: AppSpacing.md),
          Text(detail.description!, style: theme.textTheme.bodyLarge),
        ],
        const SizedBox(height: AppSpacing.lg),
        LabelledValue(label: l10n.sourceOrganization, value: s.organization),
        LabelledValue(label: l10n.sourceWebsite, value: s.baseUrl),
        LabelledValue(label: l10n.sourceAuthority, value: authorityLabel(l10n, s.authorityLevel)),
        LabelledValue(
          label: l10n.sourceLinkStatus,
          value: linkStatusLabel(l10n, s.linkCheckStatus),
        ),
        if (s.country != null) LabelledValue(label: l10n.sourceCountry, value: s.country!),
        if (s.languages.isNotEmpty)
          LabelledValue(
            label: l10n.sourceLanguages,
            value: s.languages.map((code) => contentLanguageLabel(l10n, code)).join(', '),
          ),
        if (detail.termsUrl != null)
          LabelledValue(label: l10n.sourceTerms, value: detail.termsUrl!),
        if (detail.licensingUrl != null || detail.licensingNotes != null)
          LabelledValue(
            label: l10n.sourceLicensing,
            value: <String>[?detail.licensingNotes, ?detail.licensingUrl].join('\n'),
          ),
        const SizedBox(height: AppSpacing.md),
        Text(
          l10n.sourceApprovedResources(detail.publicResourceCount),
          style: theme.textTheme.bodyMedium,
        ),
        if (detail.publicResourceCount > 0) ...<Widget>[
          const SizedBox(height: AppSpacing.sm),
          Align(
            alignment: Alignment.centerLeft,
            child: FilledButton.tonalIcon(
              onPressed: () => context.push(AppRoutes.sourceResources(s.slug)),
              icon: const Icon(Icons.library_books_outlined),
              label: Text(l10n.sourceShowResources),
            ),
          ),
        ],
        const SizedBox(height: AppSpacing.lg),
        InfoBanner(text: l10n.sourcesUnverifiedNote),
      ],
    );
  }
}
