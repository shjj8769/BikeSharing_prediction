import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_naver_map/flutter_naver_map.dart';

import '../app/demo_data.dart';

final naverMapReady = ValueNotifier(false);

Future<void> configureNaverMap() async {
  const key = String.fromEnvironment(
    'NAVER_MAP_CLIENT_ID',
    defaultValue: String.fromEnvironment('NAVER_CLIENT_ID'),
  );
  if (key.isEmpty ||
      kIsWeb ||
      (defaultTargetPlatform != TargetPlatform.android &&
          defaultTargetPlatform != TargetPlatform.iOS)) {
    return;
  }

  var failed = false;
  try {
    await FlutterNaverMap().init(
      clientId: key,
      onAuthFailed: (_) {
        failed = true;
        naverMapReady.value = false;
      },
    );
    naverMapReady.value = !failed;
  } on Exception {
    naverMapReady.value = false;
  }
}

class NaverStationMap extends StatefulWidget {
  const NaverStationMap({
    super.key,
    required this.rows,
    required this.selected,
    required this.onTap,
  });

  final List<StationSnapshot> rows;
  final String selected;
  final ValueChanged<StationSnapshot> onTap;

  @override
  State<NaverStationMap> createState() => _NaverStationMapState();
}

class _NaverStationMapState extends State<NaverStationMap> {
  NaverMapController? _controller;
  bool _updating = false;
  bool _markersDirty = false;

  @override
  void didUpdateWidget(covariant NaverStationMap oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.rows != widget.rows ||
        oldWidget.selected != widget.selected) {
      unawaited(_updateMarkers());
    }
  }

  Future<void> _updateMarkers() async {
    final controller = _controller;
    if (controller == null) return;
    _markersDirty = true;
    if (_updating) return;
    _updating = true;
    try {
      while (mounted && _markersDirty) {
        _markersDirty = false;
        final markers = <NAddableOverlay>{};
        for (final row in widget.rows) {
          final known = stationCoordinates[row.stationId];
          final lat = row.latitude ?? known?.$1;
          final lon = row.longitude ?? known?.$2;
          if (lat == null ||
              lon == null ||
              !lat.isFinite ||
              !lon.isFinite ||
              lat.abs() > 90 ||
              lon.abs() > 180) {
            continue;
          }
          final marker = NMarker(
            id: row.stationId,
            position: NLatLng(lat, lon),
            caption: NOverlayCaption(
              text:
                  '${row.displayName} · ${row.availableCount?.toString() ?? "미확인"}',
            ),
          );
          marker.setZIndex(row.stationId == widget.selected ? 1 : 0);
          marker.setOnTapListener(
            (_) => widget.onTap(
              widget.rows.firstWhere(
                (station) => station.stationId == row.stationId,
                orElse: () => row,
              ),
            ),
          );
          markers.add(marker);
        }
        await controller.clearOverlays(type: NOverlayType.marker);
        if (mounted && markers.isNotEmpty) {
          await controller.addOverlayAll(markers);
        }
      }
    } on Exception {
      if (mounted) naverMapReady.value = false;
    } finally {
      _updating = false;
    }
  }

  @override
  Widget build(BuildContext context) => NaverMap(
    options: const NaverMapViewOptions(
      initialCameraPosition: NCameraPosition(
        target: NLatLng(37.5622, 126.8270),
        zoom: 14.8,
      ),
    ),
    onMapReady: (controller) {
      _controller = controller;
      unawaited(_updateMarkers());
    },
  );
}
