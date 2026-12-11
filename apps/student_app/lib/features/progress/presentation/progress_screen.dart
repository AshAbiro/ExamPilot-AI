import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../account/application/auth_controller.dart';
import '../../practice/presentation/attempt_labels.dart';
import '../application/progress_providers.dart';
import '../domain/progress.dart';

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
                      ? MessageView(
                          icon: Icons.insights_outlined,
                          title: l10n.progressEmptyTitle,
                          body: l10n.progressEmptyBody,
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
