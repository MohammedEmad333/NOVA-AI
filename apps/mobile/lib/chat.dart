import 'dart:math';

import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'prefs.dart';
import 'provider_status.dart';
import 'theme.dart';

String requestId() {
  final r = Random.secure();
  final v = List.generate(16, (_) => r.nextInt(256));
  v[6] = 64 | (v[6] & 15);
  v[8] = 128 | (v[8] & 63);
  final s = v.map((x) => x.toRadixString(16).padLeft(2, '0')).join();
  return '${s.substring(0, 8)}-${s.substring(8, 12)}-${s.substring(12, 16)}-${s.substring(16, 20)}-${s.substring(20)}';
}

/// Direction of the first strong letter, like HTML dir="auto", so an English
/// reply in the Arabic UI (or the reverse) keeps its punctuation in place.
TextDirection autoDirection(String text, TextDirection fallback) {
  final m = RegExp(
    r'[A-Za-z\u00C0-\u024F\u0370-\u04FF\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]',
  ).firstMatch(text);
  if (m == null) return fallback;
  final c = m[0]!.codeUnitAt(0);
  return c >= 0x0590 ? TextDirection.rtl : TextDirection.ltr;
}

class ChatPage extends StatefulWidget {
  final Api api;
  final List<dynamic> keys;
  final bool ar;
  final Future<void> Function()? onSettings;

  /// False while the key list is still loading, so the "add a key" prompt
  /// does not flash for people who have keys.
  final bool keysLoaded;
  const ChatPage({
    super.key,
    required this.api,
    required this.keys,
    required this.ar,
    this.onSettings,
    this.keysLoaded = true,
  });
  @override
  State<ChatPage> createState() => _ChatPage();
}

class _ChatPage extends State<ChatPage> with WidgetsBindingObserver {
  final input = TextEditingController();
  final scroll = ScrollController();
  List<dynamic> chats = [], messages = [], models = [];
  String? credential, model, id;
  String live = '', status = '', retry = '';
  bool busy = false, automatic = true, loading = false;
  ChatStream? stream;

  bool get ar => NovaPrefs.maybeOf(context)?.ar ?? widget.ar;
  String t(String e, String a) => ar ? a : e;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    credential = widget.keys.firstOrNull?['id'];
    input.addListener(() => setState(() {}));
    load();
  }

  @override
  void didUpdateWidget(ChatPage old) {
    super.didUpdateWidget(old);
    if (!widget.keys.any((k) => k['id'] == credential)) {
      credential = widget.keys.firstOrNull?['id'];
      model = null;
      load();
    }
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
    scroll.dispose();
    super.dispose();
  }

  void toBottom() => WidgetsBinding.instance.addPostFrameCallback((_) {
    if (scroll.hasClients) scroll.jumpTo(scroll.position.maxScrollExtent);
  });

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
      if (mounted && id == chat && credential == key) {
        setState(() {
          loading = false;
          // A later successful sync clears an earlier sync failure.
          if (status == t('Could not synchronize', 'تعذّرت المزامنة'))
            status = '';
          chats = c;
          models = m;
          messages = h;
          if (!models.any((e) => e['id'] == model))
            model = models.firstOrNull?['id'];
        });
        toBottom();
      }
    } catch (_) {
      loading = false;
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
      toBottom();
      final payload = <String, dynamic>{
        'content': text,
        'routing_mode': automatic ? 'auto' : 'manual',
        'request_id': requestId(),
        if (!automatic) 'credential_id': credential,
        if (!automatic) 'model_id': model,
      };
      await for (final part in active.receive(widget.api, id!, payload)) {
        if (mounted) setState(() => live += part);
        toBottom();
      }
      if (mounted && active.fallbackAttempts > 0) {
        setState(
          () => status =
              "${t('Fallback attempts', 'محاولات التبديل')}: ${active.fallbackAttempts}",
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          retry = text;
          status = active.stopped
              ? t('Stopped', 'تم الإيقاف')
              : error is ApiException
              ? providerStatus(error.message, ar)
              : t('Response interrupted', 'توقف الرد');
        });
      }
    } finally {
      if (mounted) {
        await load();
        if (mounted) {
          setState(() {
            busy = false;
            live = '';
          });
        }
      }
    }
  }

  void newChat() => setState(() {
    id = null;
    loading = false;
    messages = [];
    retry = '';
    status = '';
  });

  Future<void> deleteChat() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(t('Delete this conversation?', 'حذف هذه المحادثة؟')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(t('Cancel', 'إلغاء')),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(t('Delete', 'حذف')),
          ),
        ],
      ),
    );
    if (ok != true || id == null) return;
    try {
      final deleted = id;
      await widget.api.call('conversations/$id', 'DELETE');
      // Drop it from the list now; the reload below can be slow.
      chats = chats.where((c) => c['id'] != deleted).toList();
      newChat();
      await load();
    } catch (_) {
      if (mounted)
        setState(() => status = t('Could not delete', 'تعذّر الحذف'));
    }
  }

  Widget drawer(BuildContext context) {
    final prefs = NovaPrefs.maybeOf(context);
    final scheme = Theme.of(context).colorScheme;
    return Drawer(
      child: SafeArea(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 16, 16, 12),
              child: Row(
                children: [
                  NovaLogo(),
                  SizedBox(width: 10),
                  Text(
                    'NOVA AI',
                    style: TextStyle(
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.6,
                    ),
                  ),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: FilledButton.tonalIcon(
                onPressed: busy
                    ? null
                    : () {
                        Navigator.pop(context);
                        newChat();
                      },
                icon: const Icon(Icons.add),
                label: Text(t('New conversation', 'محادثة جديدة')),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 6),
              child: Text(
                t('History', 'السجل'),
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.8,
                  color: scheme.onSurfaceVariant,
                ),
              ),
            ),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.symmetric(horizontal: 8),
                children: [
                  if (chats.isEmpty)
                    Padding(
                      padding: const EdgeInsets.all(12),
                      child: Text(
                        t('No conversations yet.', 'لا توجد محادثات بعد.'),
                        style: TextStyle(color: scheme.onSurfaceVariant),
                      ),
                    ),
                  for (final c in chats)
                    ListTile(
                      dense: true,
                      selected: c['id'] == id,
                      selectedTileColor: scheme.surfaceContainerHigh,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(10),
                      ),
                      title: Text(
                        c['title'],
                        textDirection: autoDirection(
                          c['title'] as String,
                          Directionality.of(context),
                        ),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                      onTap: busy
                          ? null
                          : () {
                              Navigator.pop(context);
                              setState(() {
                                id = c['id'];
                                messages = [];
                                loading = true;
                                retry = '';
                              });
                              load();
                            },
                    ),
                ],
              ),
            ),
            const Divider(height: 1),
            if (widget.onSettings != null)
              ListTile(
                leading: const Icon(Icons.key_outlined),
                title: Text(t('Keys & account', 'المفاتيح والحساب')),
                onTap: busy
                    ? null
                    : () {
                        Navigator.pop(context);
                        widget.onSettings!();
                      },
              ),
            if (prefs != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
                child: Row(
                  children: [
                    IconButton(
                      tooltip: t('Change theme', 'تغيير المظهر'),
                      icon: Icon(
                        Theme.of(context).brightness == Brightness.dark
                            ? Icons.light_mode_outlined
                            : Icons.dark_mode_outlined,
                      ),
                      onPressed: prefs.toggleTheme,
                    ),
                    TextButton.icon(
                      onPressed: prefs.toggleLanguage,
                      icon: const Icon(Icons.language, size: 18),
                      label: Text(ar ? 'English' : 'العربية'),
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }

  // flutter_markdown_plus falls back to Flutter's own Material theme, which this
  // app does not install (light text in dark mode), so pass NOVA's colours. The
  // package merges this over its fallback, so unset fields keep their defaults.
  MarkdownStyleSheet markdownStyle(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final body = theme.textTheme.bodyMedium!.copyWith(
      color: scheme.onSurface,
      fontSize: 15,
      height: 1.45,
    );
    return MarkdownStyleSheet(
      p: body,
      listBullet: body,
      tableBody: body,
      h1: body.copyWith(fontSize: 22, fontWeight: FontWeight.w700),
      h2: body.copyWith(fontSize: 19, fontWeight: FontWeight.w700),
      h3: body.copyWith(fontSize: 17, fontWeight: FontWeight.w600),
      h4: body.copyWith(fontSize: 16, fontWeight: FontWeight.w600),
      h5: body.copyWith(fontWeight: FontWeight.w600),
      h6: body.copyWith(fontWeight: FontWeight.w600),
      blockquote: body,
      img: body,
      checkbox: body.copyWith(color: scheme.primary),
      tableHead: body.copyWith(fontWeight: FontWeight.w600),
      a: body.copyWith(
        color: scheme.primary,
        decoration: TextDecoration.underline,
      ),
      code: body.copyWith(
        fontFamily: 'monospace',
        fontSize: 13.5,
        backgroundColor: scheme.surfaceContainerHigh,
      ),
      codeblockPadding: const EdgeInsets.all(12),
      codeblockDecoration: BoxDecoration(
        color: scheme.surfaceContainer,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: scheme.outlineVariant),
      ),
      blockquoteDecoration: BoxDecoration(
        color: scheme.surfaceContainer,
        border: BorderDirectional(
          start: BorderSide(color: scheme.primary, width: 3),
        ),
      ),
      horizontalRuleDecoration: BoxDecoration(
        border: Border(top: BorderSide(color: scheme.outlineVariant)),
      ),
    );
  }

  Widget bubble(BuildContext context, dynamic m) {
    final scheme = Theme.of(context).colorScheme;
    final user = m['role'] == 'user';
    final dir = autoDirection(
      m['content'] as String,
      Directionality.of(context),
    );
    final content = MarkdownBody(
      data: m['content'],
      selectable: true,
      styleSheet: markdownStyle(context),
      imageBuilder: (uri, title, alt) => Text(alt ?? ''),
    );
    final directed = Directionality(textDirection: dir, child: content);
    if (user) {
      return Align(
        alignment: AlignmentDirectional.centerEnd,
        child: Container(
          constraints: BoxConstraints(
            maxWidth: MediaQuery.sizeOf(context).width * 0.82,
          ),
          margin: const EdgeInsets.symmetric(vertical: 6),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          decoration: BoxDecoration(
            color: scheme.primaryContainer,
            borderRadius: const BorderRadiusDirectional.only(
              topStart: Radius.circular(18),
              topEnd: Radius.circular(18),
              bottomStart: Radius.circular(18),
              bottomEnd: Radius.circular(6),
            ),
          ),
          child: directed,
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const NovaLogo(size: 26),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 6,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    const Text(
                      'NOVA',
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 13,
                      ),
                    ),
                    if (m['provider'] != null && m['model'] != null)
                      Text(
                        "${m['provider']} · ${m['model']}",
                        style: TextStyle(
                          fontSize: 12,
                          color: scheme.onSurfaceVariant,
                        ),
                      ),
                    if (m['outcome'] != null && m['outcome'] != 'ok')
                      Text(
                        m['outcome'],
                        style: TextStyle(fontSize: 12, color: scheme.error),
                      ),
                  ],
                ),
                const SizedBox(height: 4),
                directed,
                IconButton(
                  visualDensity: VisualDensity.compact,
                  tooltip: t('Copy', 'نسخ'),
                  icon: Icon(
                    Icons.copy_outlined,
                    size: 18,
                    color: scheme.onSurfaceVariant,
                  ),
                  onPressed: () => Clipboard.setData(
                    ClipboardData(text: m['content'] as String),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final title = id == null
        ? t('New conversation', 'محادثة جديدة')
        : (chats.firstWhere(
                (c) => c['id'] == id,
                orElse: () => {'title': ''},
              )['title']
              as String);
    final blocked = !automatic && model == null;
    return Scaffold(
      appBar: AppBar(
        title: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [
          if (id != null)
            IconButton(
              tooltip: t('Delete conversation', 'حذف المحادثة'),
              icon: const Icon(Icons.delete_outline),
              onPressed: busy ? null : deleteChat,
            ),
          IconButton(
            tooltip: t('New conversation', 'محادثة جديدة'),
            icon: const Icon(Icons.edit_square),
            onPressed: busy ? null : newChat,
          ),
        ],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Divider(height: 1, color: scheme.outlineVariant),
        ),
      ),
      drawer: drawer(context),
      onDrawerChanged: (open) {
        if (open) FocusManager.instance.primaryFocus?.unfocus();
      },
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
              child: Column(
                children: [
                  DropdownButton<bool>(
                    isExpanded: true,
                    underline: const SizedBox.shrink(),
                    value: automatic,
                    items: [
                      DropdownMenuItem(
                        value: true,
                        child: Text(
                          t('Automatic free failover', 'تبديل مجاني تلقائي'),
                        ),
                      ),
                      DropdownMenuItem(
                        value: false,
                        child: Text(
                          t('Choose a free model', 'اختيار نموذج مجاني'),
                        ),
                      ),
                    ],
                    onChanged: busy
                        ? null
                        : (value) => setState(() {
                            automatic = value ?? true;
                            if (automatic) status = '';
                          }),
                  ),
                  if (!automatic)
                    DropdownButton<String>(
                      isExpanded: true,
                      underline: const SizedBox.shrink(),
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
                  if (!automatic)
                    DropdownButton<String>(
                      isExpanded: true,
                      underline: const SizedBox.shrink(),
                      hint: Text(
                        t(
                          'Verify a model in Keys',
                          'تحقق من نموذج في شاشة المفاتيح',
                        ),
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
                ],
              ),
            ),
            Divider(height: 1, color: scheme.outlineVariant),
            Expanded(
              child: loading && messages.isEmpty
                  ? const Center(child: CircularProgressIndicator())
                  : messages.isEmpty && !busy
                  ? ListView(
                      padding: const EdgeInsets.all(24),
                      children: [
                        const SizedBox(height: 40),
                        const Center(child: NovaLogo(size: 52)),
                        const SizedBox(height: 16),
                        Text(
                          t('Start a conversation', 'ابدأ محادثة'),
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 22,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 8),
                        if (automatic)
                          Text(
                            t(
                              'NOVA chooses only verified free models from your own provider keys. It switches after a quota error, up to three attempts.',
                              'تختار NOVA النماذج المجانية المتحقّق منها باستخدام مفاتيحك. تنتقل تلقائياً عند نفاد الحصة، حتى ثلاث محاولات.',
                            ),
                            textAlign: TextAlign.center,
                            style: TextStyle(color: scheme.onSurfaceVariant),
                          ),
                        if (widget.keysLoaded &&
                            widget.keys.isEmpty &&
                            widget.onSettings != null) ...[
                          const SizedBox(height: 20),
                          Center(
                            child: FilledButton.icon(
                              onPressed: widget.onSettings,
                              icon: const Icon(Icons.key_outlined),
                              label: Text(
                                t('Add a provider key', 'أضف مفتاح مزوّد'),
                              ),
                            ),
                          ),
                        ],
                      ],
                    )
                  : ListView(
                      controller: scroll,
                      padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
                      children: [
                        for (final m in messages) bubble(context, m),
                        if (busy)
                          Padding(
                            padding: const EdgeInsets.symmetric(vertical: 8),
                            child: Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const NovaLogo(size: 26),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: SelectableText(
                                    live.isEmpty ? '…' : live,
                                    textDirection: autoDirection(
                                      live,
                                      Directionality.of(context),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                      ],
                    ),
            ),
            if (status.isNotEmpty || (retry.isNotEmpty && !busy))
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: Wrap(
                  crossAxisAlignment: WrapCrossAlignment.center,
                  spacing: 8,
                  children: [
                    if (status.isNotEmpty)
                      Semantics(
                        liveRegion: true,
                        child: Text(
                          status,
                          style: TextStyle(
                            fontSize: 13,
                            color: scheme.onSurfaceVariant,
                          ),
                        ),
                      ),
                    if (retry.isNotEmpty && !busy)
                      TextButton(
                        onPressed: () => send(retry),
                        child: Text(
                          t('Retry as new turn', 'إعادة المحاولة كطلب جديد'),
                        ),
                      ),
                  ],
                ),
              ),
            if (blocked && widget.onSettings != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
                child: FilledButton.tonal(
                  onPressed: busy ? null : widget.onSettings,
                  child: Text(
                    t(
                      'Verify a free provider model to chat',
                      'تحقق من نموذج مجاني لبدء المحادثة',
                    ),
                  ),
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
              child: Container(
                padding: const EdgeInsetsDirectional.fromSTEB(16, 4, 6, 4),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(24),
                  border: Border.all(color: scheme.outlineVariant),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(
                      child: TextField(
                        controller: input,
                        minLines: 1,
                        maxLines: 5,
                        maxLength: 12000,
                        textInputAction: TextInputAction.newline,
                        decoration: InputDecoration(
                          hintText: t('Message', 'الرسالة'),
                          counterText: '',
                          filled: false,
                          border: InputBorder.none,
                          enabledBorder: InputBorder.none,
                          focusedBorder: InputBorder.none,
                        ),
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.only(bottom: 4),
                      child: IconButton.filled(
                        tooltip: busy ? t('Stop', 'إيقاف') : t('Send', 'إرسال'),
                        icon: Icon(
                          busy
                              ? Icons.stop_rounded
                              : Icons.arrow_upward_rounded,
                        ),
                        onPressed: busy
                            ? () => stream?.stop()
                            : (blocked || input.text.trim().isEmpty)
                            ? null
                            : () => send(input.text),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
