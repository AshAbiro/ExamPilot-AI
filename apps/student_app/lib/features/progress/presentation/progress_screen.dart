import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../account/application/auth_controller.dart';
import '../../practice/presentation/attempt_labels.dart';
import '../../practice/presentation/start_attempt.dart';
import '../application/progress_providers.dart';
import '../domain/progress.dart';
import '../domain/study_plan.dart';

/// Real results from submitted attempts only. Nothing is shown until there
/// is something to measure: no placeholder scores.
class ProgressScreen extends ConsumerWidget {
  const ProgressScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final signedIn = ref.watch(authControllerProvider) != null;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.progressTitle), actions: const <Widget>[SettingsButton()]),
      body: !signedIn
          ? MessageView(
              icon: Icons.insights_outlined,
              title: l10n.progressEmptyTitle,
              body: l10n.progressSignInBody,
              action: FilledButton(
                onPressed: () => context.push(AppRoutes.signIn),
                child: Text(l10n.signInAction),
              ),
            )
          : ref
                .watch(progressProvider)
                .when(
                  loading: () => const LoadingView(),
                  error: (error, stackTrace) =>
                      FailureView(error: error, onRetry: () => ref.invalidate(progressProvider)),
                  data: (progress) => progress.submittedAttempts == 0
                      ? PageBody(
                          children: <Widget>[
                            const _PlanSection(),
                            SectionHeader(l10n.progressEmptyTitle),
                            Text(l10n.progressEmptyBody),
                          ],
                        )
                      : _ProgressBody(progress: progress),
                ),
    );
  }
}

class _ProgressBody extends StatelessWidget {
  const _ProgressBody({required this.progress});

  final Progress progress;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final accuracy = progress.accuracyPercent;
    return PageBody(
      children: <Widget>[
        const _PlanSection(),
        SectionHeader(l10n.progressTitle),
        if (accuracy != null)
          Text(l10n.progressAccuracy(accuracy), style: theme.textTheme.headlineSmall),
        Text(l10n.progressSubmittedAttempts(progress.submittedAttempts)),
        Text(l10n.progressAnsweredQuestions(progress.answeredQuestions)),
        Text(l10n.attemptScoreNotice, style: theme.textTheme.bodySmall),
        if (progress.byQuestionType.isNotEmpty) ...<Widget>[
          SectionHeader(l10n.progressByType),
          for (final row in progress.byQuestionType)
            _RowTile(title: questionTypeLabel(l10n, row.key), row: row),
        ],
        if (progress.bySubject.isNotEmpty) ...<Widget>[
          SectionHeader(l10n.progressBySubject),
          for (final row in progress.bySubject) _RowTile(title: row.label ?? row.key, row: row),
        ],
        if (progress.recent.isNotEmpty) ...<Widget>[
          SectionHeader(l10n.progressRecent),
          for (final result in progress.recent)
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(attemptModeLabel(l10n, result.mode)),
              trailing: result.scorePercent == null
                  ? null
                  : Text(l10n.progressPercent(result.scorePercent!)),
              onTap: () => context.push(AppRoutes.attempt(result.id)),
            ),
        ],
      ],
    );
  }
}

class _RowTile extends StatelessWidget {
  const _RowTile({required this.title, required this.row});

  final String title;
  final AccuracyRow row;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final percent = row.accuracyPercent;
    return ListTile(
      contentPadding: EdgeInsets.zero,
      title: Text(title),
      subtitle: Text(l10n.examSectionQuestions(row.questions)),
      trailing: percent == null ? null : Text(l10n.progressPercent(percent)),
    );
  }
}

/// Next steps from the server's study plan: mistake review, weak areas, or a
/// diagnostic for a new learner. Each one starts a real attempt.
class _PlanSection extends ConsumerWidget {
  const _PlanSection();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return ref
        .watch(studyPlanProvider)
        .when(
          loading: () => const Padding(
            padding: EdgeInsets.symmetric(vertical: AppSpacing.lg),
            child: LinearProgressIndicator(),
          ),
          error: (error, stackTrace) => ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(describeFailure(context, error).title),
            trailing: TextButton(
              onPressed: () => ref.invalidate(studyPlanProvider),
              child: Text(l10n.retry),
            ),
          ),
          data: (plan) => _PlanView(plan: plan),
        );
  }
}

class _PlanView extends ConsumerWidget {
  const _PlanView({required this.plan});

  final StudyPlan plan;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final daysToExam = plan.daysToExam;
    final nextReview = plan.nextReviewAt;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Semantics(header: true, child: Text(l10n.planTitle, style: theme.textTheme.titleMedium)),
        const SizedBox(height: AppSpacing.sm),
        Text(l10n.planStreak(plan.streakDays)),
        Text(l10n.planAnsweredToday(plan.answeredToday)),
        if (daysToExam != null && daysToExam >= 0) Text(l10n.planDaysToExam(daysToExam)),
        if (plan.reviewDue == 0 && nextReview != null)
          Text(l10n.planNextReview(MaterialLocalizations.of(context).formatMediumDate(nextReview))),
        for (final recommendation in plan.recommendations)
          if (_describe(context, recommendation) case (final title, final body))
            Card(
              margin: const EdgeInsets.only(top: AppSpacing.sm),
              child: ListTile(
                title: Text(title),
                subtitle: Text(body),
                trailing: FilledButton.tonal(
                  onPressed: () => _start(context, ref, recommendation),
                  child: Text(l10n.planStartAction),
                ),
              ),
            ),
        const SizedBox(height: AppSpacing.sm),
        Text(l10n.planBasis, style: theme.textTheme.bodySmall),
      ],
    );
  }

  (String, String)? _describe(BuildContext context, PlanRecommendation r) {
    final l10n = context.l10n;
    final percent = r.accuracyPercent ?? '';
    final questions = r.questions ?? 0;
    return switch (r.kind) {
      'review' => (l10n.planReviewTitle, l10n.planReviewBody(r.questionCount)),
      'weak_question_type' => (
        l10n.planWeakTitle(questionTypeLabel(l10n, r.key ?? '')),
        l10n.planWeakBody(percent, questions),
      ),
      'weak_subject' => (
        l10n.planWeakTitle(r.label ?? r.key ?? ''),
        l10n.planWeakBody(percent, questions),
      ),
      'diagnostic' => (l10n.planDiagnosticTitle, l10n.planDiagnosticBody(r.questionCount)),
      _ => null, // a kind this version of the app does not know yet
    };
  }

  Future<void> _start(BuildContext context, WidgetRef ref, PlanRecommendation r) async {
    await startAndOpenAttempt(
      context,
      ref,
      mode: r.kind == 'diagnostic' ? 'diagnostic' : 'practice',
      questionCount: r.questionCount,
      reviewOnly: r.kind == 'review',
      questionType: r.kind == 'weak_question_type' ? r.key : null,
      subjectSlug: r.kind == 'weak_subject' ? r.key : null,
    );
    if (context.mounted) {
      ref
        ..invalidate(studyPlanProvider)
        ..invalidate(progressProvider);
    }
  }
}
