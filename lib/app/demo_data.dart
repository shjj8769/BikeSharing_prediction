// 작업일 2026-12-10 · 작업자 최현준

import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

const useDemo = bool.fromEnvironment('BIKE_DEMO', defaultValue: !kReleaseMode);

const bikeApiBaseUrl = String.fromEnvironment('BIKE_API_BASE_URL');
const _forecastHorizons = [60, 120, 180];

String koreanTime(DateTime time) {
  final value = time.toUtc().add(const Duration(hours: 9));
  String pad(int number) => number.toString().padLeft(2, '0');
  return '${value.month}월 ${value.day}일 ${pad(value.hour)}:${pad(value.minute)}';
}

String signed(int value) => value > 0 ? '+$value' : '$value';

class StationSnapshot {
  const StationSnapshot(
    this.stationId,
    this.displayName,
    this.x,
    this.y,
    this.availableCount,
    this.observedAt,
  );

  final String stationId;
  final String displayName;
  final double x;
  final double y;
  final int? availableCount;
  final DateTime? observedAt;
}

class ForecastPoint {
  const ForecastPoint(
    this.stationId,
    this.generatedAt,
    this.targetAt,
    this.horizonMinutes,
    this.predictedAvailableCount, {
    this.isLive = false,
  });

  final String stationId;
  final DateTime generatedAt;
  final DateTime targetAt;
  final int horizonMinutes;
  final int? predictedAvailableCount;
  final bool isLive;

  String get horizonLabel => '${horizonMinutes ~/ 60}시간 후';
}

class Comparison {
  const Comparison(this.station, this.actual, this.prediction);

  final StationSnapshot station;
  final int actual;
  final int prediction;

  int get error => prediction - actual;
}

class Metrics {
  const Metrics(this.rows);

  final List<Comparison> rows;

  int get actual => rows.fold(0, (sum, row) => sum + row.actual);
  int get prediction => rows.fold(0, (sum, row) => sum + row.prediction);
  double get squaredError =>
      rows.fold(0, (sum, row) => sum + row.error * row.error);
  double? get mae => rows.isEmpty
      ? null
      : rows.fold(0, (sum, row) => sum + row.error.abs()) / rows.length;
  double? get rmse => rows.isEmpty ? null : sqrt(squaredError / rows.length);
  double? get withinTwo => rows.isEmpty
      ? null
      : rows.where((row) => row.error.abs() <= 2).length / rows.length;

  double? get rSquared {
    if (rows.length < 2) return null;
    final average = actual / rows.length;
    final variance = rows.fold<double>(
      0,
      (sum, row) => sum + pow(row.actual - average, 2).toDouble(),
    );
    return variance == 0 ? null : 1 - squaredError / variance;
  }
}

class Ticket {
  const Ticket({
    required this.id,
    required this.type,
    required this.title,
    required this.body,
    required this.createdAt,
    this.email,
    this.stationId,
    this.reply,
    this.repliedAt,
  });

  final String id;
  final String type;
  final String title;
  final String body;
  final DateTime createdAt;
  final String? email;
  final String? stationId;
  final String? reply;
  final DateTime? repliedAt;

  bool get answered => reply != null;

  Ticket withReply(String value) => Ticket(
    id: id,
    type: type,
    title: title,
    body: body,
    createdAt: createdAt,
    email: email,
    stationId: stationId,
    reply: value,
    repliedAt: DateTime.now(),
  );
}

abstract interface class StationRepository {
  Future<List<StationSnapshot>> stations();
  Future<List<ForecastPoint>> forecast(String id);
}

abstract interface class TicketRepository {
  Future<List<Ticket>> list();
  Future<Ticket> create({
    required String requestId,
    required String type,
    required String title,
    required String body,
    String? email,
    String? stationId,
  });
  Future<Ticket> reply(String id, String body);
}

abstract interface class AuthRepository {
  Future<bool> session();
  Future<bool> signIn(String user, String password);
  Future<void> signOut();
}

abstract interface class AdminRepository {
  Future<Metrics> comparison(DateTime target, int horizon);
}

final demoObservedAt = DateTime.utc(2026, 12, 10, 0);
final demoComparisonAt = demoObservedAt;
const _stock = [12, 7, 18, 3, 0, 9, 15];
const _predictions = [14, 6, 16, 4, 2, 10, 13];
const _stations = [
  ('1152', '마곡역교차로', .45, .60),
  ('2701', '마곡나루역 5번출구 뒤편', .30, .12),
  ('2728', '마곡나루역 3번 출구', .61, .21),
  ('2733', '마곡 13단지', .87, .75),
  ('2717', 'LG사이언스파크', .18, .47),
  ('5052', '마곡역 7번출구', .64, .70),
  ('5096', '마곡중앙로', .51, .33),
];

class DemoRepository
    implements
        StationRepository,
        TicketRepository,
        AuthRepository,
        AdminRepository {
  DemoRepository({required this.enabled});

  final bool enabled;
  DateTime? _signedInAt;
  int _nextId = 3;
  final _requests = <String, Ticket>{};
  final _tickets = <Ticket>[
    Ticket(
      id: 'M-001',
      type: '대여소 정보',
      title: '마곡역 대여소 위치 문의',
      body: '마곡역 7번출구 대여소 위치를 확인하고 싶어요.',
      createdAt: demoObservedAt,
    ),
    Ticket(
      id: 'M-002',
      type: '서비스 이용',
      title: '예측 기준 시각이 궁금해요',
      body: '수량이 언제 갱신되는지 알고 싶어요.',
      createdAt: demoObservedAt,
      reply: '대여소 상세 화면에서 관측 시각과 예측 기준 시각을 확인할 수 있어요.',
      repliedAt: demoObservedAt,
    ),
  ];

  Future<void> _wait() async {
    await Future<void>.delayed(const Duration(milliseconds: 280));
    if (!enabled) throw StateError('서비스 연결이 설정되어 있지 않아요.');
  }

  List<StationSnapshot> _snapshots() => [
    for (final (index, station) in _stations.indexed)
      StationSnapshot(
        station.$1,
        station.$2,
        station.$3,
        station.$4,
        _stock[index],
        demoObservedAt,
      ),
  ];

  @override
  Future<List<StationSnapshot>> stations() async {
    await _wait();
    return _snapshots();
  }

  @override
  Future<List<ForecastPoint>> forecast(String id) async {
    await _wait();
    final index = _stations.indexWhere((station) => station.$1 == id);
    if (index < 0) return [];
    final oneHour = id == '2717' ? 0 : _predictions[index];
    final counts = <int?>[
      oneHour,
      id == '2733' ? null : oneHour + 1,
      oneHour + 2,
    ];
    return [
      for (final (index, horizon) in _forecastHorizons.indexed)
        ForecastPoint(
          id,
          demoObservedAt,
          demoObservedAt.add(Duration(minutes: horizon)),
          horizon,
          counts[index],
        ),
    ];
  }

  @override
  Future<bool> session() async =>
      enabled &&
      _signedInAt != null &&
      DateTime.now().difference(_signedInAt!) < const Duration(minutes: 30);

  @override
  Future<bool> signIn(String user, String password) async {
    await _wait();
    if (user != 'demo' || password != 'demo1234') return false;
    _signedInAt = DateTime.now();
    return true;
  }

  @override
  Future<void> signOut() async => _signedInAt = null;

  Future<void> _requireAdmin() async {
    if (!await session()) throw StateError('관리자 세션이 만료됐어요.');
  }

  @override
  Future<Metrics> comparison(DateTime target, int horizon) async {
    await _wait();
    await _requireAdmin();
    if (target != demoComparisonAt || horizon != 60) return const Metrics([]);
    return Metrics([
      for (final (index, station) in _snapshots().indexed)
        Comparison(station, _stock[index], _predictions[index]),
    ]);
  }

  @override
  Future<List<Ticket>> list() async {
    await _wait();
    await _requireAdmin();
    return List.unmodifiable(_tickets.reversed);
  }

  @override
  Future<Ticket> create({
    required String requestId,
    required String type,
    required String title,
    required String body,
    String? email,
    String? stationId,
  }) async {
    await _wait();
    final previous = _requests[requestId];
    if (previous != null) return previous;
    final ticket = Ticket(
      id: 'M-${(_nextId++).toString().padLeft(3, '0')}',
      type: type,
      title: title,
      body: body,
      email: email,
      stationId: stationId,
      createdAt: DateTime.now(),
    );
    _tickets.add(ticket);
    _requests[requestId] = ticket;
    return ticket;
  }

  @override
  Future<Ticket> reply(String id, String body) async {
    await _wait();
    await _requireAdmin();
    final index = _tickets.indexWhere((ticket) => ticket.id == id);
    if (index < 0) throw StateError('문의를 찾을 수 없어요.');
    if (_tickets[index].answered) return _tickets[index];
    return _tickets[index] = _tickets[index].withReply(body);
  }
}

class Station5052Repository implements StationRepository {
  Station5052Repository(this._client, this._baseUrl);

  static const stationId = '5052';

  final http.Client _client;
  final Uri _baseUrl;

  Future<Map<String, dynamic>> _get(String resource) async {
    final uri = _baseUrl.replace(
      pathSegments: [
        ..._baseUrl.pathSegments.where((segment) => segment.isNotEmpty),
        stationId,
        resource,
      ],
    );
    final response = await _client
        .get(uri)
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      throw StateError('5052 $resource 조회 실패 (${response.statusCode})');
    }
    final payload = jsonDecode(utf8.decode(response.bodyBytes));
    if (payload is! Map<String, dynamic> ||
        payload['station'].toString() != stationId) {
      throw const FormatException('5052 응답의 대여소 번호가 일치하지 않습니다.');
    }
    return payload;
  }

  static DateTime _apiTime(Object? value) {
    if (value is! String) throw const FormatException('시각이 없습니다.');
    final timezone = RegExp(r'(Z|[+-]\d{2}:?\d{2})$', caseSensitive: false);
    return DateTime.parse(timezone.hasMatch(value) ? value : '$value+09:00');
  }

  static int _count(Object? value) {
    if (value is! int || value < 0) {
      throw const FormatException('대여가능수량 형식이 올바르지 않습니다.');
    }
    return value;
  }

  @override
  Future<List<StationSnapshot>> stations() async {
    final current = await _get('now');
    return [
      for (final (id, name, x, y) in _stations)
        StationSnapshot(
          id,
          name,
          x,
          y,
          id == stationId ? _count(current['count']) : null,
          id == stationId ? _apiTime(current['time']) : null,
        ),
    ];
  }

  @override
  Future<List<ForecastPoint>> forecast(String id) async {
    if (id != stationId) return [];
    final payload = await _get('prediction');
    final generatedAt = _apiTime(payload['base_time']);
    final items = payload['items'] as List<dynamic>;
    final points = <int, ForecastPoint>{};
    for (final item in items.cast<Map<String, dynamic>>()) {
      final minutes = (item['hours_ahead'] as int) * 60;
      if (!_forecastHorizons.contains(minutes)) continue;
      final targetAt = _apiTime(item['time']);
      if (targetAt.difference(generatedAt) != Duration(minutes: minutes)) {
        throw const FormatException('예측 대상 시각과 기준 시각이 일치하지 않습니다.');
      }
      points[minutes] = ForecastPoint(
        id,
        generatedAt,
        targetAt,
        minutes,
        _count(item['count']),
        isLive: true,
      );
    }
    return [
      for (final horizon in _forecastHorizons)
        points[horizon] ??
            ForecastPoint(
              id,
              generatedAt,
              generatedAt.add(Duration(minutes: horizon)),
              horizon,
              null,
              isLive: true,
            ),
    ];
  }
}

class Station2701Repository implements StationRepository {
  Station2701Repository(this.apiBase, this.demo);

  final Uri apiBase;
  final DemoRepository demo;

  Future<Map<String, dynamic>> _get(String endpoint) async {
    final uri = apiBase.replace(
      pathSegments: [
        ...apiBase.pathSegments.where((segment) => segment.isNotEmpty),
        '2701',
        endpoint,
      ],
    );
    final response = await http.get(uri).timeout(const Duration(seconds: 5));
    if (response.statusCode != 200) {
      throw StateError('2701 API 응답 오류: ${response.statusCode}');
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  DateTime _kst(String value) {
    final iso = value.replaceFirst(' ', 'T');
    return DateTime.parse(
      RegExp(r'(Z|[+-]\d{2}:?\d{2})$').hasMatch(iso) ? iso : '$iso+09:00',
    );
  }

  @override
  Future<List<StationSnapshot>> stations() async {
    final snapshots = demo.enabled
        ? demo._snapshots()
        : [
            for (final station in _stations)
              StationSnapshot(
                station.$1,
                station.$2,
                station.$3,
                station.$4,
                null,
                null,
              ),
          ];
    final index = snapshots.indexWhere(
      (station) => station.stationId == '2701',
    );
    final station = snapshots[index];
    int? count;
    DateTime? observedAt;
    try {
      final response = await _get('now');
      observedAt = _kst(response['time'] as String);
      if (response['stale'] != true) count = response['count'] as int;
    } on Exception {
      // Keep the station visible when current stock cannot be retrieved.
    } on StateError {
      // Non-success HTTP responses leave the count unknown.
    }
    snapshots[index] = StationSnapshot(
      station.stationId,
      station.displayName,
      station.x,
      station.y,
      count,
      observedAt,
    );
    return snapshots;
  }

  @override
  Future<List<ForecastPoint>> forecast(String id) async {
    if (id != '2701') return demo.enabled ? demo.forecast(id) : [];
    final response = await _get('prediction');
    final issue = _kst(response['base_time'] as String);
    final now = DateTime.now();
    final points = <ForecastPoint>[];
    for (final entry in response['items'] as List<dynamic>) {
      final row = entry as Map<String, dynamic>;
      final target = _kst(row['time'] as String);
      if (!target.isAfter(now)) continue;
      points.add(
        ForecastPoint(
          id,
          issue,
          target,
          (row['hours_ahead'] as int) * 60,
          row['count'] as int,
          isLive: true,
        ),
      );
    }
    return points;
  }
}

class LiveStationRepository implements StationRepository {
  LiveStationRepository(this.station2701, this.station5052);

  final Station2701Repository station2701;
  final Station5052Repository station5052;

  @override
  Future<List<StationSnapshot>> stations() async {
    final rows5052 = station5052.stations().then<List<StationSnapshot>?>(
      (value) => value,
      onError: (Object _) => null,
    );
    final rows2701 = await station2701.stations();
    final current5052 = (await rows5052)
        ?.where((row) => row.stationId == Station5052Repository.stationId)
        .firstOrNull;
    return [
      for (final station in rows2701)
        if (station.stationId == Station5052Repository.stationId)
          current5052 ??
              StationSnapshot(
                station.stationId,
                station.displayName,
                station.x,
                station.y,
                null,
                null,
              )
        else
          station,
    ];
  }

  @override
  Future<List<ForecastPoint>> forecast(String id) =>
      id == Station5052Repository.stationId
      ? station5052.forecast(id)
      : station2701.forecast(id);
}

final _demoProvider = Provider((ref) => DemoRepository(enabled: useDemo));
final stationRepository = Provider<StationRepository>((ref) {
  if (bikeApiBaseUrl.isEmpty) return ref.watch(_demoProvider);
  final client = http.Client();
  ref.onDispose(client.close);
  final base = Uri.parse(bikeApiBaseUrl);
  return LiveStationRepository(
    Station2701Repository(base, ref.watch(_demoProvider)),
    Station5052Repository(client, base),
  );
});
final ticketRepository = Provider<TicketRepository>(
  (ref) => ref.watch(_demoProvider),
);
final authRepository = Provider<AuthRepository>(
  (ref) => ref.watch(_demoProvider),
);
final adminRepository = Provider<AdminRepository>(
  (ref) => ref.watch(_demoProvider),
);

final stationsProvider = FutureProvider(
  (ref) => ref.watch(stationRepository).stations(),
);
final forecastProvider = FutureProvider.family<List<ForecastPoint>, String>(
  (ref, id) => ref.watch(stationRepository).forecast(id),
);
final ticketsProvider = FutureProvider(
  (ref) => ref.watch(ticketRepository).list(),
);
final comparisonProvider = FutureProvider.family<Metrics, (DateTime, int)>(
  (ref, selection) =>
      ref.watch(adminRepository).comparison(selection.$1, selection.$2),
);

final authProvider = AsyncNotifierProvider<AuthController, bool>(
  AuthController.new,
);

class AuthController extends AsyncNotifier<bool> {
  @override
  Future<bool> build() => ref.watch(authRepository).session();

  Future<void> signIn(String user, String password) async {
    state = await AsyncValue.guard(() async {
      final success = await ref.read(authRepository).signIn(user, password);
      if (!success) throw StateError('아이디와 비밀번호를 다시 확인해 주세요.');
      return true;
    });
  }

  Future<void> signOut() async {
    await ref.read(authRepository).signOut();
    state = const AsyncData(false);
    ref.invalidate(ticketsProvider);
    ref.invalidate(comparisonProvider);
  }

  Future<void> checkSession() async {
    if (state.asData?.value == true &&
        !await ref.read(authRepository).session()) {
      await signOut();
    }
  }
}

final selectedStationProvider = NotifierProvider<SelectedStation, String>(
  SelectedStation.new,
);

class SelectedStation extends Notifier<String> {
  @override
  String build() => '5052';

  void select(String id) => state = id;
}
