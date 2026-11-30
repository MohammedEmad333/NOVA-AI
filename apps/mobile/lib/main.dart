import 'package:material_ui/material_ui.dart';

import 'api.dart';

void main() => runApp(const Nova());

class Nova extends StatefulWidget {
  const Nova({super.key});
  @override
  State<Nova> createState() => _Nova();
}

class _Nova extends State<Nova> {
  bool ar = false;
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'NOVA AI',
    locale: Locale(ar ? 'ar' : 'en'),
    supportedLocales: const [Locale('en'), Locale('ar')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    theme: ThemeData(colorSchemeSeed: const Color(0xff095c53)),
    home: Home(ar: ar, toggle: () => setState(() => ar = !ar)),
  );
}

class Home extends StatefulWidget {
  final bool ar;
  final VoidCallback toggle;
  const Home({required this.ar, required this.toggle, super.key});
  @override
  State<Home> createState() => _Home();
}

class _Home extends State<Home> {
  final api = Api(),
      email = TextEditingController(),
      password = TextEditingController(),
      label = TextEditingController(),
      keyText = TextEditingController();
  bool busy = false, signup = false;
  String provider = 'groq', status = '';
  String? editing;
  List<dynamic> keys = [], providers = [];
  String t(String en, String ar) => widget.ar ? ar : en;
  @override
  void dispose() {
    for (final c in [email, password, label, keyText]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> refresh() async {
    keys = await api.call('credentials');
    providers = await api.call('providers');
  }

  Future<void> run(Future<void> Function() task) async {
    if (busy) return;
    setState(() {
      busy = true;
      status = '';
    });
    try {
      await task();
    } catch (_) {
      status = t(
        'Request failed. Check your details and connection.',
        'تعذّر الطلب. تحقق من البيانات والاتصال.',
      );
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget field(String name, TextEditingController c, {bool secret = false}) =>
      TextField(
        controller: c,
        obscureText: secret,
        autocorrect: !secret,
        enableSuggestions: !secret,
        decoration: InputDecoration(labelText: name),
      );
  Widget button(String name, Future<void> Function() action) => FilledButton(
    onPressed: busy ? null : () => run(action),
    child: Text(name),
  );
  void clearKey() {
    keyText.clear();
    label.clear();
    editing = null;
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('NOVA AI'),
      actions: [
        TextButton(
          onPressed: widget.toggle,
          child: Text(widget.ar ? 'English' : 'العربية'),
        ),
      ],
    ),
    body: SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          if (api.token == null) ...[
            field(t('Email', 'البريد الإلكتروني'), email),
            field(t('Password', 'كلمة المرور'), password, secret: true),
            button(
              signup ? t('Register', 'تسجيل') : t('Sign in', 'دخول'),
              () async {
                final data = {'email': email.text, 'password': password.text};
                if (signup) await api.call('accounts', 'POST', data);
                final result = await api.call('mobile/sessions', 'POST', data);
                api.token = result['token'];
                password.clear();
                await refresh();
              },
            ),
            TextButton(
              onPressed: () => setState(() => signup = !signup),
              child: Text(
                signup
                    ? t('Existing account', 'لدي حساب')
                    : t('Create account', 'إنشاء حساب'),
              ),
            ),
          ] else ...[
            Text(
              t('Provider credentials', 'مفاتيح المزوّدين'),
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            for (final k in keys)
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text("${k['label']} · ${k['provider']}"),
                  Wrap(
                    children: [
                      button(t('Test', 'اختبار'), () async {
                        final r = await api.call(
                          "credentials/${k['id']}/test",
                          'POST',
                        );
                        status =
                            t('Models returned', 'عدد النماذج') +
                            ' ' +
                            r['models'].length.toString();
                      }),
                      TextButton(
                        onPressed: busy
                            ? null
                            : () => setState(() {
                                editing = k['id'];
                                provider = k['provider'];
                                label.text = k['label'];
                                keyText.clear();
                              }),
                        child: Text(t('Edit', 'تعديل')),
                      ),
                      button(t('Delete', 'حذف'), () async {
                        if (await showDialog<bool>(
                              context: context,
                              builder: (ctx) => AlertDialog(
                                title: Text(
                                  t('Delete credential?', 'حذف المفتاح؟'),
                                ),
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
                            ) !=
                            true)
                          return;
                        await api.call("credentials/${k['id']}", 'DELETE');
                        clearKey();
                        await refresh();
                      }),
                    ],
                  ),
                ],
              ),
            if (providers.isNotEmpty)
              DropdownButton<String>(
                value: provider,
                items: [
                  for (final p in providers)
                    DropdownMenuItem(
                      value: p['id'] as String,
                      child: Text(p['id']),
                    ),
                ],
                onChanged: editing != null
                    ? null
                    : (p) => setState(() => provider = p!),
              ),
            field(t('Label', 'اسم المفتاح'), label),
            field(t('New API key', 'مفتاح API جديد'), keyText, secret: true),
            button(t('Save key', 'حفظ المفتاح'), () async {
              final data = {
                'label': label.text,
                'key': keyText.text,
                if (editing == null) 'provider': provider,
              };
              await api.call(
                editing == null ? 'credentials' : 'credentials/$editing',
                editing == null ? 'POST' : 'PUT',
                data,
              );
              clearKey();
              await refresh();
            }),
            if (editing != null)
              TextButton(
                onPressed: () => setState(clearKey),
                child: Text(t('Cancel', 'إلغاء')),
              ),
            button(t('Sign out', 'خروج'), () async {
              await api.call('sessions', 'DELETE');
              api.token = null;
              clearKey();
              keys = [];
            }),
          ],
          if (status.isNotEmpty)
            Semantics(liveRegion: true, child: Text(status)),
        ],
      ),
    ),
  );
}
