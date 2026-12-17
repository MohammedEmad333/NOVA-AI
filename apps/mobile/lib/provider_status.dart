const providerNames = {
  'groq': 'Groq',
  'gemini': 'Google Gemini',
  'openrouter': 'OpenRouter',
  'zai': 'Z.ai (GLM)',
  'cloudflare': 'Cloudflare Workers AI',
};

String providerStatus(String code, bool ar) {
  final (english, arabic) = switch (code) {
    'zero_price_variant' => (
      'Only approved zero-price :free models can be verified.',
      'يُتاح التحقق فقط من النماذج المعتمدة ذات السعر الصفري واللاحقة :free.',
    ),
    'free_model_price' => (
      'Only reviewed models that the provider lists as free can be verified.',
      'يُتاح التحقق فقط من النماذج المعتمدة التي يدرجها المزوّد كمجانية.',
    ),
    'google_project_verification' || 'provider_billing_verification_required' => (
      'Link Google to check the API key’s project and billing.',
      'اربط Google للتحقق من مشروع مفتاح API وحالة الفوترة.',
    ),
    'billing_verification_unavailable' || 'provider_billing_verification_unavailable' => (
      'NOVA cannot verify free-only billing for this provider.',
      'لا يمكن لـ NOVA إثبات أهلية الاستخدام المجاني لدى هذا المزوّد.',
    ),
    'google_project_recheck_required' => (
      'Google linked. NOVA rechecks billing before inference.',
      'تم ربط Google. يعيد NOVA التحقق من الفوترة قبل الاستدلال.',
    ),
    'google_project_billing_disabled' => (
      'Google confirmed billing is disabled and no billing account is linked.',
      'أكّدت Google تعطيل الفوترة وعدم ربط حساب فوترة.',
    ),
    'google_cloud_billing_linked' => (
      'Inference blocked because a Google billing account is linked.',
      'حُظر الاستدلال لأن المشروع مرتبط بحساب فوترة Google.',
    ),
    'google_cloud_project_changed' => (
      'The Google project changed. Link it again.',
      'تغيّر مشروع Google. أعد ربط الحساب.',
    ),
    'provider_unavailable' => ('Provider unavailable.', 'المزوّد غير متاح.'),
    'provider_authentication_rejected' || 'credential_rejected' => (
      'The provider rejected the credential.',
      'رفض المزوّد بيانات الاعتماد.',
    ),
    'model_verification_expired' => (
      'Model verification expired. Verify the model again.',
      'انتهت صلاحية التحقق من النموذج. تحقّق منه مجددًا.',
    ),
    'free_models_unavailable' => (
      'No eligible free models. Verify a model in provider settings.',
      'لا توجد نماذج مجانية مؤهلة. تحقّق من نموذج في إعدادات المزوّد.',
    ),
    'free_model_unavailable' => (
      'The selected free model is unavailable.',
      'النموذج المجاني المحدد غير متاح.',
    ),
    'free_models_exhausted' || 'free_models_temporarily_unavailable' => (
      'Free capacity is unavailable. Try again later.',
      'السعة المجانية غير متاحة مؤقتًا. حاول لاحقًا.',
    ),
    _ => (code.replaceAll('_', ' '), 'تعذّر إكمال الطلب.'),
  };
  return ar ? arabic : english;
}
