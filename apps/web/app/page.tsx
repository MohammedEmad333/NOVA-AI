"use client";
import { useEffect, useState } from "react";
import { api } from "../../../packages/api-client";
import Thread from "./thread";
import Recovery from "./recovery";
import { providerNames, providerStatus } from "./provider-status";
type Key = { id: string; label: string; provider: string; available: boolean; billing_status: string; last_verified: number | null };
type Provider = { id: string; enabled: boolean; free_policy: string };
type Catalog = { models: string[]; verifiable_models: string[]; billing_status: string };

const PROVIDER_KEY_URLS: Record<string, string> = {
  gemini: "https://aistudio.google.com/app/apikey",
  groq: "https://console.groq.com/keys",
  openrouter: "https://openrouter.ai/settings/keys",
  zai: "https://z.ai/manage-apikey/apikey-list",
  cloudflare: "https://dash.cloudflare.com/profile/api-tokens",
};
export default function Home() {
  const [ar, setAr] = useState(false),
    [keys, setKeys] = useState<Key[] | null>(null),
    [providers, setProviders] = useState<Provider[]>([]),
    [status, setStatus] = useState(""),
    [busy, setBusy] = useState(false),
    [signup, setSignup] = useState(false),
    [edit, setEdit] = useState<Key | null>(null),
    [selectedProvider, setSelectedProvider] = useState("openrouter");
  const t = (en: string, arabic: string) => (ar ? arabic : en);
  const activeProvider = edit?.provider ?? selectedProvider;
  const [chat,setChat]=useState(true),[dark,setDark]=useState(false),[probe,setProbe]=useState<(Catalog & {id:string})|null>(null);
  async function refresh() {
    const [k, p] = await Promise.all([
      api<Key[]>("credentials"),
      api<Provider[]>("providers"),
    ]);
    const availableProviders = p.map((v) => v.id);
    setProviders(p);
    setSelectedProvider((current) =>
      availableProviders.includes(current)
        ? current
        : availableProviders[0] ?? "gemini",
    );
    setKeys(k);
  }
  useEffect(() => {
    setAr(document.documentElement.lang === "ar");
    const url = new URL(window.location.href);
    const result = url.searchParams.get("google_link");
    if (result || url.searchParams.get("providers") === "1") {
      setChat(false);
      if (result) setStatus(result);
      window.history.replaceState(null, "", url.pathname);
    }
    refresh().catch((e) => {
      if (e.message !== "login_required") setStatus(e.message);
    });
  }, []);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setStatus("");
    try {
      await fn();
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "service_unavailable");
    } finally {
      setBusy(false);
    }
  }
  function language() {
    document.cookie =
      "nova-language=" + (ar ? "en" : "ar") + "; Path=/; SameSite=Lax";
    document.documentElement.lang = ar ? "en" : "ar";
    document.documentElement.dir = ar ? "ltr" : "rtl";
    setAr(!ar);
  }
  return (
    <main className={dark?"nova dark":"nova"}>
      <header>
        <strong>NOVA AI</strong>
        <button aria-label={t("Change theme","تغيير المظهر")} onClick={()=>setDark(!dark)}>{dark?"☀":"☾"}</button><button onClick={language}>{ar ? "English" : "العربية"}</button>
      </header>
      {keys === null ? (
        <section>
          <h1>
            {signup
              ? t("Create an account", "إنشاء حساب")
              : t("Sign in", "تسجيل الدخول")}
          </h1>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              void run(async () => {
                const body = {
                  email: f.get("email"),
                  password: f.get("password"),
                };
                if (signup) {await api("accounts", "POST", body);setSignup(false);setStatus(t("Check your email and confirm the code before signing in.","تحقق من بريدك وأكد الرمز قبل الدخول."));return;}
                await api("sessions", "POST", body);
                await refresh();
              });
            }}
          >
            <label>
              {t("Email", "البريد الإلكتروني")}
              <input type="email" name="email" required autoComplete="email" />
            </label>
            <label>
              {t(
                "Password (12 characters minimum)",
                "كلمة المرور (١٢ حرفًا على الأقل)",
              )}
              <input
                type="password"
                name="password"
                minLength={12}
                maxLength={128}
                required
                autoComplete={signup ? "new-password" : "current-password"}
              />
            </label>
            <button disabled={busy}>
              {signup ? t("Register", "تسجيل") : t("Sign in", "دخول")}
            </button>
          </form>
          <button onClick={() => setSignup(!signup)}>
            {signup
              ? t("Use an existing account", "لدي حساب")
              : t("Create an account", "إنشاء حساب")}
          </button>
          <Recovery ar={ar}/>
        </section>
      ) : chat ? <Thread credentials={keys} ar={ar} settings={()=>setChat(false)}/> : (
        <section>
          <button
            onClick={() =>
              void run(async () => {
                await api("sessions", "DELETE");
                setKeys(null);
                setEdit(null);
              })
            }
          >
            {t("Sign out", "خروج")}
          </button>
          <button onClick={()=>setChat(true)}>{t("Chat","المحادثات")}</button>
          <h1>{t("Provider credentials", "مفاتيح المزوّدين")}</h1>
          <p>
            {t(
              "Chat uses your own verified provider credentials.",
              "تستخدم المحادثة مفاتيح المزوّدين التي تحققتَ منها.",
            )}
          </p>
          <ul>
            {keys.map((k) => (
              <li key={k.id}>
                <b>{k.label}</b> · {providerNames[k.provider] ?? k.provider}
                <div>{t("Key saved", "تم حفظ المفتاح")} · {k.available ? t("Provider available", "المزوّد متاح") : t("Provider unavailable", "المزوّد غير متاح")}</div>
                <div>{providerStatus(probe?.id === k.id ? probe.billing_status : k.billing_status ?? "", ar)}</div>
                <div>{k.last_verified ? t("Last model verification", "آخر تحقق من النموذج") + " · " + new Date(k.last_verified * 1000).toLocaleString(ar ? "ar" : "en") : t("No verified models", "لا توجد نماذج متحقق منها")}</div>
                {k.provider === "gemini" && <>
                  <button disabled={busy} onClick={() => void run(async () => {
                    const link = await api<{ authorization_url: string }>("credentials/" + k.id + "/google-link", "POST");
                    window.location.assign(link.authorization_url);
                  })}>{t("Link Google account", "ربط حساب Google")}</button>
                  {k.billing_status !== "provider_billing_verification_required" &&
                    <button disabled={busy} onClick={() => void run(async () => {
                      await api("credentials/" + k.id + "/google-link", "DELETE");
                      setProbe(null);
                      await refresh();
                    })}>{t("Unlink Google", "إلغاء ربط Google")}</button>}
                </>}
                <button
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      const result = await api<Catalog>(
                        "credentials/" + k.id + "/test",
                        "POST",
                      );
                      setProbe({id:k.id,...result});
                      setStatus(
                        t("Models returned", "عدد النماذج") +
                          " " +
                          result.models.length,
                      );
                    })
                  }
                >
                  {t("Test", "اختبار")}
                </button>
                <button
                  onClick={() => {
                    setSelectedProvider(k.provider);
                    setEdit(k);
                  }}
                >
                  {t("Edit", "تعديل")}
                </button>
                <button
                  disabled={busy}
                  onClick={() => {
                    if (
                      confirm(t("Delete this credential?", "حذف هذا المفتاح؟"))
                    )
                      void run(async () => {
                        await api("credentials/" + k.id, "DELETE");
                        setEdit(null);
                        setProbe(null);
                        await refresh();
                      });
                  }}
                >
                  {t("Delete", "حذف")}
                </button>
              </li>
            ))}
          </ul>
          {probe && <>
            <details open><summary>{t("Discovered models", "النماذج المكتشفة")}</summary>
              <ul>{probe.models.map(model => <li key={model}>{model}</li>)}</ul>
            </details>
            {!!probe.verifiable_models?.length && <form onSubmit={e => {
              e.preventDefault();
              const model = new FormData(e.currentTarget).get("model");
              void run(async () => {
                await api("credentials/" + probe.id + "/verify-model", "POST", { model });
                await refresh();
                setStatus(t("Model verified for this key", "تم التحقق من النموذج لهذا المفتاح"));
              });
            }}>
              <label>{t("Eligible models", "النماذج المؤهلة")}<select name="model">{probe.verifiable_models.map(m => <option key={m}>{m}</option>)}</select></label>
              <button disabled={busy}>{t("Verify model · sends a short request (up to 256 tokens)", "تحقق من النموذج · يرسل طلبًا قصيرًا (حتى 256 رمزًا)")}</button>
            </form>}
          </>}
          <form
            key={edit?.id ?? "new"}
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget,
                f = new FormData(form);
              void run(async () => {
                const data = {
                  label: f.get("label"),
                  key: f.get("key") || undefined,
                };
                await api(
                  edit ? "credentials/" + edit.id : "credentials",
                  edit ? "PUT" : "POST",
                  edit ? data : { ...data, provider: f.get("provider") },
                );
                form.reset();
                setEdit(null);
                setProbe(null);
                await refresh();
              });
            }}
          >
            <div className="provider-picker">
              <label htmlFor="provider-select">
                {t("Provider", "المزوّد")}
                <select
                  id="provider-select"
                  name="provider"
                  disabled={!!edit}
                  value={activeProvider}
                  onChange={(event) => {
                    setSelectedProvider(event.target.value);
                  }}
                >
                  {providers.map((p) => (
                    <option key={p.id} value={p.id}>{providerNames[p.id] ?? p.id}</option>
                  ))}
                </select>
              </label>
              {PROVIDER_KEY_URLS[activeProvider] && (
                <a
                  className="provider-key-link"
                  href={PROVIDER_KEY_URLS[activeProvider]}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {t("Get API Key", "الحصول على مفتاح API")}
                  <span aria-hidden="true">↗</span>
                </a>
              )}
            </div>
            <small className="provider-help">{providerStatus(providers.find(p => p.id === activeProvider)?.free_policy ?? "", ar)}</small>
            <label>
              {t("Label", "اسم المفتاح")}
              <input
                name="label"
                defaultValue={edit?.label}
                maxLength={80}
                required
              />
            </label>
            <label>
              {t("New API key (Cloudflare: account ID:token)", "مفتاح API جديد (Cloudflare: معرّف الحساب:الرمز)")}
              <input type="password" name="key" autoComplete="off" required={!edit} />
            </label>
            <button disabled={busy}>{t("Save key", "حفظ المفتاح")}</button>
            {edit && (
              <button type="button" onClick={() => setEdit(null)}>
                {t("Cancel", "إلغاء")}
              </button>
            )}
          </form>
          <details><summary>{t("Delete account","حذف الحساب")}</summary><form onSubmit={e=>{e.preventDefault();const password=new FormData(e.currentTarget).get("password");if(confirm(t("Permanently delete account and conversations?","حذف الحساب والمحادثات نهائيًا؟")))void run(async()=>{await api("accounts/delete","POST",{password});setKeys(null);setProbe(null)})}}><label>{t("Password","كلمة المرور")}<input type="password" name="password" required/></label><button>{t("Delete account","حذف الحساب")}</button></form></details>
        </section>
      )}
      <p role="status" aria-live="polite" className="status-message">
        {status === "service_unavailable"
          ? t(
              "The server could not complete this action. Check the server diagnostics before retrying.",
              "تعذّر على الخادم إكمال العملية. افحص سجلات الخادم قبل إعادة المحاولة.",
            )
          : providerStatus(status, ar)}
      </p>
    </main>
  );
}
