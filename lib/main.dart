// 작업일 2026-12-10 · 작업자 최현준

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'app/ui.dart';
import 'features/admin.dart';
import 'features/stations.dart';
import 'features/naver_station_map.dart';
import 'features/support.dart';
import 'app/demo_data.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await configureNaverMap();
  runApp(const MyApp());
}

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) => ProviderScope(
    child: MaterialApp(
      title: '따릉it대여?',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      onGenerateInitialRoutes: (path) => [_route(RouteSettings(name: path))],
      onGenerateRoute: _route,
    ),
  );
}

Route<void> _route(RouteSettings settings) {
  final name = settings.name ?? '/';
  final path = Uri.tryParse(name)?.pathSegments ?? [];
  final Widget page = switch (path) {
    [] => const IntroPage(),
    ['map'] => const StationsPage(),
    ['stations', final id] => StationDetailPage(id),
    ['support', 'new'] => const SupportPage(),
    ['support', 'confirmation'] => switch (settings.arguments) {
      final Ticket ticket => ConfirmationPage(ticket),
      _ => const SupportPage(),
    },
    ['admin', 'login'] => const AdminGuard(
      destination: '/admin/dashboard',
      child: AdminOverview(stats: false),
    ),
    ['admin', 'dashboard'] => AdminGuard(
      destination: name,
      child: const AdminOverview(stats: false),
    ),
    ['admin', 'stats'] => AdminGuard(
      destination: name,
      child: const AdminOverview(stats: true),
    ),
    ['admin', 'tickets'] => AdminGuard(
      destination: name,
      child: const TicketsPage(),
    ),
    ['admin', 'tickets', final id] => AdminGuard(
      destination: name,
      child: TicketPage(id),
    ),
    _ => const StationsPage(),
  };
  return MaterialPageRoute<void>(settings: settings, builder: (_) => page);
}
