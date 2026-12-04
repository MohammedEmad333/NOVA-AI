import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'chat.dart';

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
    darkTheme: ThemeData(
      brightness: Brightness.dark,
      colorSchemeSeed: const Color(0xff42b9a8),
    ),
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
      code = TextEditingController(),
      email = TextEditingController(),
      password = TextEditingController(),
      label = TextEditingController(),
      keyText = TextEditingController();
  bool busy = false, signup = false, freeTierConfirmed = false;
  String provider = 'groq', status = '';
  String? editing, tested, chosen;
  List<dynamic> discovered = [];
  bool recovering = false;
  List<dynamic> keys = [], providers = [];
  String t(String en, String ar) => widget.ar ? ar : en;
  @override
  void dispose() {
    for (final c in [email, password, label, keyText, code]) {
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
                if (signup) {
                  await api.call('accounts', 'POST', data);
                  signup = false;
                  status = t(
                    'Check your email and confirm the code.',
                    'تحقق من بريدك وأكد الرمز.',
                  );
                  return;
                }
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
            ExpansionTile(
              title: Text(
                t(
                  'Verify email or reset password',
                  'تأكيد البريد أو استعادة كلمة المرور',
                ),
              ),
              children: [
                SwitchListTile(
                  title: Text(t('Password recovery', 'استعادة كلمة المرور')),
                  value: recovering,
                  onChanged: (v) => setState(() => recovering = v),
                ),
                button(t('Request email code', 'طلب رمز بالبريد'), () async {
                  await api.call('accounts/request-code', 'POST', {
                    'email': email.text,
                    'purpose': recovering ? 'recover' : 'verify',
                  });
                  status = t('Check your email', 'تحقق من البريد');
                }),
                field(t('Email code', 'رمز البريد'), code, secret: true),
                button(t('Confirm code', 'تأكيد الرمز'), () async {
                  await api.call('accounts/redeem', 'POST', {
                    'token': code.text,
                    'password': password.text,
                  });
                  code.clear();
                  status = t('Complete. Sign in.', 'تم. سجل الدخول.');
                }),
              ],
            ),
          ] else ...[
            FilledButton.icon(
              icon: const Icon(Icons.forum_outlined),
              label: Text(t('Open chat', 'فتح المحادثات')),
              onPressed: () async {
                await Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) =>
                        ChatPage(api: api, keys: keys, ar: widget.ar),
                  ),
                );
                if (mounted) setState(() {});
              },
            ),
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
                        tested = k['id'];
                        discovered = r['models'];
                        chosen = discovered.firstOrNull;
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
                                freeTierConfirmed = k['free_tier_confirmed'] == true;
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
            if (chosen != null) ...[
              DropdownButton<String>(
                isExpanded: true,
                value: chosen,
                items: [
                  for (final m in discovered)
                    DropdownMenuItem(value: m as String, child: Text(m)),
                ],
                onChanged: (v) => setState(() => chosen = v),
              ),
              button(
                t(
                  'Verify model · short request (up to 32 tokens)',
                  'تحقق من النموذج · طلب قصير (حتى 32 رمزًا)',
                ),
                () async {
                  await api.call('credentials/$tested/verify-model', 'POST', {
                    'model': chosen,
                  });
                  chosen = null;
                  status = t('Verified', 'تم التحقق');
                },
              ),
            ],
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
                    : (p) => setState(() {
                        provider = p!;
                        freeTierConfirmed = false;
                      }),
              ),
            if (provider == 'groq' || provider == 'gemini')
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: freeTierConfirmed,
                onChanged: busy ? null : (value) => setState(() => freeTierConfirmed = value ?? false),
                title: Text(t(
                  "I confirm this key belongs to my provider's Free tier",
                  "أؤكد أن هذا المفتاح تابع للخطة المجانية لدى المزوّد",
                )),
              ),
            if (provider == 'openrouter')
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(t(
                  "Only explicitly :free models are eligible.",
                  "تُقبل فقط النماذج المصنّفة صراحةً :free.",
                )),
              ),
            field(t('Label', 'اسم المفتاح'), label),
            field(
              t(
                'New API key (Cloudflare: account ID:token)',
                'مفتاح جديد (Cloudflare: معرّف الحساب:الرمز)',
              ),
              keyText,
              secret: true,
            ),
            button(t('Save key', 'حفظ المفتاح'), () async {
              final data = {
                'label': label.text,
                'key': keyText.text,
                if (editing == null) 'provider': provider,
                'free_tier_confirmed': freeTierConfirmed,
              };
              await api.call(
                editing == null ? 'credentials' : 'credentials/$editing',
                editing == null ? 'POST' : 'PUT',
                data,
              );
              clearKey();
              freeTierConfirmed = false;
              await refresh();
            }),
            if (editing != null)
              TextButton(
                onPressed: () => setState(clearKey),
                child: Text(t('Cancel', 'إلغاء')),
              ),
            ExpansionTile(
              title: Text(t('Delete account', 'حذف الحساب')),
              children: [
                field(
                  t('Confirm password', 'تأكيد كلمة المرور'),
                  password,
                  secret: true,
                ),
                button(
                  t('Delete account permanently', 'حذف الحساب نهائيًا'),
                  () async {
                    if (await showDialog<bool>(
                          context: context,
                          builder: (ctx) => AlertDialog(
                            title: Text(
                              t(
                                'Delete account and conversations?',
                                'حذف الحساب والمحادثات؟',
                              ),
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
                    await api.call('accounts/delete', 'POST', {
                      'password': password.text,
                    });
                    password.clear();
                    api.token = null;
                    clearKey();
                    keys = [];
                    chosen = null;
                    tested = null;
                    discovered = [];
                  },
                ),
              ],
            ),
            button(t('Sign out', 'خروج'), () async {
              await api.call('sessions', 'DELETE');
              api.token = null;
              clearKey();
              keys = [];
              chosen = null;
              tested = null;
              discovered = [];
            }),
          ],
          if (status.isNotEmpty)
            Semantics(liveRegion: true, child: Text(status)),
        ],
      ),
    ),
  );
}
