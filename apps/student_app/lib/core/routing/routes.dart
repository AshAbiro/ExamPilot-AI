/// Route paths. Shell branches (bottom bar / rail) come first, in order.
abstract final class AppRoutes {
  static const String home = '/home';
  static const String exams = '/exams';
  static const String practice = '/practice';
  static const String tutor = '/tutor';
  static const String progress = '/progress';
  static const String settings = '/settings';
  static const String serverStatus = '/status';
  static const String resources = '/resources';
  static const String sources = '/sources';
  static const String signIn = '/sign-in';
  static const String account = '/account';
  static const String staff = '/staff';

  static String attempt(String id) => '$practice/attempts/${Uri.encodeComponent(id)}';
  static const String writing = '$practice/writing';
  static String writingResponse(String id) => '$writing/${Uri.encodeComponent(id)}';
  static String examDetail(String slug) => '$exams/${Uri.encodeComponent(slug)}';
  static String resourceDetail(String id) => '$resources/${Uri.encodeComponent(id)}';
  static String sourceDetail(String slug) => '$sources/${Uri.encodeComponent(slug)}';
  static String sourceResources(String slug) => '$sources/${Uri.encodeComponent(slug)}/resources';
}
