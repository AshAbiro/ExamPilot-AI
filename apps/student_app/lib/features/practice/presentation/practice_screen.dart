import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';

/// Practice arrives in a later phase. The screen states that plainly instead
/// of showing sample questions or controls that do nothing.
class PracticeScreen extends StatelessWidget {
  const PracticeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.practiceTitle), actions: const <Widget>[SettingsButton()]),
      body: MessageView(
        icon: Icons.edit_note_outlined,
        title: l10n.practiceUnavailableTitle,
        body: l10n.practiceUnavailableBody,
      ),
    );
  }
}
