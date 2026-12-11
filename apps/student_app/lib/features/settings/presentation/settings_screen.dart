import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/config/app_config.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/settings/app_settings.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../account/application/auth_controller.dart';

class SettingsScreen extends ConsumerStatefulWidget {
  const SettingsScreen({super.key});

  @override
  ConsumerState<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends ConsumerState<SettingsScreen> {
  late final TextEditingController _serverUrl = TextEditingController(
    text: ref.read(settingsControllerProvider).apiBaseUrl,
  );
  String? _serverUrlError;

  @override
  void dispose() {
    _serverUrl.dispose();
    super.dispose();
  }

  Future<void> _saveServerUrl() async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    final saved = await ref
        .read(settingsControllerProvider.notifier)
        .setApiBaseUrl(_serverUrl.text);
    if (!mounted) {
      return;
    }
    setState(() => _serverUrlError = saved ? null : l10n.settingsServerInvalid);
    if (saved) {
      _serverUrl.text = ref.read(settingsControllerProvider).apiBaseUrl;
      messenger.showSnackBar(SnackBar(content: Text(l10n.settingsServerSaved)));
    }
  }

  Future<void> _resetServerUrl() async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    await ref.read(settingsControllerProvider.notifier).resetApiBaseUrl();
    if (!mounted) {
      return;
    }
    setState(() {
      _serverUrlError = null;
      _serverUrl.text = ref.read(settingsControllerProvider).apiBaseUrl;
    });
    messenger.showSnackBar(SnackBar(content: Text(l10n.settingsServerReset)));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final settings = ref.watch(settingsControllerProvider);
    final controller = ref.read(settingsControllerProvider.notifier);
    final signedIn = ref.watch(authControllerProvider.select((s) => s?.displayName));
    return Scaffold(
      appBar: AppBar(title: Text(l10n.settingsTitle)),
      body: PageBody(
        children: <Widget>[
          SectionHeader(l10n.settingsAppearance),
          SegmentedButton<ThemeMode>(
            segments: <ButtonSegment<ThemeMode>>[
              ButtonSegment<ThemeMode>(
                value: ThemeMode.system,
                icon: const Icon(Icons.brightness_auto_outlined),
                label: Text(l10n.themeSystem),
              ),
              ButtonSegment<ThemeMode>(
                value: ThemeMode.light,
                icon: const Icon(Icons.light_mode_outlined),
                label: Text(l10n.themeLight),
              ),
              ButtonSegment<ThemeMode>(
                value: ThemeMode.dark,
                icon: const Icon(Icons.dark_mode_outlined),
                label: Text(l10n.themeDark),
              ),
            ],
            selected: <ThemeMode>{settings.themeMode},
            onSelectionChanged: (selection) => controller.setThemeMode(selection.single),
          ),
          SectionHeader(l10n.settingsLanguage),
          SegmentedButton<String>(
            segments: <ButtonSegment<String>>[
              ButtonSegment<String>(value: 'system', label: Text(l10n.languageSystem)),
              ButtonSegment<String>(value: 'en', label: Text(l10n.languageEnglish)),
              ButtonSegment<String>(value: 'bn', label: Text(l10n.languageBangla)),
            ],
            selected: <String>{settings.localeCode ?? 'system'},
            onSelectionChanged: (selection) {
              final code = selection.single;
              controller.setLocaleCode(code == 'system' ? null : code);
            },
          ),
          SectionHeader(l10n.settingsServer),
          TextField(
            controller: _serverUrl,
            keyboardType: TextInputType.url,
            autocorrect: false,
            onSubmitted: (_) => _saveServerUrl(),
            decoration: InputDecoration(
              labelText: l10n.settingsServerLabel,
              helperText: l10n.settingsServerHelp,
              helperMaxLines: 3,
              errorText: _serverUrlError,
              errorMaxLines: 3,
            ),
          ),
          const SizedBox(height: AppSpacing.md),
          Wrap(
            spacing: AppSpacing.sm,
            runSpacing: AppSpacing.sm,
            children: <Widget>[
              FilledButton(onPressed: _saveServerUrl, child: Text(l10n.settingsSave)),
              OutlinedButton(
                onPressed: settings.isCustomApiBaseUrl ? _resetServerUrl : null,
                child: Text(l10n.settingsReset),
              ),
              TextButton.icon(
                onPressed: () => context.push(AppRoutes.serverStatus),
                icon: const Icon(Icons.dns_outlined),
                label: Text(l10n.settingsCheckServer),
              ),
            ],
          ),
          SectionHeader(l10n.accountTitle),
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.person_outline),
            title: Text(
              signedIn == null ? l10n.accountSignedOut : l10n.practiceSignedInAs(signedIn),
            ),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => context.push(signedIn == null ? AppRoutes.signIn : AppRoutes.account),
          ),
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.admin_panel_settings_outlined),
            title: Text(l10n.staffTitle),
            subtitle: Text(l10n.staffSettingsHint),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => context.push(AppRoutes.staff),
          ),
          SectionHeader(l10n.settingsAbout),
          Text(l10n.appTitle, style: Theme.of(context).textTheme.titleSmall),
          Text(l10n.settingsVersion(AppConfig.appVersion)),
          const SizedBox(height: AppSpacing.sm),
          Text(l10n.disclaimerIndependent, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
  }
}
