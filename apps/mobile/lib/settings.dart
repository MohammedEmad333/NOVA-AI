import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'prefs.dart';
import 'provider_status.dart';
import 'theme.dart';

/// Result returned when the user signs out or deletes the account here.
const signedOut = 'signed_out';

class SettingsPage extends StatefulWidget {
  final Api api;
  const SettingsPage({super.key, required this.api});
  @override
  State<SettingsPage> createState() => _SettingsPage();
}

class _SettingsPage extends State<SettingsPage> {
  final label = TextEditingController(),
      keyText = TextEditingController(),
      password = TextEditingController();
  bool busy = false;
  String provider = 'openrouter', status = '';
  String? editing, tested, chosen, testedBilling;
  List<dynamic> keys = [], providers = [], discovered = [], verifiable = [];

  Api get api => widget.api;
  bool get ar => NovaPrefs.of(context).ar;
  String t(String en, String arabic) => ar ? arabic : en;

  @override
  void initState() {
    super.initState();
    run(refresh);
  }

  @override
  void dispose() {
    for (final c in [label, keyText, password]) {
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

  Future<void> test(String id) async {
    final r = await api.call('credentials/$id/test', 'POST');
    tested = id;
    discovered = r['models'];
    verifiable = r['verifiable_models'];
    testedBilling = r['billing_status'];
    chosen = verifiable.firstOrNull;
    status = '${t('Models returned', 'عدد النماذج')} ${discovered.length}';
    if (verifiable.isEmpty) {
      status +=
          ' · ${t('none of them can be verified as free with this key', 'لا يمكن التحقق من أي منها كنموذج مجاني بهذا المفتاح')}';
    }
  }

  // Verifies each eligible model in turn (one short request each).
  Future<void> verifyAll(String id, List<dynamic> models) async {
    var verified = 0;
    var failure = '';
    for (final model in models) {
      try {
        await api.call('credentials/$id/verify-model', 'POST', {
          'model': model,
        });
        verified++;
      } on HttpException catch (error) {
        failure = providerStatus(error.message, ar);
      }
    }
    await refresh();
    status = verified > 0
        ? t(
            'Verified $verified of ${models.length} models',
            'تم التحقق من $verified من أصل ${models.length} نماذج',
          )
        : failure;
  }

  void clearKey() {
    keyText.clear();
    label.clear();
    editing = null;
  }

  Future<bool> confirm(String title) async =>
      await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(title),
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
      ) ==
      true;

  Widget section(String title, List<Widget> children) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            title,
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 12),
          ...children,
        ],
      ),
    ),
  );

  Widget action(
    String text,
    Future<void> Function() task, {
    IconData? icon,
    bool danger = false,
  }) {
    final color = danger && !busy ? Theme.of(context).colorScheme.error : null;
    return OutlinedButton.icon(
      onPressed: busy ? null : () => run(task),
      icon: icon == null
          ? const SizedBox.shrink()
          : Icon(icon, size: 18, color: color),
      label: Text(text, style: TextStyle(color: color)),
    );
  }

  Widget keyCard(dynamic k) {
    final scheme = Theme.of(context).colorScheme;
    final name = providerNames[k['provider']] ?? k['provider'] as String;
    final billing =
        (tested == k['id'] ? testedBilling : k['billing_status']) as String? ??
        '';
    final verifiedAt = k['last_verified'];
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: scheme.outlineVariant),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 36,
                height: 36,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: scheme.primaryContainer,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  name.substring(0, 1),
                  style: TextStyle(
                    fontWeight: FontWeight.w700,
                    color: scheme.onPrimaryContainer,
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      k['label'],
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                    Text(
                      name,
                      style: TextStyle(
                        fontSize: 13,
                        color: scheme.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              StatusBadge(t('Key saved', 'تم حفظ المفتاح'), good: true),
              k['available'] == true
                  ? StatusBadge(
                      t('Provider available', 'المزوّد متاح'),
                      good: true,
                    )
                  : StatusBadge(
                      t('Provider unavailable', 'المزوّد غير متاح'),
                      warn: true,
                    ),
              verifiedAt is int
                  ? StatusBadge(
                      '${t('Last model verification', 'آخر تحقق من النموذج')} · ${MaterialLocalizations.of(context).formatShortDate(DateTime.fromMillisecondsSinceEpoch(verifiedAt * 1000))}',
                      good: true,
                    )
                  : StatusBadge(
                      t('No verified models', 'لا توجد نماذج متحقق منها'),
                    ),
            ],
          ),
          if (billing.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              providerStatus(billing, ar),
              style: TextStyle(fontSize: 13, color: scheme.onSurfaceVariant),
            ),
          ],
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              action(t('Test', 'اختبار'), () => test(k['id'])),
              if (k['provider'] == 'gemini') ...[
                action(
                  t('Link Google in browser', 'ربط Google في المتصفح'),
                  () async {
                    await const MethodChannel(
                      'nova/browser',
                    ).invokeMethod<void>('openProviderSettings', {
                      'origin': api.origin,
                    });
                    status = t(
                      'Sign in to NOVA in your browser and link the Gemini key, then return and refresh.',
                      'سجّل الدخول إلى NOVA في المتصفح واربط مفتاح Gemini، ثم عُد وحدّث القائمة.',
                    );
                  },
                ),
                if (k['billing_status'] !=
                    'provider_billing_verification_required')
                  action(t('Unlink Google', 'إلغاء ربط Google'), () async {
                    await api.call(
                      "credentials/${k['id']}/google-link",
                      'DELETE',
                    );
                    tested = chosen = null;
                    await refresh();
                  }),
              ],
              OutlinedButton(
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
              action(
                t('Delete', 'حذف'),
                icon: Icons.delete_outline,
                danger: true,
                () async {
                  if (!await confirm(t('Delete credential?', 'حذف المفتاح؟')))
                    return;
                  await api.call("credentials/${k['id']}", 'DELETE');
                  clearKey();
                  tested = chosen = null;
                  await refresh();
                },
              ),
            ],
          ),
          if (tested == k['id']) ...[
            const Divider(height: 24),
            if (chosen != null) ...[
              DropdownButtonFormField<String>(
                isExpanded: true,
                initialValue: chosen,
                decoration: InputDecoration(
                  labelText: t('Eligible models', 'النماذج المؤهلة'),
                ),
                items: [
                  for (final m in verifiable)
                    DropdownMenuItem(value: m as String, child: Text(m)),
                ],
                onChanged: (v) => setState(() => chosen = v),
              ),
              const SizedBox(height: 10),
              FilledButton(
                onPressed: busy
                    ? null
                    : () => run(() async {
                        await api.call(
                          'credentials/$tested/verify-model',
                          'POST',
                          {'model': chosen},
                        );
                        await refresh();
                        status = t('Verified', 'تم التحقق');
                      }),
                child: Text(
                  t(
                    'Verify model · short request (up to 256 tokens)',
                    'تحقق من النموذج · طلب قصير (حتى 256 رمزًا)',
                  ),
                ),
              ),
              if (verifiable.length > 1) ...[
                const SizedBox(height: 8),
                OutlinedButton(
                  onPressed: busy
                      ? null
                      : () => run(() => verifyAll(tested!, verifiable)),
                  child: Text(
                    '${t('Verify all', 'تحقق من الكل')} (${verifiable.length})',
                  ),
                ),
              ],
            ],
            if (discovered.isNotEmpty)
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                title: Text(
                  '${t('Discovered models', 'النماذج المكتشفة')} (${discovered.length})',
                ),
                children: [
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: [
                      for (final model in discovered)
                        StatusBadge(model as String),
                    ],
                  ),
                ],
              ),
          ],
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final prefs = NovaPrefs.of(context);
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: Text(t('Keys & account', 'المفاتيح والحساب')),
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
          TextButton(
            onPressed: prefs.toggleLanguage,
            child: Text(ar ? 'English' : 'العربية'),
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            SizedBox(
              height: 3,
              child: busy ? const LinearProgressIndicator() : null,
            ),
            // Kept outside the list so the result stays visible wherever the page is scrolled.
            if (status.isNotEmpty)
              Container(
                width: double.infinity,
                margin: const EdgeInsets.fromLTRB(16, 8, 16, 0),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHigh,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Semantics(liveRegion: true, child: Text(status)),
              ),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                children: [
                  Text(
                    t(
                      'Chat uses your own verified provider credentials. New keys are verified automatically, and each reply renews its model\'s verification.',
                      'تستخدم المحادثة مفاتيح المزوّدين التي تحققتَ منها. يُتحقق من المفاتيح الجديدة تلقائيًا، وكل رد يجدد التحقق من نموذجه.',
                    ),
                    style: TextStyle(color: scheme.onSurfaceVariant),
                  ),
                  const SizedBox(height: 16),
                  section(t('Your keys', 'مفاتيحك'), [
                    if (keys.isEmpty)
                      Text(
                        t(
                          'No keys yet. Add one below to start chatting.',
                          'لا توجد مفاتيح بعد. أضف مفتاحًا أدناه لبدء المحادثة.',
                        ),
                        style: TextStyle(color: scheme.onSurfaceVariant),
                      ),
                    for (final k in keys) keyCard(k),
                  ]),
                  const SizedBox(height: 16),
                  section(
                    editing == null
                        ? t('Add a key', 'إضافة مفتاح')
                        : t('Edit key', 'تعديل المفتاح'),
                    [
                      if (providers.isNotEmpty)
                        DropdownButtonFormField<String>(
                          key: ValueKey('$provider-$editing'),
                          isExpanded: true,
                          initialValue: provider,
                          decoration: InputDecoration(
                            labelText: t('Provider', 'المزوّد'),
                          ),
                          items: [
                            for (final p in providers)
                              DropdownMenuItem(
                                value: p['id'] as String,
                                child: Text(providerNames[p['id']] ?? p['id']),
                              ),
                          ],
                          onChanged: editing != null
                              ? null
                              : (p) => setState(() => provider = p!),
                        ),
                      for (final p in providers.where(
                        (p) => p['id'] == provider,
                      ))
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Text(
                            providerStatus(p['free_policy'] as String, ar),
                            style: TextStyle(
                              fontSize: 13,
                              color: scheme.onSurfaceVariant,
                            ),
                          ),
                        ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: label,
                        decoration: InputDecoration(
                          labelText: t('Label', 'اسم المفتاح'),
                        ),
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: keyText,
                        obscureText: true,
                        autocorrect: false,
                        enableSuggestions: false,
                        decoration: InputDecoration(
                          labelText: t(
                            'New API key (Cloudflare: account ID:token)',
                            'مفتاح API جديد (Cloudflare: معرّف الحساب:الرمز)',
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      FilledButton(
                        onPressed: busy
                            ? null
                            : () => run(() async {
                                final isNew = editing == null;
                                final data = {
                                  'label': label.text,
                                  if (isNew || keyText.text.isNotEmpty)
                                    'key': keyText.text,
                                  if (isNew) 'provider': provider,
                                };
                                final saved = await api.call(
                                  isNew
                                      ? 'credentials'
                                      : 'credentials/$editing',
                                  isNew ? 'POST' : 'PUT',
                                  data,
                                );
                                clearKey();
                                tested = chosen = null;
                                await refresh();
                                // New key: list its models and verify every eligible one straight away.
                                final id = isNew && saved is Map
                                    ? saved['id'] as String?
                                    : null;
                                if (id != null) {
                                  await test(id);
                                  if (verifiable.isNotEmpty)
                                    await verifyAll(id, verifiable);
                                }
                              }),
                        child: Text(t('Save key', 'حفظ المفتاح')),
                      ),
                      if (editing != null)
                        TextButton(
                          onPressed: () => setState(clearKey),
                          child: Text(t('Cancel', 'إلغاء')),
                        ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  section(t('Account', 'الحساب'), [
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        action(
                          t('Refresh provider status', 'تحديث حالة المزوّدين'),
                          icon: Icons.refresh,
                          () async {
                            tested = chosen = null;
                            await refresh();
                          },
                        ),
                        action(
                          t('Sign out', 'خروج'),
                          icon: Icons.logout,
                          () async {
                            await api.call('sessions', 'DELETE');
                            api.token = null;
                            if (context.mounted)
                              Navigator.pop(context, signedOut);
                          },
                        ),
                      ],
                    ),
                    ExpansionTile(
                      tilePadding: EdgeInsets.zero,
                      title: Text(
                        t('Delete account', 'حذف الحساب'),
                        style: TextStyle(color: scheme.error),
                      ),
                      children: [
                        TextField(
                          controller: password,
                          obscureText: true,
                          decoration: InputDecoration(
                            labelText: t(
                              'Confirm password',
                              'تأكيد كلمة المرور',
                            ),
                          ),
                        ),
                        const SizedBox(height: 10),
                        FilledButton(
                          style: FilledButton.styleFrom(
                            backgroundColor: scheme.error,
                            foregroundColor: scheme.onError,
                          ),
                          onPressed: busy
                              ? null
                              : () => run(() async {
                                  if (!await confirm(
                                    t(
                                      'Delete account and conversations?',
                                      'حذف الحساب والمحادثات؟',
                                    ),
                                  ))
                                    return;
                                  await api.call('accounts/delete', 'POST', {
                                    'password': password.text,
                                  });
                                  password.clear();
                                  api.token = null;
                                  if (context.mounted)
                                    Navigator.pop(context, signedOut);
                                }),
                          child: Text(
                            t(
                              'Delete account permanently',
                              'حذف الحساب نهائيًا',
                            ),
                          ),
                        ),
                      ],
                    ),
                  ]),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
