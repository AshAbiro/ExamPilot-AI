import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../core/localization/l10n.dart';
import '../core/routing/app_router.dart';
import '../core/theme/tokens.dart';

/// Adaptive navigation: bottom bar on compact screens, a rail on medium
/// screens and an extended (labelled) rail on large desktop windows.
class AppShell extends StatelessWidget {
  const AppShell({required this.navigationShell, super.key});

  final StatefulNavigationShell navigationShell;

  void _select(int index) {
    // Tapping the current destination returns to its first page.
    navigationShell.goBranch(index, initialLocation: index == navigationShell.currentIndex);
  }

  String _label(AppLocalizations l10n, ShellDestination destination) => switch (destination) {
    ShellDestination.home => l10n.navHome,
    ShellDestination.exams => l10n.navExams,
    ShellDestination.practice => l10n.navPractice,
    ShellDestination.tutor => l10n.navTutor,
    ShellDestination.progress => l10n.navProgress,
  };

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return LayoutBuilder(
      builder: (context, constraints) {
        final width = constraints.maxWidth;
        if (width < AppBreakpoints.compact) {
          return Scaffold(
            body: navigationShell,
            bottomNavigationBar: NavigationBar(
              selectedIndex: navigationShell.currentIndex,
              onDestinationSelected: _select,
              destinations: <Widget>[
                for (final destination in ShellDestination.values)
                  NavigationDestination(
                    icon: Icon(destination.icon),
                    selectedIcon: Icon(destination.selectedIcon),
                    label: _label(l10n, destination),
                  ),
              ],
            ),
          );
        }
        final extended = width >= AppBreakpoints.expanded;
        return Scaffold(
          body: Row(
            children: <Widget>[
              SafeArea(
                child: NavigationRail(
                  extended: extended,
                  labelType: extended ? NavigationRailLabelType.none : NavigationRailLabelType.all,
                  selectedIndex: navigationShell.currentIndex,
                  onDestinationSelected: _select,
                  destinations: <NavigationRailDestination>[
                    for (final destination in ShellDestination.values)
                      NavigationRailDestination(
                        icon: Icon(destination.icon),
                        selectedIcon: Icon(destination.selectedIcon),
                        label: Text(_label(l10n, destination)),
                      ),
                  ],
                ),
              ),
              const VerticalDivider(width: 1, thickness: 1),
              Expanded(child: navigationShell),
            ],
          ),
        );
      },
    );
  }
}
