import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/fake_http.dart';
import '../support/fixtures.dart';
import '../support/practice_fixtures.dart';
import '../support/test_app.dart';

Map<String, Object?> _question(String id, String prompt) => <String, Object?>{
  'id': id,
  'language': 'en',
  'origin': 'original',
  'source_resource_id': null,
  'source_reference': null,
  'ai_model': null,
  'ai_prompt_version': null,
  'status': 'pending_review',
  'created_by': 'alice',
  'reviewed_by': null,
  'reviewed_at': null,
  'review_notes': null,
  'question_type': 'multiple_choice',
  'prompt': prompt,
  'answer_spec': <String, Object?>{
    'correct': <String>['B'],
  },
  'explanation': "'Enormous' means very large.",
  'difficulty': 3,
  'points': 1,
  'exam_id': null,
  'subject_id': null,
  'topic_id': null,
  'section_slug': null,
  'passage_id': null,
  'version': 1,
  'supersedes_id': null,
  'options': <Map<String, Object?>>[
    <String, Object?>{'key': 'A', 'text': 'tiny', 'position': 1},
    <String, Object?>{'key': 'B', 'text': 'enormous', 'position': 2},
  ],
};

Future<void> _enterToken(WidgetTester tester) async {
  await tester.enterText(find.widgetWithText(TextField, 'Staff token'), 'staff-secret');
  await tester.tap(find.widgetWithText(FilledButton, 'Continue'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('staff tools open from settings and report a disabled API honestly', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.settings,
      handler: (request) => switch (request.uri.path) {
        '/api/v1/admin/me' => errorEnvelope(404, 'not_found', 'Not found.'),
        _ => throw StateError('Unexpected request to ${request.uri}'),
      },
    );
    final tile = find.text('Staff tools');
    await tester.ensureVisible(tile);
    await tester.tap(tile);
    await tester.pumpAndSettle();

    await _enterToken(tester);

    expect(find.text('The administrative API is not enabled on this server.'), findsOneWidget);
    expect(find.text('Review'), findsNothing);
  });

  testWidgets('reviewers reject with a reason and approve from the queue', (tester) async {
    final decisions = <String, Map<String, Object?>>{};
    var pending = <Map<String, Object?>>[
      _question('q-1', 'Which word means very small?'),
      _question('q-2', 'Which word means very large?'),
    ];
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.staff,
      handler: (request) {
        final path = request.uri.path;
        if (path == '/api/v1/admin/me') {
          expect(request.headers['Authorization'], 'Bearer staff-secret');
          return FakeResponse.json(200, <String, Object?>{'name': 'editor', 'role': 'reviewer'});
        }
        if (path == '/api/v1/admin/questions') {
          expect(request.uri.queryParameters['status'], 'pending_review');
          return FakeResponse.json(200, pageJson(pending));
        }
        final review = RegExp(r'^/api/v1/admin/questions/(q-\d)/review$').firstMatch(path);
        if (review != null) {
          final id = review.group(1)!;
          decisions[id] = requestBody(request);
          pending = pending.where((q) => q['id'] != id).toList();
          return FakeResponse.json(200, _question(id, 'reviewed'));
        }
        throw StateError('Unexpected request to ${request.method} ${request.uri}');
      },
    );

    await _enterToken(tester);
    expect(find.text('Signed in as editor (reviewer)'), findsOneWidget);
    expect(find.text('2 questions are waiting for review'), findsOneWidget);
    expect(find.text('Correct answer: B'), findsNWidgets(2));

    final reject = find.widgetWithText(OutlinedButton, 'Reject').first;
    await tester.ensureVisible(reject);
    await tester.pumpAndSettle();
    await tester.tap(reject);
    await tester.pumpAndSettle();
    final confirm = find.widgetWithText(FilledButton, 'Confirm');
    expect(tester.widget<FilledButton>(confirm).onPressed, isNull); // a reason is required
    await tester.enterText(find.widgetWithText(TextField, 'Reason'), 'Two options are correct.');
    await tester.pump();
    await tester.tap(confirm);
    await tester.pumpAndSettle();
    expect(decisions['q-1'], <String, Object?>{
      'approve': false,
      'notes': 'Two options are correct.',
    });
    expect(find.text('1 question is waiting for review'), findsOneWidget);

    await tester.pump(const Duration(seconds: 5)); // let the snack bar go
    await tester.pumpAndSettle();
    final approve = find.widgetWithText(FilledButton, 'Approve');
    await tester.ensureVisible(approve);
    await tester.pumpAndSettle();
    await tester.tap(approve);
    await tester.pumpAndSettle();
    expect(decisions['q-2'], <String, Object?>{'approve': true});
    expect(find.text('Nothing to review'), findsOneWidget);
  });

  testWidgets('admins see real counts and disable a learner with a reason', (tester) async {
    Map<String, Object?>? disabled;
    var status = 'active';
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.staff,
      handler: (request) => switch (request.uri.path) {
        '/api/v1/admin/me' => FakeResponse.json(200, <String, Object?>{
          'name': 'owner',
          'role': 'admin',
        }),
        '/api/v1/admin/questions' => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
        '/api/v1/admin/analytics/overview' => FakeResponse.json(200, <String, Object?>{
          'learners_total': 12,
          'learners_disabled': 1,
          'learners_new_30_days': 5,
          'learners_active_7_days': 4,
          'learners_active_30_days': 9,
          'attempts_started': 30,
          'attempts_submitted': 25,
          'attempts_auto_submitted': 2,
          'submitted_by_mode': <String, Object?>{'practice': 25},
          'questions_by_status': <String, Object?>{'approved': 40},
          'accuracy_percent': '64.5',
          'daily': <Object?>[],
        }),
        '/api/v1/admin/learners' => FakeResponse.json(
          200,
          pageJson(<Map<String, Object?>>[
            <String, Object?>{
              'id': 'u-1',
              'email': 'rumi@example.org',
              'display_name': 'Rumi',
              'status': status,
              'created_at': '2026-12-01T08:00:00Z',
              'last_login_at': null,
              'submitted_attempts': 3,
            },
          ]),
        ),
        '/api/v1/admin/learners/u-1/disable' => () {
          disabled = requestBody(request);
          status = 'disabled';
          return FakeResponse.json(200, <String, Object?>{});
        }(),
        _ => throw StateError('Unexpected request to ${request.method} ${request.uri}'),
      },
    );
    await _enterToken(tester);

    await tester.ensureVisible(find.widgetWithText(Tab, 'Analytics'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(Tab, 'Analytics'));
    await tester.pumpAndSettle();
    expect(find.text('Accuracy on submitted answers: 64.5%'), findsOneWidget);
    expect(find.text('12'), findsOneWidget);
    expect(find.text('40'), findsOneWidget);

    await tester.ensureVisible(find.widgetWithText(Tab, 'Learners'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(Tab, 'Learners'));
    await tester.pumpAndSettle();
    expect(find.textContaining('rumi@example.org · active · 3 submitted attempts'), findsOneWidget);
    await tester.tap(find.widgetWithText(TextButton, 'Disable'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Reason'), 'Shared account');
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, 'Confirm'));
    await tester.pumpAndSettle();

    expect(disabled, <String, Object?>{'reason': 'Shared account'});
    expect(find.textContaining('rumi@example.org · disabled'), findsOneWidget);
    expect(find.widgetWithText(TextButton, 'Enable'), findsOneWidget);
  });

  testWidgets('reviewers give writing feedback with an optional estimated band', (tester) async {
    Map<String, Object?>? sent;
    var queue = <Map<String, Object?>>[
      <String, Object?>{
        'id': 'w-1',
        'task': <String, Object?>{
          'id': 'task-1',
          'title': 'Public transport',
          'prompt': 'Should cities make public transport free?',
          'min_words': 250,
          'suggested_minutes': 40,
          'language': 'en',
          'origin': 'original',
        },
        'body': 'Free transport reduces traffic.',
        'word_count': 4,
        'submitted_at': '2026-12-11T08:30:00Z',
        'feedback': null,
      },
    ];
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.staff,
      handler: (request) => switch (request.uri.path) {
        '/api/v1/admin/me' => FakeResponse.json(200, <String, Object?>{
          'name': 'editor',
          'role': 'reviewer',
        }),
        '/api/v1/admin/questions' => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
        '/api/v1/admin/writing/submissions' => FakeResponse.json(200, pageJson(queue)),
        '/api/v1/admin/writing/submissions/w-1/feedback' => () {
          sent = requestBody(request);
          queue = <Map<String, Object?>>[];
          return FakeResponse.json(201, <String, Object?>{});
        }(),
        _ => throw StateError('Unexpected request to ${request.method} ${request.uri}'),
      },
    );
    await _enterToken(tester);
    await tester.tap(find.widgetWithText(Tab, 'Writing'));
    await tester.pumpAndSettle();
    expect(find.text('Public transport'), findsOneWidget);
    expect(find.text('4 words'), findsOneWidget);

    await tester.tap(find.widgetWithText(TextButton, 'Give feedback'));
    await tester.pumpAndSettle();
    expect(find.text('Free transport reduces traffic.'), findsOneWidget);
    final send = find.widgetWithText(FilledButton, 'Send feedback');
    await tester.ensureVisible(send);
    expect(tester.widget<FilledButton>(send).onPressed, isNull); // overall feedback is required

    await tester.enterText(
      find.widgetWithText(TextField, 'Overall feedback'),
      'Develop your ideas.',
    );
    await tester.enterText(find.widgetWithText(TextField, 'Grammar (optional)'), 'Good control.');
    final band = find.text('No band');
    await tester.ensureVisible(band);
    await tester.tap(band);
    await tester.pumpAndSettle();
    await tester.tap(find.text('5.0').last);
    await tester.pumpAndSettle();
    await tester.ensureVisible(send);
    await tester.tap(send);
    await tester.pumpAndSettle();

    expect(sent, <String, Object?>{
      'overall': 'Develop your ideas.',
      'comments': <String, Object?>{'grammar': 'Good control.'},
      'estimated_band': '5.0',
    });
    expect(find.text('No writing to review'), findsOneWidget);
  });

  testWidgets('reviewers write a passage for review and approve a writing task', (tester) async {
    Map<String, Object?>? created;
    Map<String, Object?>? decision;
    var passages = <Map<String, Object?>>[];
    var tasks = <Map<String, Object?>>[
      <String, Object?>{
        'id': 't-1',
        'title': 'Public transport',
        'prompt': 'Should cities make public transport free?',
        'origin': 'original',
        'created_by': 'alice',
      },
    ];
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.staff,
      handler: (request) => switch ((request.method, request.uri.path)) {
        (_, '/api/v1/admin/me') => FakeResponse.json(200, <String, Object?>{
          'name': 'editor',
          'role': 'reviewer',
        }),
        (_, '/api/v1/admin/questions') => FakeResponse.json(
          200,
          pageJson(<Map<String, Object?>>[]),
        ),
        ('GET', '/api/v1/admin/passages') => FakeResponse.json(200, pageJson(passages)),
        ('POST', '/api/v1/admin/passages') => () {
          created = requestBody(request);
          passages = <Map<String, Object?>>[
            <String, Object?>{
              'id': 'p-1',
              'title': 'Urban trees',
              'body': 'Trees cool cities.',
              'origin': 'original',
              'created_by': 'editor',
            },
          ];
          return FakeResponse.json(201, <String, Object?>{});
        }(),
        ('GET', '/api/v1/admin/writing/tasks') => FakeResponse.json(200, pageJson(tasks)),
        ('POST', '/api/v1/admin/writing/tasks/t-1/review') => () {
          decision = requestBody(request);
          tasks = <Map<String, Object?>>[];
          return FakeResponse.json(200, <String, Object?>{});
        }(),
        _ => throw StateError('Unexpected request to ${request.method} ${request.uri}'),
      },
    );
    await _enterToken(tester);
    final tab = find.widgetWithText(Tab, 'Content');
    await tester.ensureVisible(tab);
    await tester.pumpAndSettle();
    await tester.tap(tab);
    await tester.pumpAndSettle();
    expect(find.text('Nothing is waiting.'), findsOneWidget); // no passages yet
    expect(find.text('Public transport'), findsOneWidget);

    await tester.tap(find.widgetWithText(FilledButton, 'Approve'));
    await tester.pumpAndSettle();
    expect(decision, <String, Object?>{'approve': true});
    expect(find.text('Nothing is waiting.'), findsNWidgets(2));

    await tester.pump(const Duration(seconds: 5)); // let the snack bar go
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(OutlinedButton, 'New passage'));
    await tester.pumpAndSettle();
    final send = find.widgetWithText(FilledButton, 'Send for review');
    expect(tester.widget<FilledButton>(send).onPressed, isNull); // title and text required
    await tester.enterText(find.widgetWithText(TextField, 'Title'), 'Urban trees');
    await tester.enterText(find.widgetWithText(TextField, 'Passage text'), 'Trees cool cities.');
    await tester.pump();
    await tester.ensureVisible(send);
    await tester.tap(send);
    await tester.pumpAndSettle();

    expect(created, <String, Object?>{
      'title': 'Urban trees',
      'body': 'Trees cool cities.',
      'language': 'en',
      'origin': 'original',
    });
    expect(find.text('Urban trees'), findsOneWidget);
    expect(find.text('Written by editor'), findsOneWidget);
  });
}
