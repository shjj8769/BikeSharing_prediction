// 작업일 2026-12-10 · 작업자 최현준

import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/demo_data.dart';
import '../app/ui.dart';

class LoginPage extends ConsumerStatefulWidget {
  const LoginPage({super.key, this.destination = '/admin/dashboard'});
  final String destination;

  @override
  ConsumerState<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends ConsumerState<LoginPage> {
  final _form = GlobalKey<FormState>();
  final _user = TextEditingController();
  final _password = TextEditingController();
  bool _obscure = true;
  bool _busy = false;

  @override
  void dispose() {
    _user.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _signIn() async {
    if (_busy || !_form.currentState!.validate()) return;
    setState(() => _busy = true);
    await ref
        .read(authProvider.notifier)
        .signIn(_user.text.trim(), _password.text);
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(authProvider, (_, next) {
      if (next.asData?.value == true) go(context, widget.destination);
    });
    final status = ref.watch(authProvider);
    return Scaffold(
      body: Form(
        key: _form,
        child: PageContent(
          children: [
            const PageHeading('관리자 로그인', subtitle: '예측 현황과 이용자 문의를 확인하세요.'),
            const SizedBox(height: 24),
            if (useDemo && bikeApiBaseUrl.isEmpty) ...[
              const Panel(child: Text('시연 계정  demo / demo1234')),
              const SizedBox(height: 20),
            ],
            FieldLabel(
              '아이디',
              child: TextFormField(
                controller: _user,
                readOnly: _busy,
                autofillHints: const [AutofillHints.username],
                textInputAction: TextInputAction.next,
                validator: requiredInput,
                decoration: const InputDecoration(hintText: '관리자 아이디'),
              ),
            ),
            FieldLabel(
              '비밀번호',
              child: TextFormField(
                controller: _password,
                readOnly: _busy,
                obscureText: _obscure,
                autofillHints: const [AutofillHints.password],
                validator: requiredInput,
                onFieldSubmitted: (_) => _signIn(),
                decoration: InputDecoration(
                  hintText: '비밀번호',
                  suffixIcon: IconButton(
                    tooltip: _obscure ? '비밀번호 표시' : '비밀번호 숨기기',
                    onPressed: () => setState(() => _obscure = !_obscure),
                    icon: Icon(
                      _obscure
                          ? Icons.visibility_outlined
                          : Icons.visibility_off_outlined,
                    ),
                  ),
                ),
              ),
            ),
            if (status.hasError)
              FormError(
                status.error is StateError
                    ? (status.error! as StateError).message
                    : '로그인하지 못했어요. 다시 시도해 주세요.',
              ),
            PrimaryAction(
              _busy ? '로그인 중' : '관리자로 로그인',
              onPressed: _signIn,
              busy: _busy,
            ),
            const SizedBox(height: 12),
            OutlinedButton(
              onPressed: _busy ? null : () => go(context, '/map'),
              child: const Text('사용자 화면으로 돌아가기', textAlign: TextAlign.center),
            ),
          ],
        ),
      ),
    );
  }
}

class AdminGuard extends ConsumerStatefulWidget {
  const AdminGuard({super.key, required this.destination, required this.child});
  final String destination;
  final Widget child;

  @override
  ConsumerState<AdminGuard> createState() => _AdminGuardState();
}

class _AdminGuardState extends ConsumerState<AdminGuard> {
  late final Timer _timer;
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 15), (_) => _check());
    _lifecycle = AppLifecycleListener(onResume: _check);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _check();
    });
  }

  void _check() => unawaited(ref.read(authProvider.notifier).checkSession());

  @override
  void dispose() {
    _timer.cancel();
    _lifecycle.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authProvider);
    if (auth.asData?.value == true) return widget.child;
    if (auth.isLoading) {
      return const Scaffold(
        body: PageContent(
          children: [MessagePanel('관리자 세션을 확인하는 중', loading: true)],
        ),
      );
    }
    return LoginPage(destination: widget.destination);
  }
}

class AdminFrame extends ConsumerWidget {
  const AdminFrame({super.key, required this.index, required this.body});
  final int index;
  final Widget body;

  @override
  Widget build(BuildContext context, WidgetRef ref) => Scaffold(
    body: body,
    bottomNavigationBar: Material(
      color: Colors.white,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Divider(height: 1),
          Align(
            alignment: Alignment.centerRight,
            child: Padding(
              padding: const EdgeInsets.only(right: 12),
              child: TextButton.icon(
                onPressed: () async {
                  final navigator = Navigator.of(context);
                  await ref.read(authProvider.notifier).signOut();
                  if (navigator.mounted) {
                    navigator.pushNamedAndRemoveUntil('/map', (_) => false);
                  }
                },
                icon: const Icon(Icons.logout, size: 18),
                label: const Text('로그아웃'),
              ),
            ),
          ),
          BikeNav(index: index, admin: true),
        ],
      ),
    ),
  );
}

class AdminOverview extends ConsumerStatefulWidget {
  const AdminOverview({super.key, required this.stats});
  final bool stats;

  @override
  ConsumerState<AdminOverview> createState() => _AdminOverviewState();
}

class _AdminOverviewState extends ConsumerState<AdminOverview> {
  DateTime _target = demoComparisonAt;
  int _horizon = 60;

  @override
  Widget build(BuildContext context) {
    final provider = comparisonProvider((_target, _horizon));
    final values = ref.watch(provider);
    return AdminFrame(
      index: widget.stats ? 1 : 0,
      body: PageContent(
        maxWidth: 960,
        children: [
          PageHeading(
            widget.stats ? '예측 통계' : '운영 대시보드',
            subtitle: '시연용 데이터 · 동일 관측 시각 기준',
          ),
          const SizedBox(height: 20),
          FieldLabel(
            '목표 시각 (KST)',
            child: DropdownButtonFormField<DateTime>(
              initialValue: _target,
              isExpanded: true,
              items: [
                for (final date in [
                  demoComparisonAt,
                  demoComparisonAt.add(const Duration(hours: 1)),
                ])
                  DropdownMenuItem(value: date, child: Text(koreanTime(date))),
              ],
              onChanged: (target) {
                if (target != null) setState(() => _target = target);
              },
            ),
          ),
          FieldLabel(
            '예측 리드타임',
            child: DropdownButtonFormField<int>(
              initialValue: _horizon,
              isExpanded: true,
              items: const [
                DropdownMenuItem(value: 60, child: Text('1시간 전 예측')),
                DropdownMenuItem(value: 120, child: Text('2시간 전 예측')),
              ],
              onChanged: (value) {
                if (value != null) setState(() => _horizon = value);
              },
            ),
          ),
          ...values.when<List<Widget>>(
            loading: () => [
              const MessagePanel('운영 데이터를 불러오는 중', loading: true),
            ],
            error: (_, _) => [
              MessagePanel(
                '운영 데이터를 불러오지 못했어요.',
                action: () {
                  ref.read(authProvider.notifier).checkSession();
                  ref.invalidate(provider);
                },
              ),
            ],
            data: (metrics) => [
              Text(
                '유효 표본 ${metrics.rows.length}곳',
                style: context.type.labelSmall,
              ),
              const SizedBox(height: 12),
              if (metrics.rows.isEmpty)
                const MessagePanel('선택한 시점에 비교할 데이터가 없어요.'),
              if (widget.stats)
                _MetricGrid(
                  items: [
                    ('MAE', _format(metrics.mae, '대'), mint),
                    (
                      'RMSE',
                      _format(metrics.rmse, '대'),
                      context.bike.predictionSurface,
                    ),
                    (
                      '±2대 비율',
                      metrics.withinTwo == null
                          ? '—'
                          : '${(metrics.withinTwo! * 100).round()}%',
                      surfaceMuted,
                    ),
                    ('R²', _format(metrics.rSquared, ''), surfaceMuted),
                  ],
                )
              else if (metrics.rows.isNotEmpty)
                _MetricGrid(
                  items: [
                    ('실제 합계', '${metrics.actual}대', mint),
                    (
                      '예측 합계',
                      '${metrics.prediction}대',
                      context.bike.predictionSurface,
                    ),
                  ],
                ),
              if (metrics.rows.isNotEmpty) ...[
                const SizedBox(height: 24),
                Text(
                  widget.stats ? '대여소별 실제 · 예측' : '대여소별 수량 비교',
                  style: context.type.titleMedium,
                ),
                const SizedBox(height: 12),
                if (widget.stats) _Chart(rows: metrics.rows),
                if (!widget.stats) _ComparisonTable(rows: metrics.rows),
              ],
            ],
          ),
        ],
      ),
    );
  }

  String _format(double? value, String suffix) =>
      value == null ? '—' : '${value.toStringAsFixed(2)}$suffix';
}

class _MetricGrid extends StatelessWidget {
  const _MetricGrid({required this.items});
  final List<(String, String, Color)> items;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final wide =
          constraints.maxWidth >= 295 &&
          MediaQuery.textScalerOf(context).scale(18) < 29;
      final width = wide
          ? (constraints.maxWidth - 12) / 2
          : constraints.maxWidth;
      return Wrap(
        spacing: 12,
        runSpacing: 12,
        children: [
          for (final (title, value, color) in items)
            SizedBox(
              width: width,
              child: Panel(
                color: color,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: context.type.labelLarge),
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      alignment: Alignment.centerLeft,
                      child: Text(value, style: context.type.headlineLarge),
                    ),
                  ],
                ),
              ),
            ),
        ],
      );
    },
  );
}

class _ComparisonTable extends StatelessWidget {
  const _ComparisonTable({required this.rows});
  final List<Comparison> rows;

  @override
  Widget build(BuildContext context) {
    final large = MediaQuery.textScalerOf(context).scale(14) >= 22;
    return Column(
      children: [
        if (!large)
          const _CompareLine(
            name: '대여소',
            actual: '실제',
            prediction: '예측',
            error: '오차',
          ),
        for (final row in rows)
          if (large)
            ListTile(
              title: Text(
                '${row.station.stationId} ${row.station.displayName}',
              ),
              subtitle: Text(
                '실제 ${row.actual}대 · 예측 ${row.prediction}대 · 오차 ${signed(row.error)}대',
              ),
            )
          else
            _CompareLine(
              name: row.station.displayName,
              id: row.station.stationId,
              actual: '${row.actual}',
              prediction: '${row.prediction}',
              error: signed(row.error),
            ),
      ],
    );
  }
}

class _CompareLine extends StatelessWidget {
  const _CompareLine({
    required this.name,
    required this.actual,
    required this.prediction,
    required this.error,
    this.id,
  });
  final String name, actual, prediction, error;
  final String? id;

  @override
  Widget build(BuildContext context) => Container(
    constraints: const BoxConstraints(minHeight: 54),
    padding: const EdgeInsets.symmetric(vertical: 8),
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: line)),
    ),
    child: Row(
      children: [
        Expanded(
          flex: 7,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (id case final value?)
                Text(value, style: context.type.labelSmall),
              Text(name, style: context.type.labelLarge),
            ],
          ),
        ),
        for (final (value, color) in [
          (actual, ink),
          (prediction, context.bike.prediction),
          (error, muted),
        ])
          Expanded(
            flex: 2,
            child: Text(
              value,
              textAlign: TextAlign.end,
              style: context.type.labelLarge?.copyWith(color: color),
            ),
          ),
      ],
    ),
  );
}

class _Chart extends StatelessWidget {
  const _Chart({required this.rows});
  final List<Comparison> rows;

  @override
  Widget build(BuildContext context) {
    final maximum = rows.fold(
      1,
      (maxValue, row) =>
          math.max(maxValue, math.max(row.actual, row.prediction)),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 18,
          runSpacing: 8,
          children: [
            Text(
              '● 실제',
              style: context.type.labelLarge?.copyWith(color: green),
            ),
            Text(
              '● 예측',
              style: context.type.labelLarge?.copyWith(
                color: context.bike.prediction,
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        for (final row in rows)
          Padding(
            padding: const EdgeInsets.only(bottom: 14),
            child: Semantics(
              container: true,
              label:
                  '${row.station.displayName}, 실제 ${row.actual}대, 예측 ${row.prediction}대, 오차 ${signed(row.error)}대',
              child: ExcludeSemantics(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${row.station.stationId} ${row.station.displayName}',
                      style: context.type.labelLarge,
                    ),
                    const SizedBox(height: 5),
                    for (final (label, value, color) in [
                      ('실제', row.actual, green),
                      ('예측', row.prediction, context.bike.prediction),
                    ])
                      Row(
                        children: [
                          Expanded(
                            child: FractionallySizedBox(
                              alignment: Alignment.centerLeft,
                              widthFactor: value / maximum,
                              child: Container(
                                height: 8,
                                decoration: BoxDecoration(
                                  color: color,
                                  borderRadius: BorderRadius.circular(4),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Text(
                            '$label $value대',
                            style: context.type.labelSmall?.copyWith(
                              color: color,
                            ),
                          ),
                        ],
                      ),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class TicketsPage extends ConsumerStatefulWidget {
  const TicketsPage({super.key});

  @override
  ConsumerState<TicketsPage> createState() => _TicketsPageState();
}

class _TicketsPageState extends ConsumerState<TicketsPage> {
  bool _unanswered = true;

  @override
  Widget build(BuildContext context) => AdminFrame(
    index: 2,
    body: PageContent(
      maxWidth: 960,
      children: [
        const PageHeading('문의 관리', subtitle: '문의 내역을 확인하고 답변을 남기세요.'),
        const SizedBox(height: 20),
        ...ref
            .watch(ticketsProvider)
            .when<List<Widget>>(
              loading: () => [
                const MessagePanel('문의 목록을 불러오는 중', loading: true),
              ],
              error: (_, _) => [
                MessagePanel(
                  '문의 목록을 불러오지 못했어요.',
                  action: () {
                    ref.read(authProvider.notifier).checkSession();
                    ref.invalidate(ticketsProvider);
                  },
                ),
              ],
              data: (all) {
                final pending = all
                    .where((ticket) => !ticket.answered)
                    .toList();
                final visible = _unanswered ? pending : all;
                return [
                  Wrap(
                    spacing: 8,
                    children: [
                      FilterChip(
                        label: Text('미답변 ${pending.length}건'),
                        selected: _unanswered,
                        onSelected: (_) => setState(() => _unanswered = true),
                      ),
                      FilterChip(
                        label: Text('전체 ${all.length}건'),
                        selected: !_unanswered,
                        onSelected: (_) => setState(() => _unanswered = false),
                      ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  if (visible.isEmpty)
                    MessagePanel(_unanswered ? '미답변 문의가 없어요.' : '등록된 문의가 없어요.'),
                  for (final ticket in visible)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Panel(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${ticket.type} · ${ticket.answered ? '답변 완료' : '미답변'}',
                              style: context.type.labelLarge?.copyWith(
                                color: ticket.answered
                                    ? ink
                                    : context.bike.warning,
                              ),
                            ),
                            const SizedBox(height: 5),
                            Text(ticket.title, style: context.type.titleMedium),
                            Text(
                              '${koreanTime(ticket.createdAt)} KST',
                              style: context.type.labelSmall,
                            ),
                            TextButton(
                              onPressed: () => Navigator.pushNamed(
                                context,
                                '/admin/tickets/${ticket.id}',
                              ),
                              child: Text(
                                ticket.answered ? '문의 상세 보기  ›' : '상세 및 답변  ›',
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                ];
              },
            ),
      ],
    ),
  );
}

class TicketPage extends ConsumerStatefulWidget {
  const TicketPage(this.ticketId, {super.key});
  final String ticketId;

  @override
  ConsumerState<TicketPage> createState() => _TicketPageState();
}

class _TicketPageState extends ConsumerState<TicketPage> {
  final _reply = TextEditingController();
  final _form = GlobalKey<FormState>();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _reply.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (_busy || !_form.currentState!.validate()) return;
    final draft = _reply.text.trim();
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await ref
          .read(ticketRepository)
          .reply(widget.ticketId, draft);
      if (!mounted) return;
      ref.invalidate(ticketsProvider);
      if (result.reply != draft) {
        setState(() => _error = '이미 답변이 저장됐어요. 작성한 내용은 아래에서 확인할 수 있어요.');
        return;
      }
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('답변을 저장했어요.')));
      go(context, '/admin/tickets');
    } catch (_) {
      if (mounted) {
        setState(() => _error = '답변을 저장하지 못했어요. 다시 시도해 주세요.');
        await ref.read(authProvider.notifier).checkSession();
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AdminFrame(
    index: 2,
    body: Form(
      key: _form,
      child: PageContent(
        children: [
          const PageHeading('문의 답변'),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: () => go(context, '/admin/tickets'),
              icon: const Icon(Icons.chevron_left),
              label: const Text('문의 목록'),
            ),
          ),
          ...ref
              .watch(ticketsProvider)
              .when<List<Widget>>(
                loading: () => [
                  const MessagePanel('문의 정보를 불러오는 중', loading: true),
                ],
                error: (_, _) => [
                  MessagePanel(
                    '문의 정보를 불러오지 못했어요.',
                    action: () => ref.invalidate(ticketsProvider),
                  ),
                ],
                data: (tickets) {
                  final ticket = tickets
                      .where((ticket) => ticket.id == widget.ticketId)
                      .firstOrNull;
                  if (ticket == null) {
                    return [
                      MessagePanel(
                        '정보를 찾을 수 없어요.',
                        action: () => go(context, '/admin/tickets'),
                        actionLabel: '문의 목록',
                      ),
                    ];
                  }
                  return [
                    Panel(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${ticket.type} · ${ticket.answered ? '답변 완료' : '미답변'}',
                            style: context.type.labelSmall,
                          ),
                          const SizedBox(height: 8),
                          Text(ticket.title, style: context.type.titleMedium),
                          const SizedBox(height: 8),
                          Text(ticket.body),
                          const SizedBox(height: 8),
                          Text(
                            '${koreanTime(ticket.createdAt)} KST',
                            style: context.type.labelSmall,
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 20),
                    if (ticket.answered)
                      Panel(
                        color: mint,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('등록된 답변', style: context.type.titleMedium),
                            Text(ticket.reply!),
                            if (ticket.repliedAt case final time?)
                              Text(
                                '${koreanTime(time)} KST',
                                style: context.type.labelSmall,
                              ),
                          ],
                        ),
                      ),
                    if (_error case final error?) FormError(error),
                    if (!ticket.answered || _error != null)
                      FieldLabel(
                        ticket.answered ? '작성 중이던 답변' : '답변 내용',
                        child: TextFormField(
                          controller: _reply,
                          maxLength: 1000,
                          minLines: 4,
                          maxLines: 8,
                          readOnly: _busy || ticket.answered,
                          validator: requiredInput,
                          decoration: const InputDecoration(
                            hintText: '답변을 입력해 주세요',
                          ),
                        ),
                      ),
                    if (!ticket.answered)
                      PrimaryAction(
                        _busy ? '저장 중' : '답변 보내기',
                        onPressed: _send,
                        busy: _busy,
                      ),
                  ];
                },
              ),
        ],
      ),
    ),
  );
}
