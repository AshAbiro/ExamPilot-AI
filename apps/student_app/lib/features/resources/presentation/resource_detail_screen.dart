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

class ResourceDetailScreen extends ConsumerWidget {
  const ResourceDetailScreen({required this.id, super.key});

  final String id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final detail = ref.watch(resourceDetailProvider(id));
    return Scaffold(
      appBar: AppBar(title: Text(l10n.resourceDetailTitle)),
      body: detail.when(
        loading: () => const LoadingView(),
        error: (error, stackTrace) =>
            FailureView(error: error, onRetry: () => ref.invalidate(resourceDetailProvider(id))),
        data: (value) => _ResourceBody(detail: value),
      ),
    );
  }
}

class _ResourceBody extends StatelessWidget {
  const _ResourceBody({required this.detail});

  final ResourceDetail detail;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final r = detail.summary;
    return PageBody(
      children: <Widget>[
        Text(r.title, style: theme.textTheme.headlineSmall),
        if (r.description != null) ...<Widget>[
          const SizedBox(height: AppSpacing.sm),
          Text(r.description!, style: theme.textTheme.bodyLarge),
        ],
        const SizedBox(height: AppSpacing.lg),
        Card(
          child: ListTile(
            leading: const Icon(Icons.account_balance_outlined),
            title: Text(r.sourceName),
            subtitle: Text('${l10n.resourcePublisher}: ${r.sourceOrganization}'),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => context.push(AppRoutes.sourceDetail(r.sourceSlug)),
          ),
        ),
        const SizedBox(height: AppSpacing.lg),
        LabelledValue(label: l10n.resourceLink, value: r.url, hint: l10n.resourceLinkHint),
        LabelledValue(label: l10n.resourceType, value: resourceTypeLabel(l10n, r.category)),
        LabelledValue(label: l10n.resourceLanguage, value: contentLanguageLabel(l10n, r.language)),
        if (r.publicationDate != null)
          LabelledValue(label: l10n.resourcePublished, value: r.publicationDate!),
        if (r.examCodes.isNotEmpty)
          LabelledValue(label: l10n.resourceExams, value: r.examCodes.join(', ')),
        if (detail.licenseName != null)
          LabelledValue(label: l10n.resourceLicence, value: detail.licenseName!),
        SectionHeader(l10n.resourceRights),
        LabelledValue(
          label: l10n.rightsCommercialUse,
          value: permissionLabel(l10n, r.commercialUseStatus),
        ),
        LabelledValue(
          label: l10n.rightsRedistribution,
          value: permissionLabel(l10n, r.redistributionStatus),
        ),
        LabelledValue(
          label: l10n.rightsAiTraining,
          value: permissionLabel(l10n, r.aiTrainingStatus),
        ),
        InfoBanner(text: l10n.resourceRightsNote),
      ],
    );
  }
}
