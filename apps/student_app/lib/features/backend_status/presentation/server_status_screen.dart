import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/network/network_providers.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../application/server_status.dart';

class ServerStatusScreen extends ConsumerWidget {
  const ServerStatusScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final status = ref.watch(serverStatusProvider);
    final baseUrl = ref.watch(apiBaseUrlProvider);

    final Widget result = status.when(
      skipLoadingOnRefresh: false,
      loading: () => Row(
        children: <Widget>[
          const SizedBox.square(
            dimension: AppSizes.iconMd,
            child: CircularProgressIndicator(strokeWidth: 3),
          ),
          const SizedBox(width: AppSpacing.md),
          Text(l10n.statusChecking),
        ],
      ),
      error: (error, stackTrace) {
        final description = describeFailure(context, error);
        return _StatusHeadline(
          icon: Icons.cloud_off_outlined,
          color: theme.colorScheme.error,
          title: l10n.statusUnreachable,
          subtitle: description.title,
        );
      },
      data: (server) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          _StatusHeadline(
            icon: server.ready ? Icons.check_circle_outline : Icons.warning_amber_outlined,
            color: server.ready ? theme.colorScheme.primary : theme.colorScheme.error,
            title: server.ready ? l10n.statusReady : l10n.statusNotReady,
            subtitle: server.apiVersion == null || server.appVersion == null
                ? null
                : l10n.statusApiVersion(server.apiVersion!, server.appVersion!),
          ),
          const SizedBox(height: AppSpacing.md),
          for (final check in server.checks)
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(
                check.ok ? Icons.check : Icons.close,
                color: check.ok ? theme.colorScheme.primary : theme.colorScheme.error,
              ),
              title: Text(check.name),
              subtitle: check.detail == null ? null : Text(check.detail!),
              trailing: Text(check.ok ? l10n.statusCheckOk : l10n.statusCheckFailed),
            ),
        ],
      ),
    );

    return Scaffold(
      appBar: AppBar(title: Text(l10n.statusTitle)),
      body: PageBody(
        children: <Widget>[
          Text(l10n.statusServerAddress, style: theme.textTheme.labelMedium),
          SelectableText(baseUrl, style: theme.textTheme.bodyLarge),
          const SizedBox(height: AppSpacing.xl),
          result,
          const SizedBox(height: AppSpacing.xl),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: FilledButton.tonalIcon(
              onPressed: status.isLoading ? null : () => ref.invalidate(serverStatusProvider),
              icon: const Icon(Icons.refresh),
              label: Text(l10n.statusCheckAgain),
            ),
          ),
        ],
      ),
    );
  }
}

class _StatusHeadline extends StatelessWidget {
  const _StatusHeadline({
    required this.icon,
    required this.color,
    required this.title,
    this.subtitle,
  });

  final IconData icon;
  final Color color;
  final String title;
  final String? subtitle;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Icon(icon, color: color, size: AppSizes.iconLg),
        const SizedBox(width: AppSpacing.md),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(title, style: theme.textTheme.titleMedium),
              if (subtitle != null) Text(subtitle!, style: theme.textTheme.bodyMedium),
            ],
          ),
        ),
      ],
    );
  }
}
