import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';

/// Progress is empty until practice exists. No placeholder scores are shown.
class ProgressScreen extends StatelessWidget {
  const ProgressScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.progressTitle), actions: const <Widget>[SettingsButton()]),
      body: MessageView(
        icon: Icons.insights_outlined,
        title: l10n.progressEmptyTitle,
        body: l10n.progressEmptyBody,
      ),
    );
  }
}
