// 작업일 2026-12-10 · 작업자 최현준

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/demo_data.dart';
import '../app/ui.dart';

String _requestId() => DateTime.now().microsecondsSinceEpoch.toString();

class SupportPage extends ConsumerStatefulWidget {
  const SupportPage({super.key});

  @override
  ConsumerState<SupportPage> createState() => _SupportPageState();
}

class _SupportPageState extends ConsumerState<SupportPage> {
  final _form = GlobalKey<FormState>();
  final _title = TextEditingController();
  final _body = TextEditingController();
  final _email = TextEditingController();
  String? _type, _error;
  (String, String, String, String)? _previous;
  String? _id;
  bool _busy = false;

  @override
  void dispose() {
    _title.dispose();
    _body.dispose();
    _email.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy || !_form.currentState!.validate()) return;
    final input = (
      _type!,
      _title.text.trim(),
      _body.text.trim(),
      _email.text.trim(),
    );
    if (_previous != input) {
      _previous = input;
      _id = _requestId();
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final ticket = await ref
          .read(ticketRepository)
          .create(
            requestId: _id!,
            type: input.$1,
            title: input.$2,
            body: input.$3,
            email: input.$4.isEmpty ? null : input.$4,
          );
      if (!mounted) return;
      ref.invalidate(ticketsProvider);
      Navigator.pushReplacementNamed(
        context,
        '/support/confirmation',
        arguments: ticket,
      );
    } catch (_) {
      if (mounted) setState(() => _error = '문의가 저장되지 않았어요. 다시 시도해 주세요.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    bottomNavigationBar: const BikeNav(index: 1),
    body: Form(
      key: _form,
      child: PageContent(
        children: [
          const PageHeading('문의하기', subtitle: '서비스 이용 중 궁금한 점을 남겨 주세요.'),
          const SizedBox(height: 28),
          FieldLabel(
            '문의 유형',
            child: DropdownButtonFormField<String>(
              initialValue: _type,
              isExpanded: true,
              decoration: const InputDecoration(
                hintText: '유형 선택',
                semanticCounterText: '문의 유형',
              ),
              items: [
                for (final type in ['서비스 이용', '대여소 정보', '예측 문의', '기타'])
                  DropdownMenuItem(value: type, child: Text(type)),
              ],
              onChanged: _busy ? null : (type) => setState(() => _type = type),
              validator: (type) => type == null ? '문의 유형을 선택해 주세요.' : null,
            ),
          ),
          FieldLabel(
            '제목',
            child: TextFormField(
              controller: _title,
              readOnly: _busy,
              maxLength: 80,
              textInputAction: TextInputAction.next,
              validator: requiredInput,
              decoration: const InputDecoration(hintText: '제목을 입력해 주세요'),
            ),
          ),
          FieldLabel(
            '내용',
            child: TextFormField(
              controller: _body,
              readOnly: _busy,
              maxLength: 1000,
              minLines: 3,
              maxLines: 6,
              validator: requiredInput,
              decoration: const InputDecoration(hintText: '문의 내용을 입력해 주세요'),
            ),
          ),
          FieldLabel(
            '이메일 (선택)',
            child: TextFormField(
              controller: _email,
              readOnly: _busy,
              keyboardType: TextInputType.emailAddress,
              textInputAction: TextInputAction.done,
              decoration: const InputDecoration(hintText: 'name@example.com'),
              validator: (input) {
                final email = input?.trim() ?? '';
                return email.isEmpty ||
                        RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$').hasMatch(email)
                    ? null
                    : '이메일 형식을 확인해 주세요.';
              },
            ),
          ),
          Text('시연에서는 문의 접수만 제공해요.', style: context.type.labelSmall),
          const SizedBox(height: 16),
          if (_error case final error?) FormError(error),
          PrimaryAction(
            _busy ? '접수 중' : '문의 등록',
            onPressed: _submit,
            busy: _busy,
          ),
        ],
      ),
    ),
  );
}

Future<void> showRelocation(
  BuildContext context,
  StationSnapshot station,
  ForecastPoint forecast,
) async {
  final ticket = await showModalBottomSheet<Ticket>(
    context: context,
    useSafeArea: true,
    isScrollControlled: true,
    barrierColor: Colors.black.withValues(alpha: .4),
    builder: (context) =>
        _RelocationSheet(station: station, forecast: forecast),
  );
  if (context.mounted && ticket != null) {
    Navigator.pushNamed(context, '/support/confirmation', arguments: ticket);
  }
}

class _RelocationSheet extends ConsumerStatefulWidget {
  const _RelocationSheet({required this.station, required this.forecast});
  final StationSnapshot station;
  final ForecastPoint forecast;

  @override
  ConsumerState<_RelocationSheet> createState() => _RelocationSheetState();
}

class _RelocationSheetState extends ConsumerState<_RelocationSheet> {
  final _id = _requestId();
  bool _busy = false;
  String? _error;

  Future<void> _submit() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final ticket = await ref
          .read(ticketRepository)
          .create(
            requestId: _id,
            type: '재배치 요청',
            title: '${widget.station.displayName} 재배치 요청',
            body: '${koreanTime(widget.forecast.targetAt)} KST 예상 수량 0대',
            stationId: widget.station.stationId,
          );
      if (!mounted) return;
      ref.invalidate(ticketsProvider);
      Navigator.pop(context, ticket);
    } catch (_) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = '요청을 접수하지 못했어요. 다시 시도해 주세요.';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => SafeArea(
    child: SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          const PageHeading('재배치 요청'),
          const SizedBox(height: 12),
          Text('${widget.station.stationId} ${widget.station.displayName}'),
          Text('${koreanTime(widget.forecast.targetAt)} KST · 0대 예상'),
          const SizedBox(height: 18),
          if (_error case final error?) FormError(error),
          PrimaryAction(
            _busy ? '접수 중' : '재배치 요청 접수',
            onPressed: _submit,
            busy: _busy,
          ),
          TextButton(
            onPressed: _busy ? null : () => Navigator.pop(context),
            child: const Text('닫기'),
          ),
        ],
      ),
    ),
  );
}

class ConfirmationPage extends StatelessWidget {
  const ConfirmationPage(this.ticket, {super.key});
  final Ticket ticket;

  @override
  Widget build(BuildContext context) {
    final relocation = ticket.type == '재배치 요청';
    return Scaffold(
      bottomNavigationBar: const BikeNav(index: 1),
      body: PageContent(
        children: [
          const SizedBox(height: 42),
          const Center(
            child: CircleAvatar(
              radius: 34,
              backgroundColor: mint,
              child: Icon(Icons.check_rounded, size: 38, color: green),
            ),
          ),
          const SizedBox(height: 22),
          PageHeading(relocation ? '재배치 요청을 접수했어요' : '문의가 접수됐어요'),
          const SizedBox(height: 18),
          Panel(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(ticket.title, style: context.type.titleMedium),
                const SizedBox(height: 8),
                Text(
                  '접수 번호 ${ticket.id} · ${koreanTime(ticket.createdAt)} KST',
                ),
                if (relocation) const Text('접수 내역은 관리자 문의 목록에서 확인할 수 있어요.'),
              ],
            ),
          ),
          const SizedBox(height: 24),
          PrimaryAction('지도로 돌아가기', onPressed: () => go(context, '/map')),
        ],
      ),
    );
  }
}
