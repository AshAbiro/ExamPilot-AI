import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../ai_tutor/application/tutor_providers.dart';
import '../../ai_tutor/presentation/tutor_sheet.dart';
import '../application/practice_providers.dart';
import '../domain/attempt.dart';
import 'attempt_labels.dart';

/// One attempt: passages, questions, answers and (once revealed) feedback.
/// Scores and answer keys always come from the server.
class AttemptScreen extends ConsumerWidget {
  const AttemptScreen({required this.attemptId, super.key});

  final String attemptId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = attemptControllerProvider(attemptId);
    final attempt = ref.watch(provider);
    return Scaffold(
      appBar: AppBar(
        title: Text(
          attempt.hasValue
              ? attemptModeLabel(context.l10n, attempt.requireValue.summary.mode)
              : context.l10n.practiceTitle,
        ),
      ),
      body: attempt.when(
        loading: () => const LoadingView(),
        error: (error, stackTrace) =>
            FailureView(error: error, onRetry: () => ref.invalidate(provider)),
        data: (detail) => _AttemptBody(attemptId: attemptId, detail: detail),
      ),
    );
  }
}

class _AttemptBody extends ConsumerWidget {
  const _AttemptBody({required this.attemptId, required this.detail});

  final String attemptId;
  final AttemptDetail detail;

  Future<void> _submit(BuildContext context, WidgetRef ref) async {
    final l10n = context.l10n;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(l10n.attemptSubmitConfirmTitle),
        content: Text(l10n.attemptSubmitConfirmBody),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: Text(l10n.cancel),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: Text(l10n.attemptSubmitAction),
          ),
        ],
      ),
    );
    if (confirmed != true) {
      return;
    }
    final failure = await ref.read(attemptControllerProvider(attemptId).notifier).submit();
    if (failure != null && context.mounted) {
      showFailureSnackBar(context, failure);
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final summary = detail.summary;
    final theme = Theme.of(context);
    final deadline = summary.deadlineAt;
    final score = summary.scorePoints;
    return PageBody(
      children: <Widget>[
        Text(attemptStatusLine(l10n, summary), style: theme.textTheme.titleMedium),
        if (!summary.isSubmitted && deadline != null)
          AttemptCountdown(
            deadline: deadline,
            onExpired: () => ref.invalidate(attemptControllerProvider(attemptId)),
          ),
        if (summary.autoSubmitted) Text(l10n.attemptAutoSubmitted),
        if (summary.isSubmitted && score != null) ...<Widget>[
          const SizedBox(height: AppSpacing.sm),
          Text(l10n.attemptScore(score, summary.maxPoints), style: theme.textTheme.headlineSmall),
        ],
        const SizedBox(height: AppSpacing.sm),
        Text(l10n.attemptScoreNotice, style: theme.textTheme.bodySmall),
        for (final passage in detail.passages)
          Card(
            margin: const EdgeInsets.only(top: AppSpacing.lg),
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(passage.title, style: theme.textTheme.titleMedium),
                  const SizedBox(height: AppSpacing.sm),
                  SelectableText(passage.body),
                  if (passage.origin == 'ai_generated') ...<Widget>[
                    const SizedBox(height: AppSpacing.sm),
                    Text(l10n.attemptAiGenerated, style: theme.textTheme.bodySmall),
                  ],
                ],
              ),
            ),
          ),
        for (final item in detail.items)
          _ItemCard(
            key: ValueKey<String>('item-${item.position}-${item.locked}-${summary.status}'),
            attemptId: attemptId,
            item: item,
            mode: summary.mode,
            editable: !summary.isSubmitted && !item.locked,
          ),
        if (!summary.isSubmitted) ...<Widget>[
          const SizedBox(height: AppSpacing.xl),
          FilledButton.icon(
            onPressed: () => _submit(context, ref),
            icon: const Icon(Icons.done_all),
            label: Text(l10n.attemptSubmitAction),
          ),
        ],
      ],
    );
  }
}

class _ItemCard extends ConsumerStatefulWidget {
  const _ItemCard({
    required this.attemptId,
    required this.item,
    required this.mode,
    required this.editable,
    super.key,
  });

  final String attemptId;
  final AttemptItem item;
  final String mode;
  final bool editable;

  @override
  ConsumerState<_ItemCard> createState() => _ItemCardState();
}

class _ItemCardState extends ConsumerState<_ItemCard> {
  late Object? _draft = _copy(widget.item.response);
  late final TextEditingController _text = TextEditingController(
    text: switch (widget.item.response) {
      final String value => value,
      final num value => '$value',
      _ => '',
    },
  );
  bool _busy = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  static Object? _copy(Object? value) => switch (value) {
    final List<Object?> list => List<Object?>.of(list),
    final Map<String, Object?> map => Map<String, Object?>.of(map),
    _ => value,
  };

  String get _type => widget.item.questionType;
  bool get _isText =>
      _type == 'short_answer' || _type == 'sentence_completion' || _type == 'numeric';

  Object? get _response {
    if (_isText) {
      final value = _text.text.trim();
      return value.isEmpty ? null : value;
    }
    return _draft;
  }

  Future<void> _save() async {
    setState(() => _busy = true);
    final failure = await ref
        .read(attemptControllerProvider(widget.attemptId).notifier)
        .answer(widget.item.position, _response);
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    if (failure != null) {
      showFailureSnackBar(context, failure);
    } else if (widget.mode != 'practice') {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(context.l10n.attemptSaved)));
    }
  }

  List<String> get _selected => switch (_draft) {
    final List<Object?> list => <String>[for (final v in list) '$v'],
    _ => <String>[],
  };

  Widget _choices() {
    final multiple = _type == 'multiple_select';
    return Wrap(
      spacing: AppSpacing.sm,
      runSpacing: AppSpacing.sm,
      children: <Widget>[
        for (final option in widget.item.options)
          FilterChip(
            label: Text('${option.key}. ${option.text}'),
            selected: _selected.contains(option.key),
            onSelected: !widget.editable
                ? null
                : (selected) => setState(() {
                    final next = multiple ? _selected : <String>[];
                    next.remove(option.key);
                    if (selected) {
                      next.add(option.key);
                    }
                    _draft = next;
                  }),
          ),
      ],
    );
  }

  Widget _verdicts() {
    final l10n = context.l10n;
    final values = _type == 'true_false_not_given'
        ? <String>['true', 'false', 'not_given']
        : <String>['yes', 'no', 'not_given'];
    return Wrap(
      spacing: AppSpacing.sm,
      children: <Widget>[
        for (final value in values)
          ChoiceChip(
            label: Text(verdictLabel(l10n, value)),
            selected: _draft == value,
            onSelected: !widget.editable
                ? null
                : (selected) => setState(() => _draft = selected ? value : null),
          ),
      ],
    );
  }

  Widget _matching() {
    final l10n = context.l10n;
    final current = switch (_draft) {
      final Map<String, Object?> map => map,
      _ => <String, Object?>{},
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (final option in widget.item.options) Text('${option.key}. ${option.text}'),
        const SizedBox(height: AppSpacing.sm),
        for (final label in widget.item.matchItems)
          Row(
            children: <Widget>[
              Expanded(child: Text(l10n.attemptMatchItem(label))),
              DropdownButton<String>(
                value: switch (current[label]) {
                  final String key => key,
                  _ => null,
                },
                items: <DropdownMenuItem<String>>[
                  for (final option in widget.item.options)
                    DropdownMenuItem<String>(value: option.key, child: Text(option.key)),
                ],
                onChanged: !widget.editable
                    ? null
                    : (value) => setState(() {
                        _draft = <String, Object?>{...current, label: value};
                      }),
              ),
            ],
          ),
      ],
    );
  }

  Widget _input() {
    if (_isText) {
      return TextField(
        controller: _text,
        enabled: widget.editable,
        keyboardType: _type == 'numeric'
            ? const TextInputType.numberWithOptions(decimal: true, signed: true)
            : TextInputType.text,
        decoration: InputDecoration(labelText: context.l10n.attemptAnswerHint),
      );
    }
    return switch (_type) {
      'multiple_choice' || 'multiple_select' => _choices(),
      'true_false_not_given' || 'yes_no_not_given' => _verdicts(),
      'matching' => _matching(),
      _ => const SizedBox.shrink(),
    };
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final item = widget.item;
    final feedback = item.feedback;
    return Card(
      margin: const EdgeInsets.only(top: AppSpacing.lg),
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(
              '${l10n.attemptQuestionNumber(item.position)} · ${l10n.attemptPoints(item.points)}',
              style: theme.textTheme.labelLarge,
            ),
            if (item.origin == 'ai_generated')
              Text(l10n.attemptAiGenerated, style: theme.textTheme.bodySmall),
            const SizedBox(height: AppSpacing.sm),
            Text(item.prompt, style: theme.textTheme.bodyLarge),
            const SizedBox(height: AppSpacing.md),
            _input(),
            if (widget.editable) ...<Widget>[
              const SizedBox(height: AppSpacing.md),
              Align(
                alignment: Alignment.centerRight,
                child: FilledButton.tonal(
                  onPressed: _busy ? null : _save,
                  child: Text(
                    widget.mode == 'practice' ? l10n.attemptCheckAnswer : l10n.attemptSaveAnswer,
                  ),
                ),
              ),
            ],
            if (feedback != null)
              _FeedbackView(
                attemptId: widget.attemptId,
                position: item.position,
                feedback: feedback,
              ),
          ],
        ),
      ),
    );
  }
}

class _FeedbackView extends ConsumerWidget {
  const _FeedbackView({required this.attemptId, required this.position, required this.feedback});

  final String attemptId;
  final int position;
  final ItemFeedback feedback;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // The tutor button exists only when the server has an AI service connected.
    final tutorAvailable = ref.watch(tutorStatusProvider).value?.available ?? false;
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final partial = !feedback.correct && feedback.scoreFraction != '0.0000';
    final verdict = feedback.correct
        ? l10n.attemptCorrect
        : (partial ? l10n.attemptPartial(feedback.pointsAwarded) : l10n.attemptIncorrect);
    final explanation = feedback.explanation;
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            verdict,
            style: theme.textTheme.titleSmall?.copyWith(
              color: feedback.correct ? theme.colorScheme.primary : theme.colorScheme.error,
            ),
          ),
          Text(l10n.attemptCorrectAnswer(formatAnswerKey(l10n, feedback.answerKey))),
          if (explanation != null) ...<Widget>[
            const SizedBox(height: AppSpacing.sm),
            Text(l10n.attemptExplanation, style: theme.textTheme.labelLarge),
            Text(explanation),
          ],
          if (tutorAvailable)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: () =>
                    unawaited(showTutorSheet(context, attemptId: attemptId, position: position)),
                icon: const Icon(Icons.forum_outlined),
                label: Text(l10n.tutorExplainAction),
              ),
            ),
        ],
      ),
    );
  }
}

void showFailureSnackBar(BuildContext context, AppFailure failure) {
  final description = describeFailure(context, failure);
  ScaffoldMessenger.of(context)
      .showSnackBar(SnackBar(content: Text(description.body ?? description.title)));
}

/// Time left on a timed attempt, by the device clock. The server enforces the
/// real deadline; when this reaches zero the attempt is reloaded, and the
/// server submits it as of the deadline.
class AttemptCountdown extends StatefulWidget {
  const AttemptCountdown({required this.deadline, required this.onExpired, super.key});

  final DateTime deadline;
  final VoidCallback onExpired;

  @override
  State<AttemptCountdown> createState() => _AttemptCountdownState();
}

class _AttemptCountdownState extends State<AttemptCountdown> {
  Timer? _timer;
  bool _expired = false;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) => _tick());
  }

  void _tick() {
    if (_remaining() > Duration.zero) {
      setState(() {});
      return;
    }
    _timer?.cancel();
    if (!_expired) {
      _expired = true;
      widget.onExpired();
    }
  }

  Duration _remaining() {
    final left = widget.deadline.difference(DateTime.now());
    return left.isNegative ? Duration.zero : left;
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final left = _remaining();
    final minutes = left.inMinutes.remainder(60).toString().padLeft(2, '0');
    final seconds = left.inSeconds.remainder(60).toString().padLeft(2, '0');
    final clock = left.inHours > 0 ? '${left.inHours}:$minutes:$seconds' : '$minutes:$seconds';
    final endsAt = TimeOfDay.fromDateTime(widget.deadline.toLocal()).format(context);
    final urgent = left < const Duration(minutes: 1);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          l10n.attemptTimeLeft(clock),
          style: Theme.of(context).textTheme.titleLarge?.copyWith(
            color: urgent ? Theme.of(context).colorScheme.error : null,
            fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
          ),
        ),
        Text(l10n.attemptDueBy(endsAt)),
      ],
    );
  }
}
