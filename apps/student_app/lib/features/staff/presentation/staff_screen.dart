import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../practice/presentation/attempt_labels.dart';
import '../application/staff_providers.dart';
import '../domain/staff_models.dart';

/// Staff tools: the review queue, analytics and learner accounts. They use
/// the administrative API, which is off by default and accepts connections
/// from the server's own machine only. The server checks every role again.
class StaffScreen extends ConsumerWidget {
  const StaffScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final session = ref.watch(staffControllerProvider);
    if (session == null) {
      return Scaffold(
        appBar: AppBar(title: Text(l10n.staffTitle)),
        body: const _TokenForm(),
      );
    }
    return DefaultTabController(
      length: 4,
      child: Scaffold(
        appBar: AppBar(
          title: Text(l10n.staffTitle),
          actions: <Widget>[
            TextButton(
              onPressed: () => ref.read(staffControllerProvider.notifier).signOut(),
              child: Text(l10n.staffSignOut),
            ),
          ],
          bottom: TabBar(
            isScrollable: true,
            tabs: <Widget>[
              Tab(text: l10n.staffReviewTab),
              Tab(text: l10n.staffWritingTab),
              Tab(text: l10n.staffAnalyticsTab),
              Tab(text: l10n.staffLearnersTab),
            ],
          ),
        ),
        body: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.all(AppSpacing.md),
              child: Text(l10n.staffSignedInAs(session.identity.name, session.identity.role)),
            ),
            Expanded(
              child: TabBarView(
                children: <Widget>[
                  _ReviewTab(identity: session.identity),
                  _WritingTab(identity: session.identity),
                  const _AnalyticsTab(),
                  _LearnersTab(identity: session.identity),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

String _failureText(BuildContext context, Object error) {
  final description = describeFailure(context, error);
  return description.body ?? description.title;
}

void _showFailure(BuildContext context, AppFailure failure) =>
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(_failureText(context, failure))));

class _TokenForm extends ConsumerStatefulWidget {
  const _TokenForm();

  @override
  ConsumerState<_TokenForm> createState() => _TokenFormState();
}

class _TokenFormState extends ConsumerState<_TokenForm> {
  final TextEditingController _token = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _token.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_token.text.trim().isEmpty) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final failure = await ref.read(staffControllerProvider.notifier).signIn(_token.text);
    if (!mounted) {
      return;
    }
    setState(() {
      _busy = false;
      _error = switch (failure) {
        null => null,
        // The administrative API is not mounted unless the server enables it.
        NotFoundFailure() => context.l10n.staffApiOff,
        final AppFailure other => _failureText(context, other),
      };
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final error = _error;
    return PageBody(
      children: <Widget>[
        Text(l10n.staffIntro),
        const SizedBox(height: AppSpacing.md),
        TextField(
          controller: _token,
          obscureText: true,
          autocorrect: false,
          enableSuggestions: false,
          decoration: InputDecoration(labelText: l10n.staffTokenLabel),
          onSubmitted: (_) => unawaited(_submit()),
        ),
        const SizedBox(height: AppSpacing.md),
        Align(
          alignment: Alignment.centerRight,
          child: FilledButton(onPressed: _busy ? null : _submit, child: Text(l10n.staffSignIn)),
        ),
        if (error != null) ...<Widget>[
          const SizedBox(height: AppSpacing.sm),
          Text(error, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ],
      ],
    );
  }
}

/// Asks for a written reason. Pops with the text, or null on cancel. The
/// dialog owns its controller, so it outlives the closing animation.
class _ReasonDialog extends StatefulWidget {
  const _ReasonDialog({required this.title, required this.label, required this.minLength});

  final String title;
  final String label;
  final int minLength;

  @override
  State<_ReasonDialog> createState() => _ReasonDialogState();
}

class _ReasonDialogState extends State<_ReasonDialog> {
  final TextEditingController _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final valid = _reason.text.trim().length >= widget.minLength;
    return AlertDialog(
      title: Text(widget.title),
      content: TextField(
        controller: _reason,
        maxLength: 500,
        maxLines: 3,
        decoration: InputDecoration(labelText: widget.label),
        onChanged: (_) => setState(() {}),
      ),
      actions: <Widget>[
        TextButton(onPressed: () => Navigator.of(context).pop(), child: Text(l10n.cancel)),
        FilledButton(
          onPressed: valid ? () => Navigator.of(context).pop(_reason.text.trim()) : null,
          child: Text(l10n.staffConfirm),
        ),
      ],
    );
  }
}

Future<String?> _askReason(BuildContext context, {required String title, required int minLength}) =>
    showDialog<String>(
      context: context,
      builder: (_) =>
          _ReasonDialog(title: title, label: context.l10n.staffReasonLabel, minLength: minLength),
    );

// ------------------------------------------------------------------ review

class _ReviewTab extends ConsumerWidget {
  const _ReviewTab({required this.identity});

  final StaffIdentity identity;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return ref
        .watch(pendingQuestionsProvider)
        .when(
          loading: () => const LoadingView(),
          error: (error, stackTrace) =>
              FailureView(error: error, onRetry: () => ref.invalidate(pendingQuestionsProvider)),
          data: (page) => page.items.isEmpty
              ? MessageView(
                  icon: Icons.fact_check_outlined,
                  title: l10n.staffQueueEmptyTitle,
                  body: l10n.staffQueueEmptyBody,
                )
              : PageBody(
                  children: <Widget>[
                    Text(l10n.staffQueueCount(page.total)),
                    if (!identity.atLeast('reviewer')) Text(l10n.staffNeedsReviewer),
                    for (final question in page.items)
                      _QuestionReviewCard(
                        key: ValueKey<String>(question.id),
                        question: question,
                        canReview: identity.atLeast('reviewer'),
                      ),
                  ],
                ),
        );
  }
}

class _QuestionReviewCard extends ConsumerStatefulWidget {
  const _QuestionReviewCard({required this.question, required this.canReview, super.key});

  final StaffQuestion question;
  final bool canReview;

  @override
  ConsumerState<_QuestionReviewCard> createState() => _QuestionReviewCardState();
}

class _QuestionReviewCardState extends ConsumerState<_QuestionReviewCard> {
  bool _busy = false;

  Future<void> _decide({required bool approve}) async {
    final l10n = context.l10n;
    String? notes;
    if (!approve) {
      notes = await _askReason(context, title: l10n.staffRejectTitle, minLength: 1);
      if (!mounted) {
        return;
      }
      if (notes == null) {
        return;
      }
    }
    final session = ref.read(staffControllerProvider);
    if (session == null) {
      return;
    }
    setState(() => _busy = true);
    final result = await ref
        .read(staffRepositoryProvider)
        .reviewQuestion(session.token, widget.question.id, approve: approve, notes: notes);
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(approve ? l10n.staffApproved : l10n.staffRejected)));
        ref
          ..invalidate(pendingQuestionsProvider)
          ..invalidate(staffOverviewProvider);
      case Failure<Object?>(:final failure):
        _showFailure(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final question = widget.question;
    final explanation = question.explanation;
    return Card(
      margin: const EdgeInsets.only(top: AppSpacing.md),
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(questionTypeLabel(l10n, question.questionType), style: theme.textTheme.labelLarge),
            Text(
              question.origin == 'ai_generated'
                  ? l10n.staffAiDrafted(question.aiModel ?? '-', question.createdBy)
                  : l10n.staffAuthor(question.createdBy),
              style: theme.textTheme.bodySmall,
            ),
            const SizedBox(height: AppSpacing.sm),
            Text(question.prompt, style: theme.textTheme.bodyLarge),
            for (final option in question.options) Text('${option.key}. ${option.text}'),
            const SizedBox(height: AppSpacing.sm),
            Text(l10n.attemptCorrectAnswer(formatAnswerKey(l10n, question.answerKey))),
            if (explanation != null) ...<Widget>[
              Text(l10n.attemptExplanation, style: theme.textTheme.labelLarge),
              Text(explanation),
            ],
            if (widget.canReview) ...<Widget>[
              const SizedBox(height: AppSpacing.md),
              Wrap(
                spacing: AppSpacing.sm,
                alignment: WrapAlignment.end,
                children: <Widget>[
                  OutlinedButton(
                    onPressed: _busy ? null : () => unawaited(_decide(approve: false)),
                    child: Text(l10n.staffReject),
                  ),
                  FilledButton(
                    onPressed: _busy ? null : () => unawaited(_decide(approve: true)),
                    child: Text(l10n.staffApprove),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

// ----------------------------------------------------------------- writing

class _WritingTab extends ConsumerWidget {
  const _WritingTab({required this.identity});

  final StaffIdentity identity;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    if (!identity.atLeast('reviewer')) {
      return MessageView(
        icon: Icons.lock_outline,
        title: l10n.staffWritingTab,
        body: l10n.staffWritingNeedsReviewer,
      );
    }
    return ref
        .watch(staffWritingQueueProvider)
        .when(
          loading: () => const LoadingView(),
          error: (error, stackTrace) =>
              FailureView(error: error, onRetry: () => ref.invalidate(staffWritingQueueProvider)),
          data: (page) => page.items.isEmpty
              ? MessageView(
                  icon: Icons.edit_note_outlined,
                  title: l10n.staffWritingEmptyTitle,
                  body: l10n.staffWritingEmptyBody,
                )
              : PageBody(
                  children: <Widget>[
                    for (final item in page.items)
                      Card(
                        margin: const EdgeInsets.only(top: AppSpacing.md),
                        child: ListTile(
                          title: Text(item.taskTitle),
                          subtitle: Text(l10n.writingWordCount(item.wordCount)),
                          trailing: TextButton(
                            onPressed: () => unawaited(_open(context, ref, item)),
                            child: Text(l10n.staffGiveFeedback),
                          ),
                        ),
                      ),
                  ],
                ),
        );
  }

  Future<void> _open(BuildContext context, WidgetRef ref, StaffWritingItem item) async {
    final messenger = ScaffoldMessenger.of(context);
    final sent = context.l10n.staffFeedbackSent;
    final done = await Navigator.of(context)
        .push<bool>(MaterialPageRoute<bool>(builder: (_) => _FeedbackPage(item: item)));
    if (!context.mounted) {
      return;
    }
    if (done ?? false) {
      messenger.showSnackBar(SnackBar(content: Text(sent)));
      ref.invalidate(staffWritingQueueProvider);
    }
  }
}

/// Band choices: none, or 1 to 9 in half steps (the server's rule).
final List<String> _bands = <String>[
  for (var half = 2; half <= 18; half++) (half / 2).toStringAsFixed(1),
];

class _FeedbackPage extends ConsumerStatefulWidget {
  const _FeedbackPage({required this.item});

  final StaffWritingItem item;

  @override
  ConsumerState<_FeedbackPage> createState() => _FeedbackPageState();
}

class _FeedbackPageState extends ConsumerState<_FeedbackPage> {
  final TextEditingController _overall = TextEditingController();
  final Map<String, TextEditingController> _comments = <String, TextEditingController>{
    for (final key in <String>['content', 'organisation', 'vocabulary', 'grammar'])
      key: TextEditingController(),
  };
  String? _band;
  bool _busy = false;

  @override
  void dispose() {
    _overall.dispose();
    for (final controller in _comments.values) {
      controller.dispose();
    }
    super.dispose();
  }

  String _criterion(String key) {
    final l10n = context.l10n;
    return switch (key) {
      'content' => l10n.writingCriterionContent,
      'organisation' => l10n.writingCriterionOrganisation,
      'vocabulary' => l10n.writingCriterionVocabulary,
      _ => l10n.writingCriterionGrammar,
    };
  }

  Future<void> _send() async {
    final session = ref.read(staffControllerProvider);
    if (session == null) {
      return;
    }
    setState(() => _busy = true);
    final result = await ref
        .read(staffRepositoryProvider)
        .giveFeedback(
          session.token,
          widget.item.id,
          overall: _overall.text.trim(),
          comments: <String, String>{
            for (final entry in _comments.entries)
              if (entry.value.text.trim().isNotEmpty) entry.key: entry.value.text.trim(),
          },
          estimatedBand: _band,
        );
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        Navigator.of(context).pop(true);
      case Failure<Object?>(:final failure):
        _showFailure(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final item = widget.item;
    return Scaffold(
      appBar: AppBar(title: Text(item.taskTitle)),
      body: PageBody(
        children: <Widget>[
          Text(item.taskPrompt, style: theme.textTheme.bodyMedium),
          const SizedBox(height: AppSpacing.md),
          Text(l10n.writingWordCount(item.wordCount), style: theme.textTheme.labelLarge),
          SelectableText(item.body),
          SectionHeader(l10n.staffFeedbackTitle),
          TextField(
            controller: _overall,
            maxLength: 4000,
            minLines: 3,
            maxLines: 8,
            decoration: InputDecoration(labelText: l10n.staffFeedbackOverall),
            onChanged: (_) => setState(() {}),
          ),
          for (final entry in _comments.entries)
            TextField(
              controller: entry.value,
              maxLength: 4000,
              minLines: 1,
              maxLines: 5,
              decoration: InputDecoration(
                labelText: l10n.staffFeedbackOptional(_criterion(entry.key)),
              ),
            ),
          DropdownButtonFormField<String?>(
            initialValue: _band,
            decoration: InputDecoration(labelText: l10n.staffFeedbackBand),
            items: <DropdownMenuItem<String?>>[
              DropdownMenuItem<String?>(child: Text(l10n.staffFeedbackNoBand)),
              for (final band in _bands) DropdownMenuItem<String?>(value: band, child: Text(band)),
            ],
            onChanged: (value) => setState(() => _band = value),
          ),
          const SizedBox(height: AppSpacing.sm),
          Text(l10n.staffFeedbackBandNote, style: theme.textTheme.bodySmall),
          const SizedBox(height: AppSpacing.md),
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton(
              onPressed: _busy || _overall.text.trim().isEmpty ? null : _send,
              child: Text(l10n.staffFeedbackSend),
            ),
          ),
        ],
      ),
    );
  }
}

// --------------------------------------------------------------- analytics

class _AnalyticsTab extends ConsumerWidget {
  const _AnalyticsTab();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return ref
        .watch(staffOverviewProvider)
        .when(
          loading: () => const LoadingView(),
          error: (error, stackTrace) =>
              FailureView(error: error, onRetry: () => ref.invalidate(staffOverviewProvider)),
          data: (o) {
            final accuracy = o.accuracyPercent;
            return PageBody(
              children: <Widget>[
                SectionHeader(l10n.staffLearnersTab),
                _Stat(l10n.staffLearnersTotal, o.learnersTotal),
                _Stat(l10n.staffLearnersNew30, o.learnersNew30Days),
                _Stat(l10n.staffLearnersActive7, o.learnersActive7Days),
                _Stat(l10n.staffLearnersActive30, o.learnersActive30Days),
                _Stat(l10n.staffLearnersDisabled, o.learnersDisabled),
                SectionHeader(l10n.staffAttempts),
                _Stat(l10n.staffAttemptsStarted, o.attemptsStarted),
                _Stat(l10n.staffAttemptsSubmitted, o.attemptsSubmitted),
                _Stat(l10n.staffAttemptsAutoSubmitted, o.attemptsAutoSubmitted),
                Text(accuracy == null ? l10n.staffNoAnswers : l10n.staffAccuracy(accuracy)),
                SectionHeader(l10n.staffQuestionsByStatus),
                if (o.questionsByStatus.isEmpty) Text(l10n.staffQueueEmptyBody),
                for (final entry in o.questionsByStatus.entries) _Stat(entry.key, entry.value),
              ],
            );
          },
        );
  }
}

class _Stat extends StatelessWidget {
  const _Stat(this.label, this.value);

  final String label;
  final int value;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
    child: Row(
      children: <Widget>[
        Expanded(child: Text(label)),
        Text('$value', style: Theme.of(context).textTheme.titleSmall),
      ],
    ),
  );
}

// ---------------------------------------------------------------- learners

class _LearnersTab extends ConsumerStatefulWidget {
  const _LearnersTab({required this.identity});

  final StaffIdentity identity;

  @override
  ConsumerState<_LearnersTab> createState() => _LearnersTabState();
}

class _LearnersTabState extends ConsumerState<_LearnersTab> {
  final TextEditingController _search = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _toggle(StaffLearner learner) async {
    final l10n = context.l10n;
    final enable = learner.isDisabled;
    final reason = await _askReason(
      context,
      title: enable ? l10n.staffEnableTitle(learner.email) : l10n.staffDisableTitle(learner.email),
      minLength: 3,
    );
    if (!mounted) {
      return;
    }
    final session = ref.read(staffControllerProvider);
    if (reason == null || session == null) {
      return;
    }
    final result = await ref
        .read(staffRepositoryProvider)
        .setLearnerEnabled(session.token, learner.id, enabled: enable, reason: reason);
    if (!mounted) {
      return;
    }
    switch (result) {
      case Success<Object?>():
        ref
          ..invalidate(staffLearnersProvider)
          ..invalidate(staffOverviewProvider);
      case Failure<Object?>(:final failure):
        _showFailure(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    if (!widget.identity.atLeast('admin')) {
      return MessageView(
        icon: Icons.lock_outline,
        title: l10n.staffLearnersTab,
        body: l10n.staffNeedsAdmin,
      );
    }
    final learners = ref.watch(staffLearnersProvider(_query));
    return PageBody(
      children: <Widget>[
        TextField(
          controller: _search,
          decoration: InputDecoration(
            labelText: l10n.staffSearchLearners,
            prefixIcon: const Icon(Icons.search),
          ),
          onSubmitted: (value) => setState(() => _query = value.trim()),
        ),
        const SizedBox(height: AppSpacing.md),
        ...learners.when(
          loading: () => <Widget>[const LoadingView()],
          error: (error, stackTrace) => <Widget>[Text(_failureText(context, error))],
          data: (page) => page.items.isEmpty
              ? <Widget>[Text(l10n.staffNoLearners)]
              : <Widget>[
                  for (final learner in page.items)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(learner.displayName),
                      subtitle: Text(
                        '${learner.email} · '
                        '${learner.isDisabled ? l10n.staffDisabled : l10n.staffActive} · '
                        '${l10n.staffSubmittedAttempts(learner.submittedAttempts)}',
                      ),
                      trailing: TextButton(
                        onPressed: () => unawaited(_toggle(learner)),
                        child: Text(learner.isDisabled ? l10n.staffEnable : l10n.staffDisable),
                      ),
                    ),
                ],
        ),
      ],
    );
  }
}
