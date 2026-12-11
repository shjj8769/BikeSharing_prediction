// 작업일 2026-12-10 · 작업자 최현준

import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/demo_data.dart';
import '../app/ui.dart';
import 'support.dart';
import 'naver_station_map.dart';

class IntroPage extends StatelessWidget {
  const IntroPage({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    body: PageContent(
      maxWidth: 480,
      children: [
        const SizedBox(height: 12),
        ClipRRect(
          borderRadius: BorderRadius.circular(24),
          child: AspectRatio(
            aspectRatio: .8,
            child: Image.asset(
              'assets/brand/intro.png',
              fit: BoxFit.cover,
              semanticLabel: '마곡 공원에 세워진 따릉이 자전거',
            ),
          ),
        ),
        const SizedBox(height: 28),
        Semantics(
          header: true,
          child: Text('따릉it대여?', style: context.type.headlineLarge),
        ),
        const SizedBox(height: 10),
        Text('가까운 따릉이, 미리 확인하세요.', style: context.type.bodyLarge),
        const SizedBox(height: 6),
        Text('현재 대여 수량과 도착할 때의 예상 수량을 한눈에.', style: context.type.bodySmall),
        const SizedBox(height: 36),
        PrimaryAction(
          '시작하기',
          onPressed: () => Navigator.pushNamed(context, '/map'),
        ),
        const SizedBox(height: 8),
        TextButton(
          onPressed: () => Navigator.pushNamed(context, '/admin/login'),
          child: const Text('관리자 로그인  ›'),
        ),
      ],
    ),
  );
}

class StationsPage extends ConsumerWidget {
  const StationsPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final stations = ref.watch(stationsProvider);
    final selectedId = ref.watch(selectedStationProvider);
    return Scaffold(
      bottomNavigationBar: const BikeNav(index: 0),
      body: stations.when(
        skipError: true,
        loading: () => const PageContent(
          children: [
            PageHeading('마곡 따릉이'),
            SizedBox(height: 24),
            MessagePanel('대여소 정보를 불러오는 중', loading: true),
          ],
        ),
        error: (_, _) => PageContent(
          children: [
            const PageHeading('마곡 따릉이'),
            const SizedBox(height: 24),
            MessagePanel(
              '대여소 정보를 불러오지 못했어요.',
              action: () => ref.invalidate(stationsProvider),
            ),
          ],
        ),
        data: (rows) {
          if (rows.isEmpty) {
            return PageContent(
              children: [
                const PageHeading('마곡 따릉이'),
                const SizedBox(height: 24),
                MessagePanel(
                  '조회할 수 있는 대여소가 없어요.',
                  action: () => ref.invalidate(stationsProvider),
                ),
              ],
            );
          }
          final selected =
              rows.where((row) => row.stationId == selectedId).firstOrNull ??
              rows.first;
          final present = rows
              .where((row) => row.availableCount != null)
              .toList();
          final total = present.fold(
            0,
            (sum, row) => sum + row.availableCount!,
          );
          final forecast = ref
              .watch(forecastProvider(selected.stationId))
              .asData
              ?.value;
          final oneHour = forecast
              ?.where((row) => row.horizonMinutes == 60)
              .firstOrNull;
          void open(StationSnapshot row) {
            ref.read(selectedStationProvider.notifier).select(row.stationId);
            Navigator.pushNamed(context, '/stations/${row.stationId}');
          }

          return SafeArea(
            bottom: false,
            child: RefreshIndicator(
              onRefresh: () async {
                ref.invalidate(forecastProvider(selected.stationId));
                try {
                  ref.invalidate(stationsProvider);
                  await ref.read(stationsProvider.future);
                } catch (_) {}
              },
              child: LayoutBuilder(
                builder: (context, constraints) => ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(20, 12, 12, 8),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(
                            child: PageHeading(
                              '마곡 따릉이',
                              subtitle: bikeApiBaseUrl.isEmpty
                                  ? '시연용 데이터'
                                  : '실시간 대여소 조회',
                            ),
                          ),
                          IconButton(
                            tooltip: '대여소 목록',
                            onPressed: () => showModalBottomSheet<void>(
                              context: context,
                              useSafeArea: true,
                              isScrollControlled: true,
                              barrierColor: Colors.black.withValues(alpha: .4),
                              builder: (sheetContext) => FractionallySizedBox(
                                heightFactor: .75,
                                child: ListView(
                                  padding: const EdgeInsets.fromLTRB(
                                    20,
                                    16,
                                    20,
                                    24,
                                  ),
                                  children: [
                                    const PageHeading('대여소 목록'),
                                    for (final row in rows)
                                      ListTile(
                                        contentPadding: EdgeInsets.zero,
                                        title: Text(row.displayName),
                                        subtitle: Text(
                                          '${row.stationId} · ${stockLabel(row.availableCount)}',
                                        ),
                                        trailing: const Icon(
                                          Icons.chevron_right,
                                        ),
                                        onTap: () {
                                          Navigator.pop(sheetContext);
                                          open(row);
                                        },
                                      ),
                                  ],
                                ),
                              ),
                            ),
                            icon: const Icon(Icons.format_list_bulleted),
                          ),
                        ],
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
                      child: Text(
                        present.isEmpty
                            ? '현재 대여 가능 수량 미확인'
                            : present.length == rows.length
                            ? '현재 대여 가능 $total대 · 대여소 ${rows.length}곳'
                            : '확인된 ${present.length}곳 합계 $total대 · ${rows.length - present.length}곳 미확인',
                        style: context.type.labelLarge?.copyWith(color: green),
                      ),
                    ),
                    if (stations.isRefreshing) const LinearProgressIndicator(),
                    if (stations.hasError)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
                        child: MessagePanel(
                          '갱신하지 못했어요. 이전 조회값을 표시 중이에요.',
                          action: () => ref.invalidate(stationsProvider),
                        ),
                      ),
                    SizedBox(
                      height: (constraints.maxHeight * .57).clamp(300, 530),
                      child: ValueListenableBuilder<bool>(
                        valueListenable: naverMapReady,
                        builder: (context, ready, _) {
                          void onTap(StationSnapshot row) {
                            if (row.stationId == selected.stationId) {
                              open(row);
                            } else {
                              ref
                                  .read(selectedStationProvider.notifier)
                                  .select(row.stationId);
                            }
                          }

                          return ready
                              ? NaverStationMap(
                                  rows: rows,
                                  selected: selected.stationId,
                                  onTap: onTap,
                                )
                              : StationMap(
                                  rows: rows,
                                  selected: selected.stationId,
                                  onTap: onTap,
                                );
                        },
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(20, 7, 20, 20),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          ValueListenableBuilder<bool>(
                            valueListenable: naverMapReady,
                            builder: (context, ready, _) => ready
                                ? const SizedBox.shrink()
                                : Text(
                                    '지도 위치는 개략도',
                                    style: context.type.labelSmall,
                                  ),
                          ),
                          const SizedBox(height: 10),
                          Panel(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  '${selected.stationId} ${selected.displayName}',
                                  style: context.type.titleMedium,
                                ),
                                const SizedBox(height: 5),
                                Text(
                                  '현재 ${stockLabel(selected.availableCount)} · 1시간 후 ${oneHour?.predictedAvailableCount == null ? '예측 없음' : '${oneHour!.predictedAvailableCount}대 예상'}',
                                  style: context.type.labelLarge?.copyWith(
                                    color: green,
                                  ),
                                ),
                                TextButton.icon(
                                  onPressed: () => open(selected),
                                  label: const Text('대여소 상세 보기'),
                                  icon: const Icon(
                                    Icons.chevron_right,
                                    size: 18,
                                  ),
                                  iconAlignment: IconAlignment.end,
                                  style: TextButton.styleFrom(
                                    padding: EdgeInsets.zero,
                                    foregroundColor: muted,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

String stockLabel(int? count) => count == null ? '미확인' : '$count대';

class StationMap extends StatelessWidget {
  const StationMap({
    super.key,
    required this.rows,
    required this.selected,
    required this.onTap,
  });
  final List<StationSnapshot> rows;
  final String selected;
  final ValueChanged<StationSnapshot> onTap;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final colors = context.bike;
      final expanded = MediaQuery.textScalerOf(context).scale(16) > 24;
      return Stack(
        children: [
          Positioned.fill(
            child: CustomPaint(painter: MapBackground(colors.map, colors.park)),
          ),
          for (final label in const [
            ('마곡나루역', .40, .08),
            ('LG사이언스파크', .04, .41),
            ('마곡중앙로', .37, .49),
            ('마곡역', .40, .72),
            ('마곡 13단지', .77, .67),
          ])
            if (!expanded)
              Positioned(
                left: constraints.maxWidth * label.$2,
                top: constraints.maxHeight * label.$3,
                child: ExcludeSemantics(
                  child: Text(
                    label.$1,
                    style: context.type.labelSmall?.copyWith(color: tintedInk),
                  ),
                ),
              ),
          for (final row in rows)
            Positioned(
              left: (constraints.maxWidth * row.x - 29).clamp(
                0.0,
                math.max(0.0, constraints.maxWidth - 58),
              ),
              top: constraints.maxHeight * row.y,
              child: Semantics(
                button: true,
                selected: row.stationId == selected,
                label: '${row.displayName}, ${stockLabel(row.availableCount)}',
                onTap: () => onTap(row),
                child: ExcludeSemantics(
                  child: InkWell(
                    borderRadius: BorderRadius.circular(25),
                    onTap: () => onTap(row),
                    child: SizedBox(
                      width: 58,
                      height: expanded ? 60 : 58,
                      child: Column(
                        children: [
                          Container(
                            width: expanded ? 58 : 48,
                            height: expanded ? 52 : 38,
                            padding: const EdgeInsets.symmetric(horizontal: 4),
                            decoration: BoxDecoration(
                              color: row.availableCount == null
                                  ? muted
                                  : row.availableCount == 0
                                  ? colors.empty
                                  : green,
                              borderRadius: BorderRadius.circular(24),
                              border: Border.all(
                                color: row.stationId == selected
                                    ? ink
                                    : Colors.transparent,
                                width: 2,
                              ),
                              boxShadow: row.stationId == selected
                                  ? [
                                      BoxShadow(
                                        color: Colors.black.withValues(
                                          alpha: .16,
                                        ),
                                        offset: const Offset(0, 2),
                                        blurRadius: 7,
                                      ),
                                    ]
                                  : null,
                            ),
                            alignment: Alignment.center,
                            child: FittedBox(
                              fit: BoxFit.scaleDown,
                              child: Text(
                                row.availableCount?.toString() ?? '—',
                                maxLines: 1,
                                style: context.type.labelLarge?.copyWith(
                                  color: Colors.white,
                                ),
                              ),
                            ),
                          ),
                          if (!expanded)
                            Text(
                              row.stationId,
                              style: context.type.labelSmall?.copyWith(
                                color: ink,
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      );
    },
  );
}

class MapBackground extends CustomPainter {
  MapBackground(this.base, this.park);
  final Color base, park;

  @override
  void paint(Canvas canvas, Size size) {
    Rect rect(double x, double y, double w, double h) => Rect.fromLTWH(
      size.width * x,
      size.height * y,
      size.width * w,
      size.height * h,
    );
    canvas.drawRect(Offset.zero & size, Paint()..color = base);
    final road = Paint()..color = Colors.white;
    for (final x in [.31, .72]) {
      canvas.drawRect(rect(x, 0, .065, 1), road);
    }
    for (final (y, height) in const [(.14, .07), (.39, .036), (.60, .068)]) {
      canvas.drawRect(rect(0, y, 1, height), road);
    }
    final greenery = Paint()..color = park;
    for (final patch in [
      rect(.03, .24, .24, .13),
      rect(.81, .02, .17, .26),
      rect(.42, .69, .26, .20),
    ]) {
      canvas.drawRRect(
        RRect.fromRectAndRadius(patch, const Radius.circular(10)),
        greenery,
      );
    }
  }

  @override
  bool shouldRepaint(MapBackground oldDelegate) =>
      oldDelegate.base != base || oldDelegate.park != park;
}

class StationDetailPage extends ConsumerWidget {
  const StationDetailPage(this.stationId, {super.key});
  final String stationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final stations = ref.watch(stationsProvider);
    final forecast = ref.watch(forecastProvider(stationId));
    void back() {
      if (Navigator.canPop(context)) {
        Navigator.pop(context);
      } else {
        go(context, '/map');
      }
    }

    return Scaffold(
      bottomNavigationBar: const BikeNav(index: 0),
      body: PageContent(
        children: [
          const PageHeading('대여소 상세'),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: back,
              icon: const Icon(Icons.chevron_left),
              label: const Text('지도 돌아가기'),
            ),
          ),
          const SizedBox(height: 8),
          ...stations.when<List<Widget>>(
            loading: () => [
              const MessagePanel('대여소 정보를 불러오는 중', loading: true),
            ],
            error: (_, _) => [
              MessagePanel(
                '대여소 정보를 불러오지 못했어요.',
                action: () => ref.invalidate(stationsProvider),
              ),
            ],
            data: (rows) {
              final station = rows
                  .where((row) => row.stationId == stationId)
                  .firstOrNull;
              if (station == null) {
                return [
                  MessagePanel(
                    '정보를 찾을 수 없어요.',
                    action: back,
                    actionLabel: '지도 돌아가기',
                  ),
                ];
              }
              return [
                Text(station.stationId, style: context.type.labelSmall),
                Text(station.displayName, style: context.type.titleMedium),
                const SizedBox(height: 16),
                Panel(
                  color: mint,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text('현재 대여 가능 수량'),
                      Text(
                        stockLabel(station.availableCount),
                        style: context.type.headlineLarge,
                      ),
                      Text(
                        station.observedAt == null
                            ? '관측 시각 미확인'
                            : '관측 ${koreanTime(station.observedAt!)} KST',
                        style: context.type.labelSmall?.copyWith(
                          color: tintedInk,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 24),
                Text('도착 시간별 예상 수량', style: context.type.titleMedium),
                const SizedBox(height: 8),
                ...forecast.when<List<Widget>>(
                  loading: () => [
                    const MessagePanel('예측을 불러오는 중', loading: true),
                  ],
                  error: (_, _) => [
                    MessagePanel(
                      '예측을 불러오지 못했어요.',
                      action: () => ref.invalidate(forecastProvider(stationId)),
                    ),
                  ],
                  data: (points) {
                    if (points.isEmpty) return [const MessagePanel('예측 없음')];
                    final oneHour = points
                        .where((point) => point.horizonMinutes == 60)
                        .firstOrNull;
                    return [
                      for (final point in points)
                        Container(
                          constraints: const BoxConstraints(minHeight: 54),
                          padding: const EdgeInsets.symmetric(vertical: 8),
                          decoration: const BoxDecoration(
                            border: Border(bottom: BorderSide(color: line)),
                          ),
                          child: Row(
                            children: [
                              Expanded(
                                child: Text(
                                  point.horizonLabel,
                                  style: context.type.labelLarge,
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Text(
                                  point.predictedAvailableCount == null
                                      ? '예측 없음'
                                      : '${point.predictedAvailableCount}대 예상',
                                  textAlign: TextAlign.end,
                                  style: context.type.labelLarge?.copyWith(
                                    color: context.bike.prediction,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      const SizedBox(height: 12),
                      Text(
                        '예측 기준 ${koreanTime(points.first.generatedAt)} KST'
                        '${points.first.isLive ? "" : " · 시연용 데이터"}'
                        '${points.first.isStale ? " · 갱신 지연" : ""}',
                        style: context.type.labelSmall,
                      ),
                      const SizedBox(height: 5),
                      Text(
                        '예상 수량은 도착 시 실제 수량과 다를 수 있어요.',
                        style: context.type.bodySmall,
                      ),
                      if (oneHour?.predictedAvailableCount == 0 &&
                          oneHour?.isStale != true) ...[
                        const SizedBox(height: 24),
                        Panel(
                          color: context.bike.warningSurface,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Text(
                                '1시간 후 0대가 예상돼요.',
                                style: context.type.labelLarge?.copyWith(
                                  color: context.bike.warning,
                                ),
                              ),
                              const SizedBox(height: 12),
                              PrimaryAction(
                                '재배치 요청',
                                onPressed: () =>
                                    showRelocation(context, station, oneHour!),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ];
                  },
                ),
              ];
            },
          ),
        ],
      ),
    );
  }
}
