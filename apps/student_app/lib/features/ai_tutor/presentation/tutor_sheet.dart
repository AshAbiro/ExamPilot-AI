import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/state_views.dart';
import '../../account/application/auth_controller.dart';
import '../application/tutor_providers.dart';
import '../data/tutor_repository.dart';
import '../domain/tutor.dart';

/// Shows the tutor's explanation for one revealed question.
Future<void> showTutorSheet(
  BuildContext context, {
  required String attemptId,
  required int position,
}) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  showDragHandle: true,
  builder: (_) => TutorSheet(attemptId: attemptId, position: position),
);

class TutorSheet extends ConsumerStatefulWidget {
  const TutorSheet({required this.attemptId, required this.position, super.key});

  final String attemptId;
  final int position;

  @override
  ConsumerState<TutorSheet> createState() => _TutorSheetState();
}

class _TutorSheetState extends ConsumerState<TutorSheet> {
  final TextEditingController _question = TextEditingController();
  bool _busy = false;
  TutorAnswer? _answer;
  AppFailure? _failure;

  @override
  void dispose() {
    _question.dispose();
    super.dispose();
  }

  Future<void> _ask() async {
    setState(() {
      _busy = true;
      _failure = null;
    });
    final repository = ref.read(tutorRepositoryProvider);
    final question = _question.text.trim();
    final result = await ref
        .read(authControllerProvider.notifier)
        .authorized(
          (token) => repository.explain(
            token,
            attemptId: widget.attemptId,
            position: widget.position,
            question: question.isEmpty ? null : question,
          ),
        );
    if (!mounted) {
      return;
    }
    ref.invalidate(tutorStatusProvider);
    setState(() {
      _busy = false;
      switch (result) {
        case Success<TutorAnswer>(:final value):
          _answer = value;
        case Failure<TutorAnswer>(:final failure):
          _failure = failure;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final answer = _answer;
    final failure = _failure;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        AppSpacing.lg,
        0,
        AppSpacing.lg,
        AppSpacing.lg + MediaQuery.viewInsetsOf(context).bottom,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(l10n.tutorTitle, style: theme.textTheme.titleMedium),
            const SizedBox(height: AppSpacing.sm),
            TextField(
              controller: _question,
              maxLength: TutorRepository.maxQuestionLength,
              minLines: 1,
              maxLines: 4,
              decoration: InputDecoration(labelText: l10n.tutorQuestionLabel),
            ),
            Align(
              alignment: Alignment.centerRight,
              child: FilledButton(onPressed: _busy ? null : _ask, child: Text(l10n.tutorAskAction)),
            ),
            if (_busy) const LinearProgressIndicator(),
            if (failure != null) ...<Widget>[
              const SizedBox(height: AppSpacing.sm),
              Text(
                describeFailure(context, failure).body ?? describeFailure(context, failure).title,
                style: TextStyle(color: theme.colorScheme.error),
              ),
            ],
            if (answer != null) ...<Widget>[
              const SizedBox(height: AppSpacing.md),
              Text(l10n.tutorAnswerTitle, style: theme.textTheme.labelLarge),
              SelectableText(answer.text),
              const SizedBox(height: AppSpacing.sm),
              Text(answer.notice, style: theme.textTheme.bodySmall),
              Text(
                l10n.tutorUsage(answer.usedToday, answer.dailyLimit),
                style: theme.textTheme.bodySmall,
              ),
            ],
          ],
        ),
      ),
    );
  }
}
