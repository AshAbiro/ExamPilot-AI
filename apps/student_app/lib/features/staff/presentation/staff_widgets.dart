import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../shared/widgets/state_views.dart';

String staffFailureText(BuildContext context, Object error) {
  final description = describeFailure(context, error);
  return description.body ?? description.title;
}

void showStaffFailure(BuildContext context, AppFailure failure) =>
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(staffFailureText(context, failure))));

/// Asks for a written reason. Pops with the text, or null on cancel. The
/// dialog owns its controller, so it outlives the closing animation.
class _ReasonDialog extends StatefulWidget {
  const _ReasonDialog({required this.title, required this.label, required this.minLength});

  final String title;
  final String label;
  final int minLength;

  @override
  State<_ReasonDialog> createState() => _ReasonDialogState();
}

class _ReasonDialogState extends State<_ReasonDialog> {
  final TextEditingController _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final valid = _reason.text.trim().length >= widget.minLength;
    return AlertDialog(
      title: Text(widget.title),
      content: TextField(
        controller: _reason,
        maxLength: 500,
        maxLines: 3,
        decoration: InputDecoration(labelText: widget.label),
        onChanged: (_) => setState(() {}),
      ),
      actions: <Widget>[
        TextButton(onPressed: () => Navigator.of(context).pop(), child: Text(l10n.cancel)),
        FilledButton(
          onPressed: valid ? () => Navigator.of(context).pop(_reason.text.trim()) : null,
          child: Text(l10n.staffConfirm),
        ),
      ],
    );
  }
}

Future<String?> askStaffReason(
  BuildContext context, {
  required String title,
  required int minLength,
}) => showDialog<String>(
  context: context,
  builder: (_) =>
      _ReasonDialog(title: title, label: context.l10n.staffReasonLabel, minLength: minLength),
);
