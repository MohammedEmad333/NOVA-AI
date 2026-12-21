import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'chat.dart';
import 'provider_status.dart';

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
  bool busy = false, signup = false;
  String provider = 'openrouter', status = '';
  String? editing, tested, chosen;
  List<dynamic> discovered = [], verifiable = [];
  String? testedBilling;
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
    if (providers.isNotEmpty && !providers.any((p) => p['id'] == provider)) {
      provider = providers.first['id'];
    }
  }

  Future<void> run(Future<void> Function() task) async {
    if (busy) return;
    setState(() {
      busy = true;
      status = '';
    });
    try {
      await task();
    } on HttpException catch (error) {
      status = providerStatus(error.message, widget.ar);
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
                  Text("${k['label']} · ${providerNames[k['provider']] ?? k['provider']}"),
                  Text(t('Key saved', 'تم حفظ المفتاح') + ' · ' +
                    (k['available'] == true
                      ? t('Provider available', 'المزوّد متاح')
                      : t('Provider unavailable', 'المزوّد غير متاح'))),
                  Text(providerStatus(
                    (tested == k['id'] ? testedBilling : k['billing_status']) as String? ?? '',
                    widget.ar,
                  )),
                  Text(k['last_verified'] is int
                    ? t('Last model verification', 'آخر تحقق من النموذج') + ' · ' +
                      MaterialLocalizations.of(context).formatShortDate(
                        DateTime.fromMillisecondsSinceEpoch((k['last_verified'] as int) * 1000),
                      )
                    : t('No verified models', 'لا توجد نماذج متحقق منها')),
                  if (tested == k['id'] && discovered.isNotEmpty)
                    ExpansionTile(
                      title: Text(t('Discovered models', 'النماذج المكتشفة')),
                      children: [for (final model in discovered) ListTile(title: Text(model as String))],
                    ),
                  Wrap(
                    children: [
                      if (k['provider'] == 'gemini') ...[
                        button(t('Link Google in browser', 'ربط Google في المتصفح'), () async {
                          await const MethodChannel('nova/browser').invokeMethod<void>(
                            'openProviderSettings', {'origin': api.origin},
                          );
                          status = t(
                            'Sign in to NOVA in your browser and link the Gemini key, then return and refresh.',
                            'سجّل الدخول إلى NOVA في المتصفح واربط مفتاح Gemini، ثم عُد وحدّث القائمة.',
                          );
                        }),
                        if (k['billing_status'] != 'provider_billing_verification_required')
                          button(t('Unlink Google', 'إلغاء ربط Google'), () async {
                            await api.call("credentials/${k['id']}/google-link", 'DELETE');
                            tested = chosen = null;
                            await refresh();
                          }),
                      ],
                      button(t('Test', 'اختبار'), () async {
                        final r = await api.call(
                          "credentials/${k['id']}/test",
                          'POST',
                        );
                        tested = k['id'];
                        discovered = r['models'];
                        verifiable = r['verifiable_models'];
                        testedBilling = r['billing_status'];
                        chosen = verifiable.firstOrNull;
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
                        tested = chosen = null;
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
                  for (final m in verifiable)
                    DropdownMenuItem(value: m as String, child: Text(m)),
                ],
                onChanged: (v) => setState(() => chosen = v),
              ),
              button(
                t(
                  'Verify model · short request (up to 256 tokens)',
                  'تحقق من النموذج · طلب قصير (حتى 256 رمزًا)',
                ),
                () async {
                  await api.call('credentials/$tested/verify-model', 'POST', {
                    'model': chosen,
                  });
                  chosen = null;
                  await refresh();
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
                      child: Text(providerNames[p['id']] ?? p['id']),
                    ),
                ],
                onChanged: editing != null
                    ? null
                    : (p) => setState(() {
                        provider = p!;
                      }),
              ),
            for (final p in providers.where((p) => p['id'] == provider))
              Text(providerStatus(p['free_policy'] as String, widget.ar)),
            button(t('Refresh provider status', 'تحديث حالة المزوّدين'), () async {
              tested = chosen = null;
              await refresh();
            }),
            field(t('Label', 'اسم المفتاح'), label),
            field(
              t(
                'New API key (Cloudflare: account ID:token)',
                'مفتاح API جديد (Cloudflare: معرّف الحساب:الرمز)',
              ),
              keyText,
              secret: true,
            ),
            button(t('Save key', 'حفظ المفتاح'), () async {
              final data = {
                'label': label.text,
                if (editing == null || keyText.text.isNotEmpty) 'key': keyText.text,
                if (editing == null) 'provider': provider,
              };
              await api.call(
                editing == null ? 'credentials' : 'credentials/$editing',
                editing == null ? 'POST' : 'PUT',
                data,
              );
              clearKey();
              tested = chosen = null;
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
