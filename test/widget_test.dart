// 작업일 2026-12-10 · 작업자 최현준

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:project/app/demo_data.dart';
import 'package:project/main.dart';

Future<void> tapText(WidgetTester tester, String label) async {
  final target = find.text(label).last;
  await Scrollable.ensureVisible(tester.element(target), alignment: .5);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

Future<void> openMap(WidgetTester tester) async {
  await tester.pumpWidget(const MyApp());
  await tester.pumpAndSettle();
  await tapText(tester, '시작하기');
}

void main() {
  testWidgets('map preview and 0-bike relocation request', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final semantics = tester.ensureSemantics();
    await openMap(tester);
    expect(find.text('마곡 따릉이'), findsOneWidget);
    expect(find.text('현재 대여 가능 64대 · 대여소 7곳'), findsOneWidget);
    await tapText(tester, '대여소 상세 보기');
    expect(find.text('마곡역 7번출구'), findsOneWidget);
    expect(find.text('재배치 요청'), findsNothing);
    await tapText(tester, '지도 돌아가기');
    final pin = find.bySemanticsLabel('LG사이언스파크, 0대');
    await tester.tap(pin);
    semantics.dispose();
    await tester.pumpAndSettle();
    await tapText(tester, '대여소 상세 보기');
    expect(find.text('1시간 후 0대가 예상돼요.'), findsOneWidget);
    await tapText(tester, '재배치 요청');
    await tapText(tester, '재배치 요청 접수');
    expect(find.text('재배치 요청을 접수했어요'), findsOneWidget);
  });

  testWidgets('support validation, admin reply, stats and logout', (
    tester,
  ) async {
    await openMap(tester);
    await tapText(tester, '문의');
    await tapText(tester, '문의 등록');
    expect(find.text('문의 유형을 선택해 주세요.'), findsOneWidget);
    await tester.tap(find.byType(DropdownButtonFormField<String>));
    await tester.pumpAndSettle();
    await tapText(tester, '예측 문의');
    await tester.enterText(find.byType(TextFormField).at(0), '테스트 문의');
    await tester.enterText(
      find.byType(TextFormField).at(1),
      '예측 시각을 확인하고 싶어요.',
    );
    await tapText(tester, '문의 등록');
    expect(find.text('문의가 접수됐어요'), findsOneWidget);

    await tapText(tester, '관리자');
    await tester.enterText(find.byType(TextFormField).at(0), 'demo');
    await tester.enterText(find.byType(TextFormField).at(1), 'wrong');
    await tapText(tester, '관리자로 로그인');
    expect(find.text('아이디와 비밀번호를 다시 확인해 주세요.'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField).at(1), 'demo1234');
    await tapText(tester, '관리자로 로그인');
    expect(find.text('운영 대시보드'), findsOneWidget);
    expect(find.text('64대'), findsOneWidget);
    expect(find.text('65대'), findsOneWidget);
    await tapText(tester, '통계');
    for (final metric in ['1.57대', '1.65대', '100%', '0.92']) {
      expect(find.text(metric), findsOneWidget);
    }
    await tapText(tester, '문의 관리');
    expect(find.text('미답변 2건'), findsOneWidget);
    final card = find
        .ancestor(of: find.text('테스트 문의'), matching: find.byType(Column))
        .first;
    await tester.tap(
      find.descendant(of: card, matching: find.text('상세 및 답변  ›')),
    );
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byType(TextFormField),
      '기준 시각은 상세에서 확인할 수 있습니다.',
    );
    await tapText(tester, '답변 보내기');
    expect(find.text('미답변 1건'), findsOneWidget);
    await tapText(tester, '로그아웃');
    expect(find.text('마곡 따릉이'), findsOneWidget);
    await tapText(tester, '관리자');
    expect(find.text('관리자 로그인'), findsOneWidget);
  });

  testWidgets('admin deep link requires authentication', (tester) async {
    tester.platformDispatcher.defaultRouteNameTestValue = '/admin/stats';
    addTearDown(tester.platformDispatcher.clearDefaultRouteNameTestValue);
    await tester.pumpWidget(const MyApp());
    await tester.pumpAndSettle();
    expect(find.text('관리자 로그인'), findsOneWidget);
    expect(find.text('예측 통계'), findsNothing);
    await tester.enterText(find.byType(TextFormField).at(0), 'demo');
    await tester.enterText(find.byType(TextFormField).at(1), 'demo1234');
    await tapText(tester, '관리자로 로그인');
    expect(find.text('예측 통계'), findsOneWidget);
  });

  testWidgets('failed inquiry preserves input and retries the same request', (
    tester,
  ) async {
    final repository = _FailOnceRepository();
    tester.platformDispatcher.defaultRouteNameTestValue = '/support/new';
    addTearDown(tester.platformDispatcher.clearDefaultRouteNameTestValue);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [ticketRepository.overrideWithValue(repository)],
        child: const MyApp(),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownButtonFormField<String>));
    await tester.pumpAndSettle();
    await tapText(tester, '기타');
    await tester.enterText(find.byType(TextFormField).at(0), '재시도 제목');
    await tester.enterText(find.byType(TextFormField).at(1), '재시도 내용');
    final button = find.text('문의 등록');
    await Scrollable.ensureVisible(tester.element(button), alignment: .5);
    await tester.tap(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(repository.attempts, hasLength(1));
    expect(find.text('재시도 내용'), findsOneWidget);
    expect(find.text('문의가 저장되지 않았어요. 다시 시도해 주세요.'), findsOneWidget);
    expect(find.text('문의가 접수됐어요'), findsNothing);
    await tapText(tester, '문의 등록');
    expect(repository.attempts, hasLength(2));
    expect(repository.attempts.first, repository.attempts.last);
    expect(find.text('문의가 접수됐어요'), findsOneWidget);
  });

  for (final (width, scale) in [(320.0, 2.0), (390.0, 1.0), (600.0, 1.0)]) {
    testWidgets('map layout at width $width and text scale $scale', (
      tester,
    ) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 844);
      tester.platformDispatcher.textScaleFactorTestValue = scale;
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await openMap(tester);
      expect(tester.takeException(), isNull);
      await tapText(tester, '대여소 상세 보기');
      expect(tester.takeException(), isNull);
    });
  }
}

class _FailOnceRepository extends DemoRepository {
  _FailOnceRepository() : super(enabled: true);

  final attempts = <String>[];

  @override
  Future<Ticket> create({
    required String requestId,
    required String type,
    required String title,
    required String body,
    String? email,
    String? stationId,
  }) async {
    attempts.add(requestId);
    if (attempts.length == 1) {
      await Future<void>.delayed(const Duration(milliseconds: 250));
      throw StateError('temporary failure');
    }
    return super.create(
      requestId: requestId,
      type: type,
      title: title,
      body: body,
      email: email,
      stationId: stationId,
    );
  }
}
