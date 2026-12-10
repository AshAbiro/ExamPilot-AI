/// Route paths. Shell branches (bottom bar / rail) come first, in order.
abstract final class AppRoutes {
  static const String home = '/home';
  static const String exams = '/exams';
  static const String practice = '/practice';
  static const String tutor = '/tutor';
  static const String progress = '/progress';
  static const String settings = '/settings';
  static const String serverStatus = '/status';

  static String examDetail(String slug) => '$exams/${Uri.encodeComponent(slug)}';
}
