import '../../../core/network/json_reader.dart';

/// A signed-in learner. Tokens are kept in memory only: the app never writes
/// them to disk, so signing in is needed again after the app restarts.
class AuthSession {
  const AuthSession({
    required this.accessToken,
    required this.refreshToken,
    required this.email,
    required this.displayName,
  });

  factory AuthSession.fromJson(Object? json) {
    final reader = JsonReader.from(json, 'token response');
    final user = reader.optionalObject('user');
    if (user == null) {
      throw const FormatException('Field "user" in token response is missing');
    }
    return AuthSession(
      accessToken: reader.string('access_token'),
      refreshToken: reader.string('refresh_token'),
      email: user.string('email'),
      displayName: user.string('display_name'),
    );
  }

  final String accessToken;
  final String refreshToken;
  final String email;
  final String displayName;
}
