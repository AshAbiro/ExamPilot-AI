import 'dart:convert';

import 'package:dio/dio.dart';

/// JSON shaped like the server's `/api/v1/auth/*` and `/api/v1/attempts` responses.
Map<String, Object?> tokenJson({String access = 'access-1', String refresh = 'refresh-1'}) {
  return <String, Object?>{
    'token_type': 'bearer',
    'access_token': access,
    'access_expires_at': '2026-12-11T10:00:00Z',
    'refresh_token': refresh,
    'refresh_expires_at': '2027-01-10T10:00:00Z',
    'user': <String, Object?>{
      'id': '00000000-0000-0000-0000-000000000001',
      'email': 'learner@example.org',
      'display_name': 'Rumi',
      'role': 'learner',
      'created_at': '2026-12-11T08:00:00Z',
    },
  };
}

Map<String, Object?> choiceItemJson({
  bool locked = false,
  Object? response,
  Map<String, Object?>? feedback,
}) {
  return <String, Object?>{
    'position': 1,
    'question_id': '00000000-0000-0000-0000-0000000000a1',
    'question_type': 'multiple_choice',
    'prompt': "Which word means 'very large'?",
    'options': <Map<String, Object?>>[
      <String, Object?>{'key': 'A', 'text': 'tiny'},
      <String, Object?>{'key': 'B', 'text': 'enormous'},
    ],
    'match_items': <String>[],
    'points': 1,
    'language': 'en',
    'origin': 'original',
    'passage_id': null,
    'response': response,
    'answered_at': response == null ? null : '2026-12-11T08:05:00Z',
    'locked': locked,
    'feedback': feedback,
  };
}

Map<String, Object?> attemptJson({
  String id = 'attempt-1',
  String mode = 'practice',
  String status = 'in_progress',
  List<Map<String, Object?>>? items,
  String? scorePoints,
}) {
  final list = items ?? <Map<String, Object?>>[choiceItemJson()];
  return <String, Object?>{
    'id': id,
    'mode': mode,
    'status': status,
    'question_count': list.length,
    'max_points': list.length,
    'started_at': '2026-12-11T08:00:00Z',
    'deadline_at': null,
    'submitted_at': status == 'submitted' ? '2026-12-11T08:10:00Z' : null,
    'auto_submitted': false,
    'answered_count': list.where((i) => i['response'] != null).length,
    'score_points': scorePoints,
    'correct_count': scorePoints == null ? null : 1,
    'score_notice': 'Practice score on ExamPilot questions.',
    'passages': <Object?>[],
    'items': list,
  };
}

/// The JSON body a request was sent with.
Map<String, Object?> requestBody(RequestOptions request) {
  final data = request.data;
  return data is String ? jsonDecode(data) as Map<String, Object?> : <String, Object?>{};
}
