import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../account/application/auth_controller.dart';
import '../../practice/presentation/attempt_screen.dart';
import '../application/writing_providers.dart';
import '../domain/writing.dart';

/// Reviewed writing tasks and the learner's own responses.
class WritingScreen extends ConsumerWidget {
  const WritingScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final signedIn = ref.watch(authControllerProvider) != null;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.writingTitle)),
      body: !signedIn
          ? MessageView(
              icon: Icons.edit_note_outlined,
              title: l10n.practiceSignInTitle,
              body: l10n.practiceSignInBody,
              action: FilledButton(
                onPressed: () => context.push(AppRoutes.signIn),
                child: Text(l10n.signInAction),
              ),
            )
          : PageBody(
              children: <Widget>[
                Text(l10n.writingEntryBody),
                SectionHeader(l10n.writingResponsesHeader),
                const _Responses(),
                SectionHeader(l10n.writingTasksHeader),
                const _Tasks(),
              ],
            ),
    );
  }
}

String writingStatusLabel(AppLocalizations l10n, WritingSubmission submission) {
  if (!submission.isSubmitted) {
    return l10n.writingStatusDraft;
  }
  return submission.feedback == null ? l10n.writingStatusAwaiting : l10n.writingStatusFeedback;
}

class _Responses extends ConsumerWidget {
  const _Responses();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return ref
        .watch(writingSubmissionsProvider)
        .when(
          loading: () => const LinearProgressIndicator(),
          error: (error, stackTrace) => Text(describeFailure(context, error).title),
          data: (page) => page.items.isEmpty
              ? Text(l10n.writingNoResponses)
              : Column(
                  children: <Widget>[
                    for (final submission in page.items)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(submission.task.title),
                        subtitle: Text(
                          '${writingStatusLabel(l10n, submission)} · '
                          '${l10n.writingWordCount(submission.wordCount)}',
                        ),
                        trailing: const Icon(Icons.chevron_right),
                        onTap: () => context.push(AppRoutes.writingResponse(submission.id)),
                      ),
                  ],
                ),
        );
  }
}

class _Tasks extends ConsumerStatefulWidget {
  const _Tasks();

  @override
  ConsumerState<_Tasks> createState() => _TasksState();
}

class _TasksState extends ConsumerState<_Tasks> {
  String? _starting;

  Future<void> _start(WritingTask task) async {
    setState(() => _starting = task.id);
    final repository = ref.read(writingRepositoryProvider);
    final result = await ref
        .read(authControllerProvider.notifier)
        .authorized((token) => repository.start(token, task.id));
    if (!mounted) {
      return;
    }
    setState(() => _starting = null);
    switch (result) {
      case Success<WritingSubmission>(:final value):
        ref.invalidate(writingSubmissionsProvider);
        await context.push(AppRoutes.writingResponse(value.id));
      case Failure<WritingSubmission>(:final failure):
        showFailureSnackBar(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    return ref
        .watch(writingTasksProvider)
        .when(
          loading: () => const LinearProgressIndicator(),
          error: (error, stackTrace) => Text(describeFailure(context, error).title),
          data: (page) => page.items.isEmpty
              ? Text(l10n.writingNoTasks)
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    for (final task in page.items)
                      Card(
                        margin: const EdgeInsets.only(bottom: AppSpacing.md),
                        child: Padding(
                          padding: const EdgeInsets.all(AppSpacing.lg),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Text(task.title, style: theme.textTheme.titleMedium),
                              const SizedBox(height: AppSpacing.sm),
                              Text(task.prompt, maxLines: 3, overflow: TextOverflow.ellipsis),
                              ...writingTargets(
                                l10n,
                                task,
                              ).map((line) => Text(line, style: theme.textTheme.bodySmall)),
                              const SizedBox(height: AppSpacing.sm),
                              FilledButton.tonal(
                                onPressed: _starting == null ? () => _start(task) : null,
                                child: Text(l10n.writingStartAction),
                              ),
                            ],
                          ),
                        ),
                      ),
                  ],
                ),
        );
  }
}

/// The task author's word and time targets, if any.
List<String> writingTargets(AppLocalizations l10n, WritingTask task) {
  final minWords = task.minWords;
  final minutes = task.suggestedMinutes;
  return <String>[
    if (minWords != null) l10n.writingMinWords(minWords),
    if (minutes != null) l10n.writingSuggestedMinutes(minutes),
  ];
}
