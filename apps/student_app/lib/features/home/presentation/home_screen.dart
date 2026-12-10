import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.appTitle), actions: const <Widget>[SettingsButton()]),
      body: PageBody(
        children: <Widget>[
          Text(l10n.homeWelcomeTitle, style: theme.textTheme.headlineSmall),
          const SizedBox(height: AppSpacing.sm),
          Text(l10n.homeWelcomeBody, style: theme.textTheme.bodyLarge),
          const SizedBox(height: AppSpacing.xl),
          Wrap(
            spacing: AppSpacing.md,
            runSpacing: AppSpacing.md,
            children: <Widget>[
              FilledButton.icon(
                onPressed: () => context.go(AppRoutes.exams),
                icon: const Icon(Icons.school_outlined),
                label: Text(l10n.homeBrowseExams),
              ),
              OutlinedButton.icon(
                onPressed: () => context.push(AppRoutes.resources),
                icon: const Icon(Icons.library_books_outlined),
                label: Text(l10n.homeBrowseResources),
              ),
              OutlinedButton.icon(
                onPressed: () => context.push(AppRoutes.sources),
                icon: const Icon(Icons.account_balance_outlined),
                label: Text(l10n.homeBrowseSources),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.xl),
          Card(
            child: ListTile(
              leading: const Icon(Icons.dns_outlined),
              title: Text(l10n.homeServerStatus),
              subtitle: Text(l10n.homeServerStatusBody),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => context.push(AppRoutes.serverStatus),
            ),
          ),
          const SizedBox(height: AppSpacing.lg),
          Card(
            color: theme.colorScheme.surfaceContainerLow,
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(Icons.info_outline, color: theme.colorScheme.onSurfaceVariant),
                  const SizedBox(width: AppSpacing.md),
                  Expanded(
                    child: Text(
                      l10n.disclaimerIndependent,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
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
