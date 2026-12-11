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
import '../application/practice_providers.dart';
import '../domain/attempt.dart';
import 'attempt_labels.dart';

/// Start practice, timed, mock or diagnostic attempts and see past ones.
/// Questions come only from the reviewed question bank on the server.
class PracticeScreen extends ConsumerWidget {
  const PracticeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final session = ref.watch(authControllerProvider);
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.practiceTitle),
        actions: <Widget>[
          if (session != null)
            IconButton(
              tooltip: l10n.signOutAction,
              icon: const Icon(Icons.logout),
              onPressed: () => ref.read(authControllerProvider.notifier).signOut(),
            ),
          const SettingsButton(),
        ],
      ),
      body: session == null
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
                Text(l10n.practiceSignedInAs(session.displayName)),
                SectionHeader(l10n.practiceStartTitle),
                const _StartForm(),
                SectionHeader(l10n.practiceHistoryTitle),
                const _History(),
              ],
            ),
    );
  }
}

class _StartForm extends ConsumerStatefulWidget {
  const _StartForm();

  @override
  ConsumerState<_StartForm> createState() => _StartFormState();
}

class _StartFormState extends ConsumerState<_StartForm> {
  String _mode = 'practice';
  double _count = 10;
  double _minutes = 20;
  bool _busy = false;

  bool get _timed => _mode == 'timed' || _mode == 'mock';

  Future<void> _start() async {
    setState(() => _busy = true);
    final repository = ref.read(attemptRepositoryProvider);
    final result = await ref
        .read(authControllerProvider.notifier)
        .authorized(
          (token) => repository.start(
            token,
            mode: _mode,
            questionCount: _count.round(),
            durationMinutes: _timed ? _minutes.round() : null,
          ),
        );
    if (!mounted) {
      return;
    }
    setState(() => _busy = false);
    switch (result) {
      case Success<AttemptDetail>(:final value):
        ref.invalidate(attemptListProvider);
        await context.push(AppRoutes.attempt(value.summary.id));
      case Failure<AttemptDetail>(:final failure):
        _showFailure(context, failure);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Wrap(
          spacing: AppSpacing.sm,
          runSpacing: AppSpacing.sm,
          children: <Widget>[
            for (final mode in attemptModes)
              ChoiceChip(
                label: Text(attemptModeLabel(l10n, mode)),
                selected: _mode == mode,
                onSelected: (selected) {
                  if (selected) {
                    setState(() => _mode = mode);
                  }
                },
              ),
          ],
        ),
        const SizedBox(height: AppSpacing.sm),
        Text(attemptModeHelp(l10n, _mode), style: Theme.of(context).textTheme.bodySmall),
        const SizedBox(height: AppSpacing.md),
        Text(l10n.practiceQuestionCount(_count.round())),
        Slider(
          value: _count,
          min: 1,
          max: 50,
          divisions: 49,
          label: '${_count.round()}',
          onChanged: (value) => setState(() => _count = value),
        ),
        if (_timed) ...<Widget>[
          Text(l10n.practiceDuration(_minutes.round())),
          Slider(
            value: _minutes,
            min: 5,
            max: 180,
            divisions: 35,
            label: '${_minutes.round()}',
            onChanged: (value) => setState(() => _minutes = value),
          ),
        ],
        const SizedBox(height: AppSpacing.sm),
        FilledButton.icon(
          onPressed: _busy ? null : _start,
          icon: const Icon(Icons.play_arrow),
          label: Text(l10n.practiceStartAction),
        ),
      ],
    );
  }
}

class _History extends ConsumerWidget {
  const _History();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final attempts = ref.watch(attemptListProvider);
    return attempts.when(
      loading: () => const Padding(
        padding: EdgeInsets.all(AppSpacing.lg),
        child: Center(child: CircularProgressIndicator()),
      ),
      error: (error, stackTrace) =>
          Text(describeFailure(context, error).body ?? describeFailure(context, error).title),
      data: (page) {
        if (page.items.isEmpty) {
          return Text(l10n.practiceHistoryEmpty);
        }
        return Column(
          children: <Widget>[
            for (final attempt in page.items)
              Card(
                child: ListTile(
                  title: Text(attemptModeLabel(l10n, attempt.mode)),
                  subtitle: Text(attemptStatusLine(l10n, attempt)),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push(AppRoutes.attempt(attempt.id)),
                ),
              ),
          ],
        );
      },
    );
  }
}

void _showFailure(BuildContext context, AppFailure failure) {
  final description = describeFailure(context, failure);
  ScaffoldMessenger.of(context)
      .showSnackBar(SnackBar(content: Text(description.body ?? description.title)));
}
