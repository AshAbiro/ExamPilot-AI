import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/app_shell.dart';
import '../../features/account/presentation/account_screen.dart';
import '../../features/account/presentation/sign_in_screen.dart';
import '../../features/ai_tutor/presentation/tutor_screen.dart';
import '../../features/backend_status/presentation/server_status_screen.dart';
import '../../features/exams/presentation/exam_detail_screen.dart';
import '../../features/exams/presentation/exams_screen.dart';
import '../../features/home/presentation/home_screen.dart';
import '../../features/practice/presentation/attempt_screen.dart';
import '../../features/practice/presentation/practice_screen.dart';
import '../../features/progress/presentation/progress_screen.dart';
import '../../features/resources/presentation/resource_detail_screen.dart';
import '../../features/resources/presentation/resources_screen.dart';
import '../../features/resources/presentation/source_detail_screen.dart';
import '../../features/resources/presentation/sources_screen.dart';
import '../../features/settings/presentation/settings_screen.dart';
import '../../features/staff/presentation/staff_screen.dart';
import '../../features/writing/presentation/writing_editor_screen.dart';
import '../../features/writing/presentation/writing_screen.dart';
import '../../shared/widgets/not_found_screen.dart';
import 'routes.dart';

GoRouter buildAppRouter({String initialLocation = AppRoutes.home}) {
  return GoRouter(
    initialLocation: initialLocation,
    routes: <RouteBase>[
      GoRoute(path: '/', redirect: (context, state) => AppRoutes.home),
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) => AppShell(navigationShell: navigationShell),
        branches: <StatefulShellBranch>[
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(path: AppRoutes.home, builder: (context, state) => const HomeScreen()),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(
                path: AppRoutes.exams,
                builder: (context, state) => const ExamsScreen(),
                routes: <RouteBase>[
                  GoRoute(
                    path: ':slug',
                    builder: (context, state) =>
                        ExamDetailScreen(slug: state.pathParameters['slug']!),
                  ),
                ],
              ),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(
                path: AppRoutes.practice,
                builder: (context, state) => const PracticeScreen(),
                routes: <RouteBase>[
                  GoRoute(
                    path: 'attempts/:id',
                    builder: (context, state) =>
                        AttemptScreen(attemptId: state.pathParameters['id']!),
                  ),
                  GoRoute(
                    path: 'writing',
                    builder: (context, state) => const WritingScreen(),
                    routes: <RouteBase>[
                      GoRoute(
                        path: ':id',
                        builder: (context, state) =>
                            WritingEditorScreen(submissionId: state.pathParameters['id']!),
                      ),
                    ],
                  ),
                ],
              ),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(path: AppRoutes.tutor, builder: (context, state) => const TutorScreen()),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(
                path: AppRoutes.progress,
                builder: (context, state) => const ProgressScreen(),
              ),
            ],
          ),
        ],
      ),
      GoRoute(path: AppRoutes.settings, builder: (context, state) => const SettingsScreen()),
      GoRoute(path: AppRoutes.signIn, builder: (context, state) => const SignInScreen()),
      GoRoute(path: AppRoutes.account, builder: (context, state) => const AccountScreen()),
      GoRoute(path: AppRoutes.staff, builder: (context, state) => const StaffScreen()),
      GoRoute(
        path: AppRoutes.serverStatus,
        builder: (context, state) => const ServerStatusScreen(),
      ),
      GoRoute(
        path: AppRoutes.resources,
        builder: (context, state) => const ResourcesScreen(),
        routes: <RouteBase>[
          GoRoute(
            path: ':id',
            builder: (context, state) => ResourceDetailScreen(id: state.pathParameters['id']!),
          ),
        ],
      ),
      GoRoute(
        path: AppRoutes.sources,
        builder: (context, state) => const SourcesScreen(),
        routes: <RouteBase>[
          GoRoute(
            path: ':slug',
            builder: (context, state) => SourceDetailScreen(slug: state.pathParameters['slug']!),
            routes: <RouteBase>[
              GoRoute(
                path: 'resources',
                builder: (context, state) =>
                    ResourcesScreen(sourceSlug: state.pathParameters['slug']),
              ),
            ],
          ),
        ],
      ),
    ],
    errorBuilder: (context, state) => const NotFoundScreen(),
  );
}

final appRouterProvider = Provider<GoRouter>((ref) {
  final router = buildAppRouter();
  ref.onDispose(router.dispose);
  return router;
});

/// Navigation destinations of the shell, in branch order.
enum ShellDestination {
  home(Icons.home_outlined, Icons.home),
  exams(Icons.school_outlined, Icons.school),
  practice(Icons.edit_note_outlined, Icons.edit_note),
  tutor(Icons.forum_outlined, Icons.forum),
  progress(Icons.insights_outlined, Icons.insights);

  const ShellDestination(this.icon, this.selectedIcon);

  final IconData icon;
  final IconData selectedIcon;
}
