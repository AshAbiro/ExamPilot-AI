import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../exams/application/exam_providers.dart';
import '../../exams/domain/exam.dart';
import '../../practice/presentation/attempt_screen.dart';
import '../application/account_providers.dart';
import '../application/auth_controller.dart';
import '../data/account_repository.dart';
import '../domain/learner_profile.dart';

const List<String> _levels = <String>['unknown', 'beginner', 'intermediate', 'advanced'];
const List<int> _dailyMinutes = <int>[15, 30, 45, 60, 90, 120, 180];
final List<String> _bands = <String>[
  for (var tenths = 10; tenths <= 90; tenths += 5) (tenths / 10).toStringAsFixed(1),
];

/// Exams the learner can choose as a target (first page of the registry).
final _examOptionsProvider = FutureProvider.autoDispose<List<ExamSummary>>((ref) async {
  final result = await ref.watch(examRepositoryProvider).listExams(page: 1);
  return result.unwrap().items;
});

/// The signed-in learner's profile, password, data export and deletion.
class AccountScreen extends ConsumerWidget {
  const AccountScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final signedIn = ref.watch(authControllerProvider) != null;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.accountTitle)),
      body: !signedIn
          ? MessageView(
              icon: Icons.person_outline,
              title: l10n.accountTitle,
              body: l10n.accountSignedOut,
              action: FilledButton(
                onPressed: () => context.push(AppRoutes.signIn),
                child: Text(l10n.signInAction),
              ),
            )
          : ref
                .watch(accountInfoProvider)
                .when(
                  loading: () => const LoadingView(),
                  error: (error, stackTrace) =>
                      FailureView(error: error, onRetry: () => ref.invalidate(accountInfoProvider)),
                  data: (info) => PageBody(
                    children: <Widget>[
                      Text(info.displayName, style: Theme.of(context).textTheme.titleLarge),
                      Text(info.email),
                      SectionHeader(l10n.accountStudyGoals),
                      _ProfileForm(profile: info.profile),
                      SectionHeader(l10n.accountPasswordHeader),
                      const _PasswordForm(),
                      SectionHeader(l10n.accountDataHeader),
                      const _DataActions(),
                    ],
                  ),
                ),
    );
  }
}

class _ProfileForm extends ConsumerStatefulWidget {
  const _ProfileForm({required this.profile});

  final LearnerProfile profile;

  @override
  ConsumerState<_ProfileForm> createState() => _ProfileFormState();
}

class _ProfileFormState extends ConsumerState<_ProfileForm> {
  late String? _exam = widget.profile.targetExamSlug;
  late DateTime? _date = widget.profile.targetExamDate;
  late String? _band = widget.profile.targetBand == null
      ? null
      : double.tryParse(widget.profile.targetBand!)?.toStringAsFixed(1);
  late String _level = widget.profile.currentLevel;
  late int? _minutes = widget.profile.dailyStudyMinutes;
  bool _busy = false;

  Future<void> _pickDate() async {
    final today = DateUtils.dateOnly(DateTime.now());
    final picked = await showDatePicker(
      context: context,
      initialDate: _date != null && !_date!.isBefore(today) ? _date! : today,
      firstDate: today,
      lastDate: today.add(const Duration(days: 3 * 366)),
    );
    if (picked != null && mounted) {
      setState(() => _date = picked);
    }
  }

  Future<void> _save() async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    final date = _date;
    final result = await ref
        .read(authControllerProvider.notifier)
        .authorized(
          (token) => ref.read(accountRepositoryProvider).updateProfile(token, <String, Object?>{
            'target_exam_slug': _exam,
            'target_exam_date': date == null ? null : isoDate(date),
            'target_band': _band,
            'current_level': _level,
            'daily_study_minutes': _minutes,
            'complete_onboarding': true,
          }),
        );
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        messenger.showSnackBar(SnackBar(content: Text(l10n.accountSaved)));
        ref.invalidate(accountInfoProvider);
      case Failure<Object?>(:final failure):
        showFailureSnackBar(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final exams = ref.watch(_examOptionsProvider).value ?? const <ExamSummary>[];
    final examSlugs = <String>{for (final exam in exams) exam.slug};
    final date = _date;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        DropdownButtonFormField<String?>(
          initialValue: _exam,
          decoration: InputDecoration(labelText: l10n.accountTargetExam),
          items: <DropdownMenuItem<String?>>[
            DropdownMenuItem<String?>(child: Text(l10n.accountNotSet)),
            for (final exam in exams)
              DropdownMenuItem<String?>(value: exam.slug, child: Text(exam.name)),
            if (_exam != null && !examSlugs.contains(_exam))
              DropdownMenuItem<String?>(value: _exam, child: Text(_exam!)),
          ],
          onChanged: _busy ? null : (value) => setState(() => _exam = value),
        ),
        const SizedBox(height: AppSpacing.sm),
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(l10n.accountExamDate),
          subtitle: Text(
            date == null
                ? l10n.accountNotSet
                : MaterialLocalizations.of(context).formatMediumDate(date),
          ),
          trailing: Wrap(
            spacing: AppSpacing.xs,
            children: <Widget>[
              TextButton(onPressed: _busy ? null : _pickDate, child: Text(l10n.accountChooseDate)),
              if (date != null)
                IconButton(
                  tooltip: l10n.accountClearDate,
                  icon: const Icon(Icons.clear),
                  onPressed: _busy ? null : () => setState(() => _date = null),
                ),
            ],
          ),
        ),
        DropdownButtonFormField<String?>(
          initialValue: _band,
          decoration: InputDecoration(
            labelText: l10n.accountTargetBand,
            helperText: l10n.accountTargetBandHelp,
          ),
          items: <DropdownMenuItem<String?>>[
            DropdownMenuItem<String?>(child: Text(l10n.accountNotSet)),
            for (final band in _bands) DropdownMenuItem<String?>(value: band, child: Text(band)),
          ],
          onChanged: _busy ? null : (value) => setState(() => _band = value),
        ),
        const SizedBox(height: AppSpacing.sm),
        DropdownButtonFormField<String>(
          initialValue: _levels.contains(_level) ? _level : 'unknown',
          decoration: InputDecoration(labelText: l10n.accountLevel),
          items: <DropdownMenuItem<String>>[
            for (final level in _levels)
              DropdownMenuItem<String>(value: level, child: Text(_levelLabel(l10n, level))),
          ],
          onChanged: _busy ? null : (value) => setState(() => _level = value ?? 'unknown'),
        ),
        const SizedBox(height: AppSpacing.sm),
        DropdownButtonFormField<int?>(
          initialValue: _dailyMinutes.contains(_minutes) ? _minutes : null,
          decoration: InputDecoration(labelText: l10n.accountDailyMinutes),
          items: <DropdownMenuItem<int?>>[
            DropdownMenuItem<int?>(child: Text(l10n.accountNotSet)),
            for (final minutes in _dailyMinutes)
              DropdownMenuItem<int?>(value: minutes, child: Text(l10n.accountMinutes(minutes))),
          ],
          onChanged: _busy ? null : (value) => setState(() => _minutes = value),
        ),
        const SizedBox(height: AppSpacing.md),
        FilledButton(onPressed: _busy ? null : _save, child: Text(l10n.accountSaveAction)),
      ],
    );
  }
}

String _levelLabel(AppLocalizations l10n, String level) => switch (level) {
  'beginner' => l10n.accountLevelBeginner,
  'intermediate' => l10n.accountLevelIntermediate,
  'advanced' => l10n.accountLevelAdvanced,
  _ => l10n.accountLevelUnknown,
};

class _PasswordForm extends ConsumerStatefulWidget {
  const _PasswordForm();

  @override
  ConsumerState<_PasswordForm> createState() => _PasswordFormState();
}

class _PasswordFormState extends ConsumerState<_PasswordForm> {
  final TextEditingController _current = TextEditingController();
  final TextEditingController _next = TextEditingController();
  bool _busy = false;

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    super.dispose();
  }

  Future<void> _change() async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    final result = await ref
        .read(authControllerProvider.notifier)
        .authorized(
          (token) => ref
              .read(accountRepositoryProvider)
              .changePassword(token, currentPassword: _current.text, newPassword: _next.text),
        );
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        _current.clear();
        _next.clear();
        messenger.showSnackBar(SnackBar(content: Text(l10n.accountPasswordChanged)));
      case Failure<Object?>(:final failure):
        showFailureSnackBar(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        TextField(
          controller: _current,
          obscureText: true,
          autofillHints: const <String>[AutofillHints.password],
          decoration: InputDecoration(labelText: l10n.accountCurrentPassword),
        ),
        TextField(
          controller: _next,
          obscureText: true,
          autofillHints: const <String>[AutofillHints.newPassword],
          decoration: InputDecoration(labelText: l10n.accountNewPassword),
        ),
        const SizedBox(height: AppSpacing.sm),
        Text(l10n.accountPasswordNote, style: Theme.of(context).textTheme.bodySmall),
        const SizedBox(height: AppSpacing.sm),
        OutlinedButton(
          onPressed: _busy ? null : _change,
          child: Text(l10n.accountChangePasswordAction),
        ),
      ],
    );
  }
}

class _DataActions extends ConsumerStatefulWidget {
  const _DataActions();

  @override
  ConsumerState<_DataActions> createState() => _DataActionsState();
}

class _DataActionsState extends ConsumerState<_DataActions> {
  bool _busy = false;

  AccountRepository get _repository => ref.read(accountRepositoryProvider);
  AuthController get _auth => ref.read(authControllerProvider.notifier);

  Future<void> _export() async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    final result = await _auth.authorized((token) => _repository.export(token));
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>(:final value):
        await Clipboard.setData(
          ClipboardData(text: const JsonEncoder.withIndent('  ').convert(value)),
        );
        messenger.showSnackBar(SnackBar(content: Text(l10n.accountExportCopied)));
      case Failure<Object?>(:final failure):
        showFailureSnackBar(context, failure);
    }
  }

  Future<void> _signOutEverywhere() async {
    setState(() => _busy = true);
    final result = await _auth.authorized((token) => _repository.logoutAll(token));
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        _auth.forget();
        context.go(AppRoutes.home);
      case Failure<Object?>(:final failure):
        showFailureSnackBar(context, failure);
    }
  }

  Future<void> _delete() async {
    final text = await showDialog<String>(
      context: context,
      builder: (_) => const _DeleteAccountDialog(),
    );
    if (text == null || !mounted) {
      return;
    }
    setState(() => _busy = true);
    final result = await _auth.authorized(
      (token) => _repository.deleteAccount(token, password: text),
    );
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<Object?>():
        _auth.forget();
        context.go(AppRoutes.home);
      case Failure<Object?>(:final failure):
        showFailureSnackBar(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(l10n.accountExportBody),
        const SizedBox(height: AppSpacing.sm),
        OutlinedButton.icon(
          onPressed: _busy ? null : _export,
          icon: const Icon(Icons.copy_all_outlined),
          label: Text(l10n.accountExportAction),
        ),
        const SizedBox(height: AppSpacing.md),
        OutlinedButton.icon(
          onPressed: _busy ? null : _signOutEverywhere,
          icon: const Icon(Icons.devices_other_outlined),
          label: Text(l10n.accountSignOutEverywhere),
        ),
        const SizedBox(height: AppSpacing.md),
        Text(l10n.accountDeleteBody),
        const SizedBox(height: AppSpacing.sm),
        OutlinedButton.icon(
          style: OutlinedButton.styleFrom(foregroundColor: Theme.of(context).colorScheme.error),
          onPressed: _busy ? null : _delete,
          icon: const Icon(Icons.delete_forever_outlined),
          label: Text(l10n.accountDeleteAction),
        ),
      ],
    );
  }
}

/// Asks for the current password; pops with it, or with null on cancel.
///
/// The dialog owns its controller, so the controller is disposed only after
/// the dialog's closing animation has finished with the text field.
class _DeleteAccountDialog extends StatefulWidget {
  const _DeleteAccountDialog();

  @override
  State<_DeleteAccountDialog> createState() => _DeleteAccountDialogState();
}

class _DeleteAccountDialogState extends State<_DeleteAccountDialog> {
  final TextEditingController _password = TextEditingController();

  @override
  void dispose() {
    _password.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return AlertDialog(
      title: Text(l10n.accountDeleteConfirmTitle),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(l10n.accountDeleteConfirmBody),
          TextField(
            controller: _password,
            obscureText: true,
            decoration: InputDecoration(labelText: l10n.accountCurrentPassword),
          ),
        ],
      ),
      actions: <Widget>[
        TextButton(onPressed: () => Navigator.of(context).pop(), child: Text(l10n.cancel)),
        FilledButton(
          style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
          onPressed: () => Navigator.of(context).pop(_password.text),
          child: Text(l10n.accountDeleteAction),
        ),
      ],
    );
  }
}
