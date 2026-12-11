import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/localization/l10n.dart';
import 'package:student_app/features/practice/presentation/attempt_screen.dart';

Future<void> _pump(WidgetTester tester, Widget child) {
  return tester.pumpWidget(
    MaterialApp(
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    ),
  );
}

void main() {
  testWidgets('shows the time left on a timed attempt', (tester) async {
    var expired = 0;
    await _pump(
      tester,
      AttemptCountdown(
        deadline: DateTime.now().add(const Duration(minutes: 2)),
        onExpired: () => expired++,
      ),
    );
    expect(find.textContaining(RegExp(r'^Time left: 0[12]:\d\d$')), findsOneWidget);
    expect(find.textContaining('Time ends at'), findsOneWidget);
    await tester.pump(const Duration(seconds: 1));
    expect(expired, 0);
  });

  testWidgets('reports expiry once when the deadline has passed', (tester) async {
    var expired = 0;
    await _pump(
      tester,
      AttemptCountdown(
        deadline: DateTime.now().subtract(const Duration(seconds: 1)),
        onExpired: () => expired++,
      ),
    );
    expect(find.text('Time left: 00:00'), findsOneWidget);
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
    expect(expired, 1);
  });
}
