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
    this.observedAt, {
    this.latitude,
    this.longitude,
  });

  final String stationId;
  final String displayName;
  final double x;
  final double y;
  final int? availableCount;
  final DateTime? observedAt;
  final double? latitude;
  final double? longitude;
}

class ForecastPoint {
  const ForecastPoint(
    this.stationId,
    this.generatedAt,
    this.targetAt,
    this.horizonMinutes,
    this.predictedAvailableCount, {
    this.isLive = false,
    this.isStale = false,
  });

  final String stationId;
  final DateTime generatedAt;
  final DateTime targetAt;
  final int horizonMinutes;
  final int? predictedAvailableCount;
  final bool isLive;
  final bool isStale;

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

// Station coordinates from the station APIs; used while an API is unavailable.
const stationCoordinates = <String, (double, double)>{
  '1152': (37.55831146, 126.82652283),
  '2701': (37.56520081, 126.82731628),
  '2717': (37.56133652, 126.83390045),
  '2728': (37.56580353, 126.82807922),
  '2733': (37.55863190, 126.81991577),
  '5052': (37.55974579, 126.82438660),
  '5096': (37.56349564, 126.83583069),
};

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

class LiveStationRepository implements StationRepository {
  LiveStationRepository(this._client, this._baseUrl);

  final http.Client _client;
  final Uri _baseUrl;

  Future<Map<String, dynamic>> _get(String stationId, String resource) async {
    final uri = _baseUrl.replace(
      pathSegments: [
        ..._baseUrl.pathSegments.where((segment) => segment.isNotEmpty),
        stationId,
        resource,
      ],
    );
    final response = await _client.get(uri).timeout(const Duration(seconds: 5));
    if (response.statusCode != 200) {
      throw StateError('$stationId $resource 조회 실패 (${response.statusCode})');
    }
    final payload = jsonDecode(utf8.decode(response.bodyBytes));
    if (payload is! Map<String, dynamic> ||
        payload['station'].toString() != stationId) {
      throw FormatException('$stationId 응답의 대여소 번호가 일치하지 않습니다.');
    }
    return payload;
  }

  static DateTime _apiTime(Object? value) {
    if (value is! String) throw const FormatException('시각이 없습니다.');
    final timezone = RegExp(r'(Z|[+-]\d{2}:?\d{2})$', caseSensitive: false);
    return DateTime.parse(timezone.hasMatch(value) ? value : '$value+09:00');
  }

  static int? _count(Object? value) {
    if (value == null) return null;
    if (value is! num || !value.isFinite || value < 0) {
      throw const FormatException('대여가능수량 형식이 올바르지 않습니다.');
    }
    return value.round();
  }

  Future<StationSnapshot> _snapshot(
    (String, String, double, double) station,
  ) async {
    final (id, name, x, y) = station;
    try {
      final row = await _get(id, 'now');
      final observedAt = _apiTime(row['time']);
      final age = DateTime.now().difference(observedAt);
      final stale =
          row['stale'] == true ||
          age > const Duration(hours: 1) ||
          age < Duration.zero;
      return StationSnapshot(
        id,
        name,
        x,
        y,
        stale ? null : _count(row['count']),
        observedAt,
        latitude: (row['lat'] as num?)?.toDouble(),
        longitude: (row['lon'] as num?)?.toDouble(),
      );
    } on Exception {
      return StationSnapshot(id, name, x, y, null, null);
    } on StateError {
      return StationSnapshot(id, name, x, y, null, null);
    }
  }

  @override
  Future<List<StationSnapshot>> stations() =>
      Future.wait(_stations.map(_snapshot));

  @override
  Future<List<ForecastPoint>> forecast(String id) =>
      _forecast(id, after: DateTime.now());

  Future<List<ForecastPoint>> _forecast(String id, {DateTime? after}) async {
    if (!_stations.any((station) => station.$1 == id)) return [];
    final payload = await _get(id, 'prediction');
    final issue = _apiTime(payload['base_time']);
    final stale =
        payload['stale'] == true ||
        DateTime.now().difference(issue) > const Duration(hours: 1);
    final points = <ForecastPoint>[];
    for (final row in (payload['items'] as List).cast<Map<String, dynamic>>()) {
      final hours = row['hours_ahead'];
      if (hours is! int || hours < 1 || hours > 48) continue;
      final target = _apiTime(row['time']);
      if (after != null && !target.isAfter(after)) continue;
      final lead = Duration(hours: hours);
      if (target.difference(issue) != lead) {
        throw const FormatException('예측 대상 시각과 기준 시각이 일치하지 않습니다.');
      }
      points.add(
        ForecastPoint(
          id,
          issue,
          target,
          lead.inMinutes,
          _count(row['count']),
          isLive: true,
          isStale: stale,
        ),
      );
    }
    return points..sort((a, b) => a.targetAt.compareTo(b.targetAt));
  }
}

// Keep the existing 5052 client contract for callers that request fixed horizons.
class Station5052Repository extends LiveStationRepository {
  Station5052Repository(super.client, super.baseUrl);

  static const stationId = '5052';

  @override
  Future<List<StationSnapshot>> stations() async {
    final row = await _get(stationId, 'now');
    return [
      for (final (id, name, x, y) in _stations)
        StationSnapshot(
          id,
          name,
          x,
          y,
          id == stationId ? LiveStationRepository._count(row['count']) : null,
          id == stationId ? LiveStationRepository._apiTime(row['time']) : null,
        ),
    ];
  }

  @override
  Future<List<ForecastPoint>> forecast(String id) async {
    if (id != stationId) return [];
    final rows = await _forecast(id);
    if (rows.isEmpty) return [];
    final points = {for (final point in rows) point.horizonMinutes: point};
    final issue = rows.first.generatedAt;
    return [
      for (final horizon in _forecastHorizons)
        points[horizon] ??
            ForecastPoint(
              id,
              issue,
              issue.add(Duration(minutes: horizon)),
              horizon,
              null,
              isLive: true,
              isStale: rows.first.isStale,
            ),
    ];
  }
}

class ManagerAuthRepository implements AuthRepository {
  ManagerAuthRepository(this._client, this._baseUrl);

  final http.Client _client;
  final Uri _baseUrl;
  DateTime? _signedInAt;

  @override
  Future<bool> session() async {
    final signedInAt = _signedInAt;
    return signedInAt != null &&
        DateTime.now().difference(signedInAt) < const Duration(minutes: 30);
  }

  @override
  Future<bool> signIn(String user, String password) async {
    final url = _baseUrl.replace(
      pathSegments: [
        ..._baseUrl.pathSegments.where((segment) => segment.isNotEmpty),
        'manager',
        'login',
      ],
    );
    final response = await _client
        .post(
          url,
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'id': user, 'password': password}),
        )
        .timeout(const Duration(seconds: 8));
    if (response.statusCode == 401) return false;
    if (response.statusCode == 404) {
      throw StateError('서버에 관리자 로그인 API가 아직 배포되지 않았어요.');
    }
    if (response.statusCode != 200) {
      throw StateError('관리자 로그인 서버에 연결하지 못했어요.');
    }
    final payload = jsonDecode(utf8.decode(response.bodyBytes));
    if (payload is! Map || payload['login'] != true || payload['id'] != user) {
      return false;
    }
    _signedInAt = DateTime.now();
    return true;
  }

  @override
  Future<void> signOut() async => _signedInAt = null;
}

final _demoProvider = Provider((ref) => DemoRepository(enabled: useDemo));
final stationRepository = Provider<StationRepository>((ref) {
  if (bikeApiBaseUrl.isEmpty) return ref.watch(_demoProvider);
  final client = http.Client();
  ref.onDispose(client.close);
  return LiveStationRepository(client, Uri.parse(bikeApiBaseUrl));
});
final ticketRepository = Provider<TicketRepository>(
  (ref) => ref.watch(_demoProvider),
);
final authRepository = Provider<AuthRepository>((ref) {
  if (bikeApiBaseUrl.isEmpty) return ref.watch(_demoProvider);
  final client = http.Client();
  ref.onDispose(client.close);
  return ManagerAuthRepository(client, Uri.parse(bikeApiBaseUrl));
});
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
