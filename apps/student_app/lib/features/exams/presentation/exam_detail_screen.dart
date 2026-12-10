import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../../shared/widgets/status_labels.dart';
import '../application/exam_providers.dart';
import '../domain/exam.dart';

class ExamDetailScreen extends ConsumerWidget {
  const ExamDetailScreen({required this.slug, super.key});

  final String slug;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = examDetailProvider(slug);
    final detail = ref.watch(provider);
    return Scaffold(
      appBar: AppBar(
        title: Text(detail.value?.summary.shortName ?? detail.value?.summary.name ?? ''),
      ),
      body: detail.when(
        loading: () => const LoadingView(),
        error: (error, stackTrace) =>
            FailureView(error: error, onRetry: () => ref.invalidate(provider)),
        data: (exam) => _ExamDetailBody(exam: exam),
      ),
    );
  }
}

class _ExamDetailBody extends StatelessWidget {
  const _ExamDetailBody({required this.exam});

  final ExamDetail exam;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final summary = exam.summary;
    final languageCode = Localizations.localeOf(context).languageCode;
    final version = exam.currentVersion;

    return PageBody(
      children: <Widget>[
        Text(summary.name, style: theme.textTheme.headlineSmall),
        const SizedBox(height: AppSpacing.sm),
        Wrap(
          spacing: AppSpacing.sm,
          runSpacing: AppSpacing.xs,
          children: <Widget>[
            StatusTag(label: categoryLabel(l10n, summary.category), icon: Icons.category_outlined),
            StatusTag.verification(context, summary.verificationStatus),
            StatusTag(
              label: availabilityLabel(l10n, summary.availabilityStatus),
              icon: Icons.schedule,
            ),
          ],
        ),
        if (summary.isDevelopmentSeed) ...<Widget>[
          const SizedBox(height: AppSpacing.lg),
          _Notice(text: l10n.examDevelopmentSeedNotice),
        ],
        if (exam.description != null) ...<Widget>[
          const SizedBox(height: AppSpacing.lg),
          Text(exam.description!, style: theme.textTheme.bodyLarge),
        ],
        const SizedBox(height: AppSpacing.lg),
        _LabelledValue(label: l10n.examProvider, value: summary.providerName),
        _LabelledValue(label: l10n.examOfficialWebsite, value: summary.officialWebsite),
        SectionHeader(l10n.examFormatTitle),
        if (version != null && version.sections.isNotEmpty) ...<Widget>[
          Text(l10n.examFormatVersion(version.versionLabel), style: theme.textTheme.bodySmall),
          const SizedBox(height: AppSpacing.sm),
          for (final section in version.sections) _SectionTile(section: section),
        ] else
          Text(l10n.examFormatUnavailable, style: theme.textTheme.bodyMedium),
        if (exam.subjects.isNotEmpty) ...<Widget>[
          SectionHeader(l10n.examSubjectsTitle),
          Wrap(
            spacing: AppSpacing.sm,
            runSpacing: AppSpacing.xs,
            children: <Widget>[
              for (final subject in exam.subjects)
                StatusTag(label: subject.displayName(languageCode), icon: Icons.menu_book_outlined),
            ],
          ),
        ],
        if (exam.verificationNotes != null) ...<Widget>[
          SectionHeader(l10n.examVerificationNotes),
          Text(exam.verificationNotes!, style: theme.textTheme.bodyMedium),
        ],
        if (exam.sourceReferences.isNotEmpty) ...<Widget>[
          SectionHeader(l10n.examSourcesTitle),
          for (final source in exam.sourceReferences)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.sm),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(source.title, style: theme.textTheme.bodyMedium),
                  SelectableText(source.url, style: theme.textTheme.bodySmall),
                  Text(
                    l10n.examSourceRetrieved(source.retrievedOn),
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
        ],
        const SizedBox(height: AppSpacing.xl),
        Text(
          l10n.disclaimerIndependent,
          style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
        ),
      ],
    );
  }
}

class _SectionTile extends StatelessWidget {
  const _SectionTile({required this.section});

  final ExamSection section;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final facts = <String>[
      if (section.durationMinutes != null)
        l10n.examSectionDuration(section.durationMinutes!)
      else if (section.durationNotes == null)
        l10n.examSectionDurationUnknown,
      if (section.questionCount != null) l10n.examSectionQuestions(section.questionCount!),
    ];
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(section.name, style: theme.textTheme.titleSmall),
              if (facts.isNotEmpty) ...<Widget>[
                const SizedBox(height: AppSpacing.xs),
                Text(facts.join(' · '), style: theme.textTheme.bodyMedium),
              ],
              if (section.durationNotes != null) ...<Widget>[
                const SizedBox(height: AppSpacing.xs),
                Text(
                  section.durationNotes!,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ),
              ],
              if (section.description != null) ...<Widget>[
                const SizedBox(height: AppSpacing.xs),
                Text(section.description!, style: theme.textTheme.bodySmall),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _LabelledValue extends StatelessWidget {
  const _LabelledValue({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(label, style: theme.textTheme.labelMedium),
          SelectableText(value, style: theme.textTheme.bodyMedium),
        ],
      ),
    );
  }
}

class _Notice extends StatelessWidget {
  const _Notice({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return DecoratedBox(
      decoration: BoxDecoration(color: scheme.tertiaryContainer, borderRadius: AppRadius.card),
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Icon(Icons.info_outline, color: scheme.onTertiaryContainer),
            const SizedBox(width: AppSpacing.sm),
            Expanded(
              child: Text(text, style: TextStyle(color: scheme.onTertiaryContainer)),
            ),
          ],
        ),
      ),
    );
  }
}
