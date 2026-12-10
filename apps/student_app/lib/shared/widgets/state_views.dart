import 'package:material_ui/material_ui.dart';

import '../../core/errors/failures.dart';
import '../../core/localization/l10n.dart';
import '../../core/theme/tokens.dart';

/// Centered, width-limited message used for loading, empty, error and
/// "not available yet" states so they look the same everywhere.
class MessageView extends StatelessWidget {
  const MessageView({
    required this.icon,
    required this.title,
    this.body,
    this.action,
    this.footnote,
    super.key,
  });

  final IconData icon;
  final String title;
  final String? body;
  final Widget? action;
  final String? footnote;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(AppSpacing.xl),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Icon(icon, size: AppSizes.iconXl, color: theme.colorScheme.primary),
              const SizedBox(height: AppSpacing.lg),
              Text(title, style: theme.textTheme.titleLarge, textAlign: TextAlign.center),
              if (body != null) ...<Widget>[
                const SizedBox(height: AppSpacing.sm),
                Text(
                  body!,
                  style: theme.textTheme.bodyMedium?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                  textAlign: TextAlign.center,
                ),
              ],
              if (footnote != null) ...<Widget>[
                const SizedBox(height: AppSpacing.sm),
                SelectableText(
                  footnote!,
                  style: theme.textTheme.bodySmall,
                  textAlign: TextAlign.center,
                ),
              ],
              if (action != null) ...<Widget>[const SizedBox(height: AppSpacing.xl), action!],
            ],
          ),
        ),
      ),
    );
  }
}

class LoadingView extends StatelessWidget {
  const LoadingView({super.key});

  @override
  Widget build(BuildContext context) {
    return const Center(child: CircularProgressIndicator());
  }
}

/// User-facing text for a failure.
({IconData icon, String title, String? body, String? footnote}) describeFailure(
  BuildContext context,
  Object error,
) {
  final l10n = context.l10n;
  return switch (error) {
    NetworkFailure() => (
      icon: Icons.cloud_off_outlined,
      title: l10n.errorNetworkTitle,
      body: l10n.errorNetworkBody,
      footnote: null,
    ),
    TimeoutFailure() => (
      icon: Icons.hourglass_empty,
      title: l10n.errorTimeoutTitle,
      body: l10n.errorTimeoutBody,
      footnote: null,
    ),
    NotFoundFailure(:final message) => (
      icon: Icons.search_off,
      title: l10n.errorNotFoundTitle,
      body: message,
      footnote: null,
    ),
    ServerFailure(:final message, :final requestId) => (
      icon: Icons.error_outline,
      title: l10n.errorServerTitle,
      body: message,
      footnote: requestId == null ? null : l10n.errorRequestId(requestId),
    ),
    InvalidResponseFailure() => (
      icon: Icons.report_problem_outlined,
      title: l10n.errorInvalidResponseTitle,
      body: l10n.errorInvalidResponseBody,
      footnote: null,
    ),
    // Programming errors: never show internal details to users.
    _ => (
      icon: Icons.error_outline,
      title: l10n.errorInvalidResponseTitle,
      body: l10n.errorInvalidResponseBody,
      footnote: null,
    ),
  };
}

class FailureView extends StatelessWidget {
  const FailureView({required this.error, this.onRetry, super.key});

  final Object error;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final description = describeFailure(context, error);
    return MessageView(
      icon: description.icon,
      title: description.title,
      body: description.body,
      footnote: description.footnote,
      action: onRetry == null
          ? null
          : FilledButton.tonalIcon(
              onPressed: onRetry,
              icon: const Icon(Icons.refresh),
              label: Text(context.l10n.retry),
            ),
    );
  }
}
