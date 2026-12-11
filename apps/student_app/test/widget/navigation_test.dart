import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/test_app.dart';

void main() {
  testWidgets('phones use a bottom navigation bar with five destinations', (tester) async {
    await pumpTestApp(tester, handler: noNetwork);

    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.byType(NavigationRail), findsNothing);
    expect(find.byType(NavigationDestination), findsNWidgets(5));
    expect(find.text('Welcome to ExamPilot AI'), findsOneWidget);
  });

  testWidgets('tablets use a compact navigation rail', (tester) async {
    await pumpTestApp(tester, handler: noNetwork, size: tabletSize);

    final rail = tester.widget<NavigationRail>(find.byType(NavigationRail));
    expect(rail.extended, isFalse);
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets('desktop windows use an extended navigation rail', (tester) async {
    await pumpTestApp(tester, handler: noNetwork, size: desktopSize);

    final rail = tester.widget<NavigationRail>(find.byType(NavigationRail));
    expect(rail.extended, isTrue);
  });

  testWidgets('placeholder features say they are unavailable and offer no fake actions', (
    tester,
  ) async {
    await pumpTestApp(tester, handler: noNetwork);

    await tester.tap(find.text('Practice'));
    await tester.pumpAndSettle();
    // Practice needs an account; signed out, it only offers sign-in.
    expect(find.text('Sign in to practise'), findsOneWidget);

    await tester.tap(find.text('AI Tutor'));
    await tester.pumpAndSettle();
    // The tutor needs an account; signed out, it only offers sign-in.
    expect(
      find.text('Sign in to ask the AI tutor about questions you have already answered.'),
      findsOneWidget,
    );
    expect(find.byType(TextField), findsNothing);

    await tester.tap(find.text('Progress'));
    await tester.pumpAndSettle();
    expect(find.text('No progress yet'), findsOneWidget);
    // No invented scores or percentages.
    expect(find.textContaining('%'), findsNothing);
  });

  testWidgets('the home screen shows the independence disclaimer', (tester) async {
    await pumpTestApp(tester, handler: noNetwork);

    expect(find.textContaining('not affiliated with or endorsed by'), findsOneWidget);
  });

  testWidgets('Bangla locale translates navigation labels', (tester) async {
    await pumpTestApp(
      tester,
      handler: noNetwork,
      preferences: const <String, Object>{'settings.locale': 'bn'},
    );

    expect(find.text('হোম'), findsOneWidget);
    expect(find.text('পরীক্ষা'), findsOneWidget);
  });

  testWidgets('unknown routes show a not-found page', (tester) async {
    await pumpTestApp(tester, handler: noNetwork, initialLocation: '/does-not-exist');

    expect(find.text('This page does not exist.'), findsOneWidget);
    await tester.tap(find.text('Go to Home'));
    await tester.pumpAndSettle();
    expect(find.text('Welcome to ExamPilot AI'), findsOneWidget);
  });

  testWidgets('settings opens from the app bar and switches theme', (tester) async {
    await pumpTestApp(tester, handler: noNetwork);

    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    expect(find.text('Appearance'), findsOneWidget);

    await tester.tap(find.text('Dark'));
    await tester.pumpAndSettle();
    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.themeMode, ThemeMode.dark);
  });

  testWidgets('settings rejects an invalid server address', (tester) async {
    await pumpTestApp(tester, handler: noNetwork, initialLocation: AppRoutes.settings);

    await tester.enterText(find.byType(TextField), 'not a url');
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();

    expect(find.textContaining('Enter a full http://'), findsOneWidget);
  });
}
