/// Strict, typed access to decoded JSON. Any unexpected shape throws a
/// [FormatException], which callers convert into an InvalidResponseFailure.
class JsonReader {
  JsonReader(this._json, this._context);

  factory JsonReader.from(Object? value, String context) {
    if (value is Map<String, Object?>) {
      return JsonReader(value, context);
    }
    throw FormatException('Expected a JSON object for $context');
  }

  final Map<String, Object?> _json;
  final String _context;

  String string(String key) => _required<String>(key);
  String? optionalString(String key) => _optional<String>(key);
  int integer(String key) => _required<int>(key);
  int? optionalInteger(String key) => _optional<int>(key);
  bool boolean(String key) => _required<bool>(key);

  List<String> stringList(String key) {
    final raw = _required<List<Object?>>(key);
    final result = <String>[];
    for (final item in raw) {
      if (item is! String) {
        throw FormatException('List "$key" in $_context must contain strings');
      }
      result.add(item);
    }
    return result;
  }

  List<T> objectList<T>(String key, T Function(JsonReader reader) parse) {
    final raw = _required<List<Object?>>(key);
    final result = <T>[];
    for (var i = 0; i < raw.length; i++) {
      result.add(parse(JsonReader.from(raw[i], '$_context.$key[$i]')));
    }
    return result;
  }

  /// A JSON object whose values are themselves objects, e.g. `{"database": {...}}`.
  Map<String, JsonReader> objectMap(String key) {
    final raw = _required<Map<String, Object?>>(key);
    return <String, JsonReader>{
      for (final entry in raw.entries)
        entry.key: JsonReader.from(entry.value, '$_context.$key.${entry.key}'),
    };
  }

  /// Any JSON value (or null), for free-form fields such as a learner's answer.
  Object? raw(String key) => _json[key];

  /// A JSON object kept as a map, for free-form objects such as answer keys.
  Map<String, Object?> rawObject(String key) => _required<Map<String, Object?>>(key);

  JsonReader object(String key) => JsonReader.from(_json[key], '$_context.$key');

  JsonReader? optionalObject(String key) {
    final value = _json[key];
    if (value == null) {
      return null;
    }
    return JsonReader.from(value, '$_context.$key');
  }

  T _required<T>(String key) {
    final value = _json[key];
    if (value is T) {
      return value;
    }
    throw FormatException('Field "$key" in $_context is missing or has the wrong type');
  }

  T? _optional<T>(String key) {
    final value = _json[key];
    if (value is T) {
      return value;
    }
    if (value == null) {
      return null;
    }
    throw FormatException('Field "$key" in $_context has the wrong type');
  }
}
