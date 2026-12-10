import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';

/// No AI provider is connected in Phase 1.1, so there is no chat input:
/// a text box that sends nothing would be a fake control.
class TutorScreen extends StatelessWidget {
  const TutorScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.tutorTitle), actions: const <Widget>[SettingsButton()]),
      body: MessageView(
        icon: Icons.forum_outlined,
        title: l10n.tutorUnavailableTitle,
        body: l10n.tutorUnavailableBody,
      ),
    );
  }
}
