import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../application/staff_providers.dart';
import '../domain/staff_models.dart';
import 'staff_widgets.dart';

/// Passages and writing tasks: what is waiting for review, and forms to
/// write new original content (which then waits for another reviewer).
class StaffContentTab extends ConsumerWidget {
  const StaffContentTab({required this.identity, super.key});

  final StaffIdentity identity;

  Future<void> _create(BuildContext context, WidgetRef ref, StaffContentKind kind) async {
    final messenger = ScaffoldMessenger.of(context);
    final created = context.l10n.staffContentCreated;
    final done = await Navigator.of(context)
        .push<bool>(MaterialPageRoute<bool>(builder: (_) => _ContentFormPage(kind: kind)));
    if (!context.mounted) {
      return;
    }
    if (done ?? false) {
      messenger.showSnackBar(SnackBar(content: Text(created)));
      ref.invalidate(pendingContentProvider(kind));
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final canWrite = identity.atLeast('reviewer');
    return PageBody(
      children: <Widget>[
        if (canWrite) ...<Widget>[
          Text(l10n.staffContentOriginNote),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.sm,
            runSpacing: AppSpacing.sm,
            children: <Widget>[
              OutlinedButton.icon(
                onPressed: () => unawaited(_create(context, ref, StaffContentKind.passage)),
                icon: const Icon(Icons.article_outlined),
                label: Text(l10n.staffNewPassage),
              ),
              OutlinedButton.icon(
                onPressed: () => unawaited(_create(context, ref, StaffContentKind.writingTask)),
                icon: const Icon(Icons.edit_note_outlined),
                label: Text(l10n.staffNewWritingTask),
              ),
            ],
          ),
        ] else
          Text(l10n.staffNeedsReviewer),
        SectionHeader(l10n.staffPendingPassages),
        _PendingList(kind: StaffContentKind.passage, canReview: canWrite),
        SectionHeader(l10n.staffPendingWritingTasks),
        _PendingList(kind: StaffContentKind.writingTask, canReview: canWrite),
      ],
    );
  }
}

class _PendingList extends ConsumerWidget {
  const _PendingList({required this.kind, required this.canReview});

  final StaffContentKind kind;
  final bool canReview;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return ref
        .watch(pendingContentProvider(kind))
        .when(
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (error, stackTrace) => Text(staffFailureText(context, error)),
          data: (page) => page.items.isEmpty
              ? Text(l10n.staffNothingPending)
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    for (final item in page.items)
                      _ContentCard(
                        key: ValueKey<String>(item.id),
                        kind: kind,
                        item: item,
                        canReview: canReview,
                      ),
                  ],
                ),
        );
  }
}

class _ContentCard extends ConsumerStatefulWidget {
  const _ContentCard({required this.kind, required this.item, required this.canReview, super.key});

  final StaffContentKind kind;
  final StaffContentItem item;
  final bool canReview;

  @override
  ConsumerState<_ContentCard> createState() => _ContentCardState();
}

class _ContentCardState extends ConsumerState<_ContentCard> {
  bool _busy = false;

  Future<void> _decide({required bool approve}) async {
    final l10n = context.l10n;
    String? notes;
    if (!approve) {
      notes = await askStaffReason(context, title: l10n.staffRejectContentTitle, minLength: 1);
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
        .reviewContent(session.token, widget.kind, widget.item.id, approve: approve, notes: notes);
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(approve ? l10n.staffContentApproved : l10n.staffContentRejected)),
        );
        ref.invalidate(pendingContentProvider(widget.kind));
      case Failure<Object?>(:final failure):
        showStaffFailure(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final item = widget.item;
    return Card(
      margin: const EdgeInsets.only(top: AppSpacing.sm),
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(item.title, style: theme.textTheme.titleSmall),
            Text(l10n.staffAuthor(item.createdBy), style: theme.textTheme.bodySmall),
            const SizedBox(height: AppSpacing.sm),
            Text(item.text),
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

class _ContentFormPage extends ConsumerStatefulWidget {
  const _ContentFormPage({required this.kind});

  final StaffContentKind kind;

  @override
  ConsumerState<_ContentFormPage> createState() => _ContentFormPageState();
}

class _ContentFormPageState extends ConsumerState<_ContentFormPage> {
  final TextEditingController _title = TextEditingController();
  final TextEditingController _text = TextEditingController();
  final TextEditingController _minWords = TextEditingController();
  final TextEditingController _minutes = TextEditingController();
  String _language = 'en';
  bool _busy = false;

  bool get _isTask => widget.kind == StaffContentKind.writingTask;

  @override
  void dispose() {
    _title.dispose();
    _text.dispose();
    _minWords.dispose();
    _minutes.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final session = ref.read(staffControllerProvider);
    if (session == null) {
      return;
    }
    final minWords = int.tryParse(_minWords.text.trim());
    final minutes = int.tryParse(_minutes.text.trim());
    final body = <String, Object?>{
      'title': _title.text.trim(),
      (_isTask ? 'prompt' : 'body'): _text.text.trim(),
      'language': _language,
      if (_isTask) 'min_words': ?minWords,
      if (_isTask) 'suggested_minutes': ?minutes,
    };
    setState(() => _busy = true);
    final result = await ref
        .read(staffRepositoryProvider)
        .createContent(session.token, widget.kind, body);
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        Navigator.of(context).pop(true);
      case Failure<Object?>(:final failure):
        showStaffFailure(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final ready = _title.text.trim().isNotEmpty && _text.text.trim().isNotEmpty;
    return Scaffold(
      appBar: AppBar(title: Text(_isTask ? l10n.staffNewWritingTask : l10n.staffNewPassage)),
      body: PageBody(
        children: <Widget>[
          Text(l10n.staffContentOriginNote, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: AppSpacing.md),
          TextField(
            controller: _title,
            maxLength: 300,
            decoration: InputDecoration(labelText: l10n.staffContentTitleLabel),
            onChanged: (_) => setState(() {}),
          ),
          TextField(
            controller: _text,
            maxLength: _isTask ? 10000 : 20000,
            minLines: 4,
            maxLines: 14,
            decoration: InputDecoration(
              labelText: _isTask ? l10n.staffTaskPromptLabel : l10n.staffPassageBodyLabel,
            ),
            onChanged: (_) => setState(() {}),
          ),
          DropdownButtonFormField<String>(
            initialValue: _language,
            decoration: InputDecoration(labelText: l10n.resourceLanguage),
            items: <DropdownMenuItem<String>>[
              DropdownMenuItem<String>(value: 'en', child: Text(l10n.contentLanguageEnglish)),
              DropdownMenuItem<String>(value: 'bn', child: Text(l10n.contentLanguageBangla)),
            ],
            onChanged: (value) => setState(() => _language = value ?? 'en'),
          ),
          if (_isTask) ...<Widget>[
            TextField(
              controller: _minWords,
              keyboardType: TextInputType.number,
              inputFormatters: <TextInputFormatter>[FilteringTextInputFormatter.digitsOnly],
              decoration: InputDecoration(labelText: l10n.staffTaskMinWordsLabel),
            ),
            TextField(
              controller: _minutes,
              keyboardType: TextInputType.number,
              inputFormatters: <TextInputFormatter>[FilteringTextInputFormatter.digitsOnly],
              decoration: InputDecoration(labelText: l10n.staffTaskMinutesLabel),
            ),
          ],
          const SizedBox(height: AppSpacing.md),
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton(
              onPressed: _busy || !ready ? null : _save,
              child: Text(l10n.staffSendForReview),
            ),
          ),
        ],
      ),
    );
  }
}
