import 'dart:io';
import 'dart:math';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'api.dart';
import 'provider_status.dart';

String requestId() {
  final r = Random.secure();
  final v = List.generate(16, (_) => r.nextInt(256));
  v[6] = 64 | (v[6] & 15);
  v[8] = 128 | (v[8] & 63);
  final s = v.map((x) => x.toRadixString(16).padLeft(2, '0')).join();
  return '${s.substring(0, 8)}-${s.substring(8, 12)}-${s.substring(12, 16)}-${s.substring(16, 20)}-${s.substring(20)}';
}

class ChatPage extends StatefulWidget {
  final Api api;
  final List<dynamic> keys;
  final bool ar;
  const ChatPage({
    super.key,
    required this.api,
    required this.keys,
    required this.ar,
  });
  @override
  State<ChatPage> createState() => _ChatPage();
}

class _ChatPage extends State<ChatPage> with WidgetsBindingObserver {
  final input = TextEditingController();
  List<dynamic> chats = [], messages = [], models = [];
  String? credential, model, id;
  String live = '', status = '', retry = '';
  bool busy = false, automatic = true;
  ChatStream? stream;
  String t(String e, String a) => widget.ar ? a : e;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    credential = widget.keys.firstOrNull?['id'];
    load();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && !busy) load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    stream?.stop();
    input.dispose();
    super.dispose();
  }

  Future<List<dynamic>> pages(String path) async {
    final acc = <dynamic>[];
    for (int offset = 0; ; offset += 100) {
      final part =
          await widget.api.call('$path?limit=100&offset=$offset') as List;
      acc.addAll(part);
      if (part.length < 100) return acc;
    }
  }

  Future<void> load() async {
    final chat = id, key = credential;
    try {
      final c = await pages('conversations');
      final m = key == null
          ? []
          : await widget.api.call('models?credential_id=$key');
      final h = chat == null ? [] : await pages('conversations/$chat/messages');
      if (mounted && id == chat && credential == key)
        setState(() {
          chats = c;
          models = m;
          messages = h;
          if (!models.any((e) => e['id'] == model))
            model = models.firstOrNull?['id'];
        });
    } catch (_) {
      if (mounted)
        setState(() => status = t('Could not synchronize', 'تعذّرت المزامنة'));
    }
  }

  Future<void> send(String text) async {
    if (busy || text.trim().isEmpty || (!automatic && model == null)) return;
    final active = ChatStream();
    stream = active;
    setState(() {
      busy = true;
      status = '';
      retry = '';
      live = '';
    });
    try {
      if (id == null) {
        final title = String.fromCharCodes(text.runes.take(80));
        final row = await widget.api.call('conversations', 'POST', {
          'title': title,
        });
        id = row['id'];
      }
      if (!mounted || active.stopped) return;
      input.clear();
      setState(
        () => messages = [
          ...messages,
          {'role': 'user', 'content': text},
        ],
      );
      final payload = <String, dynamic>{
        'content': text,
        'routing_mode': automatic ? 'auto' : 'manual',
        'request_id': requestId(),
        if (!automatic) 'credential_id': credential,
        if (!automatic) 'model_id': model,
      };
      await for (final part in active.receive(widget.api, id!, payload)) {
        if (mounted) setState(() => live += part);
      }
      if (mounted && active.fallbackAttempts > 0) {
        setState(() => status = "${t('Fallback attempts', 'محاولات التبديل')}: ${active.fallbackAttempts}");
      }
    } catch (error) {
      if (mounted)
        setState(() {
          retry = text;
          status = active.stopped
              ? t('Stopped', 'تم الإيقاف')
              : error is HttpException
                ? providerStatus(error.message, widget.ar)
                : t('Response interrupted', 'توقف الرد');
        });
    } finally {
      if (mounted) {
        await load();
        if (mounted)
          setState(() {
            busy = false;
            live = '';
          });
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(t('NOVA · Chat', 'NOVA · المحادثات')),
      actions: [
        IconButton(
          tooltip: t('New conversation', 'محادثة جديدة'),
          icon: const Icon(Icons.edit_square),
          onPressed: busy
              ? null
              : () => setState(() {
                  id = null;
                  messages = [];
                  retry = '';
                  status = '';
                }),
        ),
      ],
    ),
    drawer: Drawer(
      child: SafeArea(
        child: ListView(
          children: [
            ListTile(title: Text(t('History', 'السجل'))),
            for (final c in chats)
              ListTile(
                title: Text(c['title']),
                onTap: busy
                    ? null
                    : () {
                        Navigator.pop(context);
                        setState(() {
                          id = c['id'];
                          messages = [];
                          retry = '';
                        });
                        load();
                      },
              ),
          ],
        ),
      ),
    ),
    body: SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          children: [
            DropdownButton<bool>(
              isExpanded: true,
              value: automatic,
              items: [
                DropdownMenuItem(value: true, child: Text(t('Automatic free failover', 'تبديل مجاني تلقائي'))),
                DropdownMenuItem(value: false, child: Text(t('Choose a free model', 'اختيار نموذج مجاني'))),
              ],
              onChanged: busy ? null : (value) => setState(() {
                automatic = value ?? true;
                if (automatic) status = '';
              }),
            ),
            if (!automatic) DropdownButton<String>(
              isExpanded: true,
              hint: Text(t('Credential', 'المفتاح')),
              value: credential,
              items: [
                for (final k in widget.keys)
                  DropdownMenuItem(
                    value: k['id'] as String,
                    child: Text("${k['provider']} · ${k['label']}"),
                  ),
              ],
              onChanged: busy
                  ? null
                  : (v) {
                      setState(() {
                        credential = v;
                        model = null;
                        models = [];
                      });
                      load();
                    },
            ),
            if (!automatic) DropdownButton<String>(
              isExpanded: true,
              hint: Text(
                t('Verify a model in Keys', 'تحقق من نموذج في شاشة المفاتيح'),
              ),
              value: model,
              items: [
                for (final m in models)
                  DropdownMenuItem(
                    value: m['id'] as String,
                    child: Text("${m['remote_id']} · ${m['pricing']}"),
                  ),
              ],
              onChanged: busy ? null : (v) => setState(() => model = v),
            ),
            Expanded(
              child: ListView(
                children: [
                  for (final m in messages)
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              m['role'] == 'user' ? t('You', 'أنت') : 'NOVA',
                            ),
                            if (m['provider'] != null && m['model'] != null)
                              Text("${m['provider']} · ${m['model']}"),
                            if (m['outcome'] != null && m['outcome'] != 'ok')
                              Text(m['outcome']),
                            MarkdownBody(
                              data: m['content'],
                              selectable: true,
                              imageBuilder: (uri, title, alt) =>
                                  Text(alt ?? ''),
                            ),
                          ],
                        ),
                      ),
                    ),
                  if (busy) SelectableText(live.isEmpty ? '…' : live),
                ],
              ),
            ),
            if (status.isNotEmpty) Text(status),
            if (retry.isNotEmpty && !busy)
              TextButton(
                onPressed: () => send(retry),
                child: Text(t('Retry as new turn', 'إعادة المحاولة كطلب جديد')),
              ),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: input,
                    minLines: 1,
                    maxLines: 4,
                    maxLength: 12000,
                    decoration: InputDecoration(
                      labelText: t('Message', 'الرسالة'),
                    ),
                  ),
                ),
                IconButton(
                  tooltip: busy ? t('Stop', 'إيقاف') : t('Send', 'إرسال'),
                  icon: Icon(busy ? Icons.stop : Icons.send),
                  onPressed: busy
                      ? () => stream?.stop()
                      : (!automatic && model == null)
                      ? null
                      : () => send(input.text),
                ),
              ],
            ),
          ],
        ),
      ),
    ),
  );
}
