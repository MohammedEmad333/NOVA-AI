export const providerNames: Record<string, string> = {
  groq: "Groq", gemini: "Google Gemini", openrouter: "OpenRouter", zai: "Z.ai (GLM)", cloudflare: "Cloudflare Workers AI",
};

const labels: Record<string, [string, string]> = {
  zero_price_variant: ["Only approved zero-price :free models can be verified.", "يُتاح التحقق فقط من النماذج المعتمدة ذات السعر الصفري واللاحقة :free."],
  free_model_price: ["Only reviewed models that the provider lists as free can be verified.", "يُتاح التحقق فقط من النماذج المعتمدة التي يدرجها المزوّد كمجانية."],
  google_project_verification: ["Link Google to check the API key’s project and billing.", "اربط Google للتحقق من مشروع مفتاح API وحالة الفوترة."],
  provider_billing_verification_required: ["Link your Google account before verifying a model.", "اربط حساب Google قبل التحقق من النموذج."],
  provider_billing_verification_unavailable: ["NOVA could not establish free-only billing eligibility.", "تعذّر على NOVA إثبات أهلية الاستخدام المجاني فقط."],
  billing_verification_unavailable: ["Catalog only. NOVA cannot verify free-only billing for this provider.", "عرض النماذج فقط. لا يمكن لـ NOVA إثبات أهلية الاستخدام المجاني لدى هذا المزوّد."],
  google_project_recheck_required: ["Google linked. NOVA rechecks billing before inference.", "تم ربط Google. يعيد NOVA التحقق من الفوترة قبل الاستدلال."],
  google_project_billing_disabled: ["Google confirmed billing is disabled and no billing account is linked.", "أكّدت Google تعطيل الفوترة وعدم ربط حساب فوترة."],
  google_cloud_billing_linked: ["Inference blocked because a Google billing account is linked.", "حُظر الاستدلال لأن المشروع مرتبط بحساب فوترة Google."],
  google_cloud_linked: ["Google linked. Test the key and verify a model.", "تم ربط Google. اختبر المفتاح وتحقق من نموذج."],
  google_cloud_project_changed: ["The Google project changed. Link it again.", "تغيّر مشروع Google. أعد ربط الحساب."],
  google_cloud_oauth_unconfigured: ["Google linking is unavailable on this installation.", "ربط Google غير متاح في هذا التثبيت."],
  google_cloud_oauth_failed: ["Google linking failed. Start again from this browser.", "تعذّر ربط Google. ابدأ مرة أخرى من هذا المتصفح."],
  google_cloud_oauth_state_invalid: ["Start Google linking again from this browser.", "ابدأ ربط Google مجددًا من هذا المتصفح."],
  google_cloud_oauth_state_expired: ["The linking request expired or was already used. Start again.", "انتهت صلاحية طلب الربط أو استُخدم سابقًا. ابدأ مجددًا."],
  google_cloud_web_session_required: ["Sign in to NOVA in your browser to link Google.", "سجّل الدخول إلى NOVA في المتصفح لربط Google."],
  provider_unavailable: ["The provider is unavailable.", "المزوّد غير متاح."],
  provider_authentication_rejected: ["The provider rejected the credential.", "رفض المزوّد بيانات الاعتماد."],
  credential_rejected: ["The provider rejected the credential.", "رفض المزوّد بيانات الاعتماد."],
  model_verification_expired: ["Model verification expired. Verify the model again.", "انتهت صلاحية التحقق من النموذج. تحقّق منه مجددًا."],
  free_models_unavailable: ["No eligible free models. Verify a model in provider settings.", "لا توجد نماذج مجانية مؤهلة. تحقّق من نموذج في إعدادات المزوّد."],
  free_model_unavailable: ["The selected free model is unavailable.", "النموذج المجاني المحدد غير متاح."],
  free_models_temporarily_unavailable: ["Free capacity is cooling down. Try again later.", "السعة المجانية غير متاحة مؤقتًا. حاول لاحقًا."],
  free_models_exhausted: ["Free capacity is exhausted. Try again later.", "نفدت السعة المجانية. حاول لاحقًا."],
};

export function providerStatus(code: string, ar: boolean) {
  return labels[code]?.[ar ? 1 : 0] ?? code.replaceAll("_", " ");
}
