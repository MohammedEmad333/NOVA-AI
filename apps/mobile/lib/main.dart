import 'dart:io';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'chat.dart';
import 'prefs.dart';
import 'session.dart';
import 'provider_status.dart';
import 'settings.dart';
import 'theme.dart';

void main() => runApp(const Nova());

class Nova extends StatefulWidget {
  const Nova({super.key});
  @override
  State<Nova> createState() => _Nova();
}

class _Nova extends State<Nova> {
  // Until a choice is saved, follow the phone's language and theme.
  bool ar =
      WidgetsBinding.instance.platformDispatcher.locale.languageCode == 'ar';
  ThemeMode mode = ThemeMode.system;

  @override
  void initState() {
    super.initState();
    restorePrefs();
  }

  Future<void> restorePrefs() async {
    final saved = await PrefsStore.load();
    if (!mounted) return;
    setState(() {
      if (saved.language != null) ar = saved.language == 'ar';
      mode = switch (saved.theme) {
        'light' => ThemeMode.light,
        'dark' => ThemeMode.dark,
        _ => mode,
      };
    });
  }

  void savePrefs() => PrefsStore.save(ar ? 'ar' : 'en', mode.name);

  void toggleTheme() {
    final systemDark =
        WidgetsBinding.instance.platformDispatcher.platformBrightness ==
        Brightness.dark;
    final dark =
        mode == ThemeMode.dark || (mode == ThemeMode.system && systemDark);
    setState(() => mode = dark ? ThemeMode.light : ThemeMode.dark);
    savePrefs();
  }

  void toggleLanguage() {
    setState(() => ar = !ar);
    savePrefs();
  }

  @override
  Widget build(BuildContext context) => NovaPrefs(
    ar: ar,
    toggleLanguage: toggleLanguage,
    toggleTheme: toggleTheme,
    child: MaterialApp(
      title: 'NOVA AI',
      locale: Locale(ar ? 'ar' : 'en'),
      supportedLocales: const [Locale('en'), Locale('ar')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: novaTheme(Brightness.light),
      darkTheme: novaTheme(Brightness.dark),
      themeMode: mode,
      home: const Home(),
    ),
  );
}

class Home extends StatefulWidget {
  final Api? api;
  const Home({super.key, this.api});
  @override
  State<Home> createState() => _Home();
}

class _Home extends State<Home> {
  late final api = widget.api ?? Api();
  List<dynamic> keys = [];
  bool signedIn = false, restoring = true;

  @override
  void initState() {
    super.initState();
    restore();
  }

  // Signs back in with the remembered token, then keeps the store in step.
  Future<void> restore() async {
    final saved = await SessionStore.load();
    var ok = false;
    if (saved != null) {
      api.token = saved;
      try {
        keys = await api.call('credentials');
        ok = true;
      } on HttpException {
        ok = api.token != null; // A 401 clears the token; other errors keep it.
      } catch (_) {
        ok = true; // Offline: stay signed in, chat reloads when back online.
      }
      if (!ok) await SessionStore.clear();
    }
    api.onToken = (token) {
      if (token != null) {
        SessionStore.save(token);
        return;
      }
      SessionStore.clear();
      if (mounted && signedIn) {
        setState(() {
          signedIn = false;
          keys = [];
        });
      }
    };
    if (mounted) {
      setState(() {
        signedIn = ok;
        restoring = false;
      });
    }
  }

  Future<void> loadKeys() async {
    try {
      final k = await api.call('credentials');
      if (mounted) setState(() => keys = k);
    } catch (_) {}
  }

  Future<void> openSettings() async {
    final result = await Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => SettingsPage(api: api)),
    );
    if (!mounted) return;
    if (result == signedOut || api.token == null) {
      setState(() {
        signedIn = false;
        keys = [];
      });
    } else {
      await loadKeys();
    }
  }

  @override
  Widget build(BuildContext context) {
    final prefs = NovaPrefs.of(context);
    if (restoring) {
      return const Scaffold(body: Center(child: NovaLogo(size: 64)));
    }
    if (!signedIn) {
      return AuthPage(
        api: api,
        onSignedIn: () async {
          await loadKeys();
          if (mounted) setState(() => signedIn = true);
        },
      );
    }
    return ChatPage(
      api: api,
      keys: keys,
      ar: prefs.ar,
      onSettings: openSettings,
    );
  }
}

class AuthPage extends StatefulWidget {
  final Api api;
  final Future<void> Function() onSignedIn;
  const AuthPage({super.key, required this.api, required this.onSignedIn});
  @override
  State<AuthPage> createState() => _AuthPage();
}

class _AuthPage extends State<AuthPage> {
  final email = TextEditingController(),
      password = TextEditingController(),
      code = TextEditingController();
  bool busy = false, signup = false, recovering = false;
  String status = '';

  bool get ar => NovaPrefs.of(context).ar;
  String t(String en, String arabic) => ar ? arabic : en;

  @override
  void dispose() {
    for (final c in [email, password, code]) {
      c.dispose();
    }
    super.dispose();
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
      status = providerStatus(error.message, ar);
    } catch (_) {
      status = t(
        'Request failed. Check your details and connection.',
        'تعذّر الطلب. تحقق من البيانات والاتصال.',
      );
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget field(
    String name,
    TextEditingController c, {
    bool secret = false,
    TextInputType? type,
  }) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: TextField(
      controller: c,
      obscureText: secret,
      autocorrect: !secret,
      enableSuggestions: !secret,
      keyboardType: type,
      decoration: InputDecoration(labelText: name),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final prefs = NovaPrefs.of(context);
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        actions: [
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
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 440),
            child: ListView(
              shrinkWrap: true,
              padding: const EdgeInsets.all(20),
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(22),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const Row(
                          children: [
                            NovaLogo(size: 40),
                            SizedBox(width: 10),
                            Text(
                              'NOVA AI',
                              style: TextStyle(
                                fontSize: 18,
                                fontWeight: FontWeight.w700,
                                letterSpacing: 0.6,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 20),
                        Text(
                          signup
                              ? t('Create your account', 'أنشئ حسابك')
                              : t('Welcome back', 'مرحبًا بعودتك'),
                          style: const TextStyle(
                            fontSize: 24,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          t(
                            'Chat with free AI models using your own provider keys.',
                            'تحدّث مع نماذج ذكاء اصطناعي مجانية باستخدام مفاتيحك الخاصة.',
                          ),
                          style: TextStyle(color: scheme.onSurfaceVariant),
                        ),
                        const SizedBox(height: 20),
                        field(
                          t('Email', 'البريد الإلكتروني'),
                          email,
                          type: TextInputType.emailAddress,
                        ),
                        field(
                          t('Password', 'كلمة المرور'),
                          password,
                          secret: true,
                        ),
                        FilledButton(
                          onPressed: busy
                              ? null
                              : () => run(() async {
                                  final data = {
                                    'email': email.text,
                                    'password': password.text,
                                  };
                                  if (signup) {
                                    await widget.api.call(
                                      'accounts',
                                      'POST',
                                      data,
                                    );
                                    signup = false;
                                    status = t(
                                      'Check your email and confirm the code.',
                                      'تحقق من بريدك وأكد الرمز.',
                                    );
                                    return;
                                  }
                                  final result = await widget.api.call(
                                    'mobile/sessions',
                                    'POST',
                                    data,
                                  );
                                  widget.api.token = result['token'];
                                  password.clear();
                                  await widget.onSignedIn();
                                }),
                          child: Text(
                            signup
                                ? t('Register', 'تسجيل')
                                : t('Sign in', 'دخول'),
                          ),
                        ),
                        TextButton(
                          onPressed: () => setState(() => signup = !signup),
                          child: Text(
                            signup
                                ? t('Existing account', 'لدي حساب')
                                : t('Create account', 'إنشاء حساب'),
                          ),
                        ),
                        if (status.isNotEmpty)
                          Container(
                            margin: const EdgeInsets.only(top: 8),
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: scheme.surfaceContainerHigh,
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Semantics(
                              liveRegion: true,
                              child: Text(status),
                            ),
                          ),
                        const Divider(height: 28),
                        ExpansionTile(
                          tilePadding: EdgeInsets.zero,
                          title: Text(
                            t(
                              'Verify email or reset password',
                              'تأكيد البريد أو استعادة كلمة المرور',
                            ),
                            style: TextStyle(
                              fontSize: 14,
                              color: scheme.onSurfaceVariant,
                            ),
                          ),
                          children: [
                            SwitchListTile(
                              contentPadding: EdgeInsets.zero,
                              title: Text(
                                t('Password recovery', 'استعادة كلمة المرور'),
                              ),
                              value: recovering,
                              onChanged: (v) => setState(() => recovering = v),
                            ),
                            OutlinedButton(
                              onPressed: busy
                                  ? null
                                  : () => run(() async {
                                      await widget.api.call(
                                        'accounts/request-code',
                                        'POST',
                                        {
                                          'email': email.text,
                                          'purpose': recovering
                                              ? 'recover'
                                              : 'verify',
                                        },
                                      );
                                      status = t(
                                        'Check your email',
                                        'تحقق من البريد',
                                      );
                                    }),
                              child: Text(
                                t('Request email code', 'طلب رمز بالبريد'),
                              ),
                            ),
                            const SizedBox(height: 12),
                            field(
                              t('Email code', 'رمز البريد'),
                              code,
                              secret: true,
                            ),
                            OutlinedButton(
                              onPressed: busy
                                  ? null
                                  : () => run(() async {
                                      await widget.api
                                          .call('accounts/redeem', 'POST', {
                                            'token': code.text,
                                            'password': password.text,
                                          });
                                      code.clear();
                                      status = t(
                                        'Complete. Sign in.',
                                        'تم. سجل الدخول.',
                                      );
                                    }),
                              child: Text(t('Confirm code', 'تأكيد الرمز')),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
