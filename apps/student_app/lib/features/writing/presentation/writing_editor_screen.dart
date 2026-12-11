import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../practice/presentation/attempt_screen.dart';
import '../application/writing_providers.dart';
import '../domain/writing.dart';
import 'writing_screen.dart';

final RegExp _word = RegExp(r'\S+');

/// Same rule as the server: words are runs of non-space characters.
int countWords(String text) => _word.allMatches(text).length;

/// One writing response: edit and submit a draft, or read a submitted
/// response and the reviewer's feedback.
class WritingEditorScreen extends ConsumerWidget {
  const WritingEditorScreen({required this.submissionId, super.key});

  final String submissionId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = writingControllerProvider(submissionId);
    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.writingTitle)),
      body: ref
          .watch(provider)
          .when(
            loading: () => const LoadingView(),
            error: (error, stackTrace) =>
                FailureView(error: error, onRetry: () => ref.invalidate(provider)),
            data: (submission) => _EditorBody(
              key: ValueKey<String>('${submission.id}-${submission.status}'),
              submission: submission,
            ),
          ),
    );
  }
}

class _EditorBody extends ConsumerStatefulWidget {
  const _EditorBody({required this.submission, super.key});

  final WritingSubmission submission;

  @override
  ConsumerState<_EditorBody> createState() => _EditorBodyState();
}

class _EditorBodyState extends ConsumerState<_EditorBody> {
  late final TextEditingController _text = TextEditingController(text: widget.submission.body);
  bool _busy = false;

  WritingSubmission get _submission => widget.submission;
  WritingController get _controller => ref.read(writingControllerProvider(_submission.id).notifier);

  @override
  void initState() {
    super.initState();
    _text.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<bool> _confirm(String title, String body, String action) async {
    final l10n = context.l10n;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(title),
        content: Text(body),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: Text(l10n.cancel),
          ),
          FilledButton(onPressed: () => Navigator.of(dialogContext).pop(true), child: Text(action)),
        ],
      ),
    );
    return confirmed ?? false;
  }

  Future<void> _save() async {
    setState(() => _busy = true);
    final failure = await _controller.save(_text.text);
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    if (failure != null) {
      showFailureSnackBar(context, failure);
    } else {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(context.l10n.writingSaved)));
    }
  }

  Future<void> _submit() async {
    final l10n = context.l10n;
    if (!await _confirm(
      l10n.writingSubmitConfirmTitle,
      l10n.writingSubmitConfirmBody,
      l10n.writingSubmitAction,
    )) {
      return;
    }
    if (!mounted) {
      return;
    }
    setState(() => _busy = true);
    var failure = _text.text == _submission.body ? null : await _controller.save(_text.text);
    failure ??= await _controller.submit();
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    if (failure != null) {
      showFailureSnackBar(context, failure);
    }
  }

  Future<void> _delete() async {
    final l10n = context.l10n;
    if (!await _confirm(
      l10n.writingDeleteConfirmTitle,
      l10n.writingDeleteConfirmBody,
      l10n.writingDeleteAction,
    )) {
      return;
    }
    if (!mounted) {
      return;
    }
    setState(() => _busy = true);
    final failure = await _controller.delete();
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    if (failure != null) {
      showFailureSnackBar(context, failure);
    } else {
      context.pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final task = _submission.task;
    final editing = !_submission.isSubmitted;
    final words = editing ? countWords(_text.text) : _submission.wordCount;
    final minWords = task.minWords;
    return PageBody(
      children: <Widget>[
        Text(task.title, style: theme.textTheme.titleLarge),
        const SizedBox(height: AppSpacing.sm),
        SelectableText(task.prompt),
        for (final line in writingTargets(l10n, task)) Text(line, style: theme.textTheme.bodySmall),
        if (task.origin == 'ai_generated')
          Text(l10n.writingAiGenerated, style: theme.textTheme.bodySmall),
        const SizedBox(height: AppSpacing.lg),
        Text(writingStatusLabel(l10n, _submission), style: theme.textTheme.titleMedium),
        Text(
          l10n.writingWordCount(words),
          style: minWords != null && words < minWords
              ? theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.error)
              : null,
        ),
        const SizedBox(height: AppSpacing.sm),
        if (editing) ...<Widget>[
          TextField(
            controller: _text,
            enabled: !_busy,
            minLines: 10,
            maxLines: null,
            maxLength: 20000,
            keyboardType: TextInputType.multiline,
            decoration: InputDecoration(
              labelText: l10n.writingFieldLabel,
              alignLabelWithHint: true,
              border: const OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.sm,
            runSpacing: AppSpacing.sm,
            children: <Widget>[
              OutlinedButton(
                onPressed: _busy || _text.text == _submission.body ? null : _save,
                child: Text(l10n.writingSaveAction),
              ),
              FilledButton(
                onPressed: _busy || words == 0 ? null : _submit,
                child: Text(l10n.writingSubmitAction),
              ),
              TextButton(onPressed: _busy ? null : _delete, child: Text(l10n.writingDeleteAction)),
            ],
          ),
        ] else ...<Widget>[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: SelectableText(_submission.body),
            ),
          ),
          _FeedbackSection(feedback: _submission.feedback),
        ],
      ],
    );
  }
}

class _FeedbackSection extends StatelessWidget {
  const _FeedbackSection({required this.feedback});

  final WritingFeedback? feedback;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final feedback = this.feedback;
    if (feedback == null) {
      return Padding(
        padding: const EdgeInsets.only(top: AppSpacing.lg),
        child: Text(l10n.writingAwaitingFeedback),
      );
    }
    final headings = <String, String>{
      'content': l10n.writingCriterionContent,
      'organisation': l10n.writingCriterionOrganisation,
      'vocabulary': l10n.writingCriterionVocabulary,
      'grammar': l10n.writingCriterionGrammar,
    };
    final band = feedback.estimatedBand;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        SectionHeader(l10n.writingFeedbackHeader),
        if (band != null) Text(l10n.writingEstimatedBand(band), style: theme.textTheme.titleMedium),
        Text(feedback.overall),
        for (final entry in headings.entries)
          if (feedback.comments[entry.key] case final String comment) ...<Widget>[
            const SizedBox(height: AppSpacing.sm),
            Text(entry.value, style: theme.textTheme.titleSmall),
            Text(comment),
          ],
        const SizedBox(height: AppSpacing.sm),
        Text(l10n.writingFeedbackNotice, style: theme.textTheme.bodySmall),
      ],
    );
  }
}
