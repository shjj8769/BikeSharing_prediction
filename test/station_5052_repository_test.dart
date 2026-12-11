import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:project/app/demo_data.dart';

void main() {
  test(
    '5052 maps the API onto the existing station and forecast types',
    () async {
      final client = MockClient((request) async {
        expect(request.method, 'GET');
        expect(request.url.host, 'localhost');
        final data = switch (request.url.path) {
          '/api/5052/now' => {
            'station': 5052,
            'time': '2026-12-10 15:00:00',
            'count': 20,
          },
          '/api/5052/prediction' => {
            'station': 5052,
            'base_time': '2026-12-10 15:00:00',
            'items': [
              {'time': '2026-12-10 16:00:00', 'hours_ahead': 1, 'count': 0},
              {'time': '2026-12-10 18:00:00', 'hours_ahead': 3, 'count': 8},
            ],
          },
          _ => throw StateError('Unexpected URL: ${request.url}'),
        };
        return http.Response(jsonEncode(data), 200);
      });
      final repo = Station5052Repository(
        client,
        Uri.parse('http://localhost:8000/api/'),
      );
      final stations = await repo.stations();
      expect(stations, hasLength(7));
      final station = stations.singleWhere((row) => row.stationId == '5052');
      expect(station.availableCount, 20);
      expect(station.observedAt, DateTime.utc(2026, 12, 10, 6));
      expect(
        stations
            .where((row) => row.stationId != '5052')
            .every((row) => row.availableCount == null),
        isTrue,
      );

      final points = await repo.forecast('5052');
      expect(points.map((point) => point.horizonMinutes), [60, 120, 180]);
      expect(points.map((point) => point.predictedAvailableCount), [
        0,
        null,
        8,
      ]);
      expect(points.first.targetAt, DateTime.utc(2026, 12, 10, 7));
      expect(points.every((point) => point.isLive), isTrue);
      expect(await repo.forecast('2728'), isEmpty);
    },
  );

  test('a backend error is routed to provider error handling', () async {
    final client = MockClient(
      (request) async => http.Response('unavailable', 503),
    );
    final repo = Station5052Repository(
      client,
      Uri.parse('http://localhost:8000'),
    );
    await expectLater(repo.forecast('5052'), throwsStateError);
  });
}
