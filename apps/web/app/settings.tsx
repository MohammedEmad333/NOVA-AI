"use client";
import { useState } from "react";
import { api } from "../../../packages/api-client";
import { providerNames, providerStatus } from "./provider-status";
import { Back, Chat, External, Logout, Trash } from "./icons";

export type Key = { id: string; label: string; provider: string; available: boolean; billing_status: string; last_verified: number | null };
export type Provider = { id: string; enabled: boolean; free_policy: string };
type Catalog = { models: string[]; verifiable_models: string[]; billing_status: string };

const PROVIDER_KEY_URLS: Record<string, string> = {
  gemini: "https://aistudio.google.com/app/apikey",
  groq: "https://console.groq.com/keys",
  openrouter: "https://openrouter.ai/settings/keys",
  zai: "https://z.ai/manage-apikey/apikey-list",
  cloudflare: "https://dash.cloudflare.com/profile/api-tokens",
};

type Props = {
  ar: boolean;
  keys: Key[];
  providers: Provider[];
  busy: boolean;
  prefs: React.ReactNode;
  run: (fn: () => Promise<void>) => Promise<void>;
  refresh: () => Promise<void>;
  setStatus: (status: string) => void;
  onBack: () => void;
  onSignedOut: () => void;
};

export default function Settings({ ar, keys, providers, busy, prefs, run, refresh, setStatus, onBack, onSignedOut }: Props) {
  const t = (en: string, arabic: string) => (ar ? arabic : en);
  const [edit, setEdit] = useState<Key | null>(null),
    [selected, setSelected] = useState("openrouter"),
    [probe, setProbe] = useState<(Catalog & { id: string }) | null>(null);
  const ids = providers.map((p) => p.id);

  // Verifies each eligible model in turn (one short request each) and reports the count.
  async function verifyAll(id: string, models: string[]) {
    let verified = 0,
      failure = "";
    for (const model of models) {
      try {
        await api("credentials/" + id + "/verify-model", "POST", { model });
        verified++;
      } catch (e) {
        failure = e instanceof Error ? e.message : "service_unavailable";
      }
    }
    await refresh();
    setStatus(
      verified
        ? t("Verified " + verified + " of " + models.length + " models", "تم التحقق من " + verified + " من أصل " + models.length + " نماذج")
        : failure,
    );
  }
  const activeProvider = edit?.provider ?? (ids.includes(selected) ? selected : ids[0] ?? "gemini");

  return (
    <div className="settings">
      <header className="topbar">
        <button type="button" className="ghost" onClick={onBack}>
          <Back />
          {t("Back to chat", "العودة إلى المحادثة")}
        </button>
        {prefs}
      </header>

      <div className="settings-body">
        <div className="page-title">
          <h1>{t("Provider credentials", "مفاتيح المزوّدين")}</h1>
          <p className="muted">
            {t("Chat uses your own verified provider credentials.", "تستخدم المحادثة مفاتيح المزوّدين التي تحققتَ منها.")}{" "}
            {t("New keys are verified automatically, and each reply renews its model's verification.", "يُتحقق من المفاتيح الجديدة تلقائيًا، وكل رد يجدد التحقق من نموذجه.")}
          </p>
        </div>

        <section className="card">
          <h2>{t("Your keys", "مفاتيحك")}</h2>
          {!keys.length && (
            <p className="empty muted">{t("No keys yet. Add one below to start chatting.", "لا توجد مفاتيح بعد. أضف مفتاحًا أدناه لبدء المحادثة.")}</p>
          )}
          <ul className="key-list">
            {keys.map((k) => {
              const billing = probe?.id === k.id ? probe.billing_status : k.billing_status ?? "";
              return (
                <li key={k.id} className="key-item">
                  <div className="key-head">
                    <span className="avatar" aria-hidden="true">{(providerNames[k.provider] ?? k.provider).slice(0, 1)}</span>
                    <div className="key-title">
                      <b>{k.label}</b>
                      <span className="muted">{providerNames[k.provider] ?? k.provider}</span>
                    </div>
                  </div>
                  <div className="badges">
                    <span className="badge ok">{t("Key saved", "تم حفظ المفتاح")}</span>
                    <span className={"badge " + (k.available ? "ok" : "warn")}>
                      {k.available ? t("Provider available", "المزوّد متاح") : t("Provider unavailable", "المزوّد غير متاح")}
                    </span>
                    <span className={"badge " + (k.last_verified ? "ok" : "neutral")}>
                      {k.last_verified
                        ? t("Last model verification", "آخر تحقق من النموذج") + " · " + new Date(k.last_verified * 1000).toLocaleString(ar ? "ar" : "en")
                        : t("No verified models", "لا توجد نماذج متحقق منها")}
                    </span>
                  </div>
                  {billing && <p className="key-note">{providerStatus(billing, ar)}</p>}
                  <div className="actions">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          const result = await api<Catalog>("credentials/" + k.id + "/test", "POST");
                          setProbe({ id: k.id, ...result });
                          setStatus(t("Models returned", "عدد النماذج") + " " + result.models.length);
                        })
                      }
                    >
                      {t("Test", "اختبار")}
                    </button>
                    {k.provider === "gemini" && (
                      <>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            void run(async () => {
                              const link = await api<{ authorization_url: string }>("credentials/" + k.id + "/google-link", "POST");
                              window.location.assign(link.authorization_url);
                            })
                          }
                        >
                          {t("Link Google account", "ربط حساب Google")}
                        </button>
                        {k.billing_status !== "provider_billing_verification_required" && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              void run(async () => {
                                await api("credentials/" + k.id + "/google-link", "DELETE");
                                setProbe(null);
                                await refresh();
                              })
                            }
                          >
                            {t("Unlink Google", "إلغاء ربط Google")}
                          </button>
                        )}
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setSelected(k.provider);
                        setEdit(k);
                      }}
                    >
                      {t("Edit", "تعديل")}
                    </button>
                    <button
                      type="button"
                      className="danger"
                      disabled={busy}
                      onClick={() => {
                        if (confirm(t("Delete this credential?", "حذف هذا المفتاح؟")))
                          void run(async () => {
                            await api("credentials/" + k.id, "DELETE");
                            setEdit(null);
                            setProbe(null);
                            await refresh();
                          });
                      }}
                    >
                      <Trash />
                      {t("Delete", "حذف")}
                    </button>
                  </div>

                  {probe?.id === k.id && (
                    <div className="probe">
                      {!!probe.verifiable_models?.length && (
                        <form
                          className="verify"
                          onSubmit={(e) => {
                            e.preventDefault();
                            const model = new FormData(e.currentTarget).get("model");
                            void run(async () => {
                              await api("credentials/" + probe.id + "/verify-model", "POST", { model });
                              await refresh();
                              setStatus(t("Model verified for this key", "تم التحقق من النموذج لهذا المفتاح"));
                            });
                          }}
                        >
                          <label>
                            {t("Eligible models", "النماذج المؤهلة")}
                            <select name="model">
                              {probe.verifiable_models.map((m) => (
                                <option key={m}>{m}</option>
                              ))}
                            </select>
                          </label>
                          <div className="actions">
                            <button className="primary" disabled={busy}>
                              {t("Verify model · sends a short request (up to 256 tokens)", "تحقق من النموذج · يرسل طلبًا قصيرًا (حتى 256 رمزًا)")}
                            </button>
                            {probe.verifiable_models.length > 1 && (
                              <button type="button" disabled={busy} onClick={() => void run(() => verifyAll(probe.id, probe.verifiable_models))}>
                                {t("Verify all", "تحقق من الكل")} ({probe.verifiable_models.length})
                              </button>
                            )}
                          </div>
                        </form>
                      )}
                      <details>
                        <summary>
                          {t("Discovered models", "النماذج المكتشفة")} ({probe.models.length})
                        </summary>
                        <ul className="model-list">
                          {probe.models.map((model) => (
                            <li key={model}>{model}</li>
                          ))}
                        </ul>
                      </details>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>

        <section className="card">
          <h2>{edit ? t("Edit key", "تعديل المفتاح") : t("Add a key", "إضافة مفتاح")}</h2>
          <form
            key={edit?.id ?? "new"}
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget,
                f = new FormData(form);
              void run(async () => {
                const data = { label: f.get("label"), key: f.get("key") || undefined };
                const saved = await api<{ id: string }>(
                  edit ? "credentials/" + edit.id : "credentials",
                  edit ? "PUT" : "POST",
                  edit ? data : { ...data, provider: f.get("provider") },
                );
                form.reset();
                setEdit(null);
                setProbe(null);
                await refresh();
                // New key: list its models and verify every eligible one straight away.
                const id = edit ? null : saved?.id;
                if (id) {
                  const result = await api<Catalog>("credentials/" + id + "/test", "POST");
                  setProbe({ id, ...result });
                  if (result.verifiable_models?.length) await verifyAll(id, result.verifiable_models);
                }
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
                  onChange={(event) => setSelected(event.target.value)}
                >
                  {providers.map((p) => (
                    <option key={p.id} value={p.id}>
                      {providerNames[p.id] ?? p.id}
                    </option>
                  ))}
                </select>
              </label>
              {PROVIDER_KEY_URLS[activeProvider] && (
                <a className="provider-key-link" href={PROVIDER_KEY_URLS[activeProvider]} target="_blank" rel="noopener noreferrer">
                  {t("Get API Key", "الحصول على مفتاح API")}
                  <External />
                </a>
              )}
            </div>
            <small className="provider-help">
              {providerStatus(providers.find((p) => p.id === activeProvider)?.free_policy ?? "", ar)}
            </small>
            <label>
              {t("Label", "اسم المفتاح")}
              <input name="label" defaultValue={edit?.label} maxLength={80} required />
            </label>
            <label>
              {t("New API key (Cloudflare: account ID:token)", "مفتاح API جديد (Cloudflare: معرّف الحساب:الرمز)")}
              <input type="password" name="key" autoComplete="off" required={!edit} />
            </label>
            <div className="actions">
              <button className="primary" disabled={busy}>
                {t("Save key", "حفظ المفتاح")}
              </button>
              {edit && (
                <button type="button" onClick={() => setEdit(null)}>
                  {t("Cancel", "إلغاء")}
                </button>
              )}
            </div>
          </form>
        </section>

        <section className="card">
          <h2>{t("Account", "الحساب")}</h2>
          <div className="actions">
            <button type="button" onClick={onBack}>
              <Chat />
              {t("Open chat", "فتح المحادثة")}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await api("sessions", "DELETE");
                  onSignedOut();
                })
              }
            >
              <Logout />
              {t("Sign out", "خروج")}
            </button>
          </div>
          <details className="danger-zone">
            <summary>{t("Delete account", "حذف الحساب")}</summary>
            <p className="muted">
              {t("This permanently deletes your account, keys and conversations.", "يحذف هذا حسابك ومفاتيحك ومحادثاتك نهائيًا.")}
            </p>
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                const password = new FormData(e.currentTarget).get("password");
                if (confirm(t("Permanently delete account and conversations?", "حذف الحساب والمحادثات نهائيًا؟")))
                  void run(async () => {
                    await api("accounts/delete", "POST", { password });
                    onSignedOut();
                  });
              }}
            >
              <label>
                {t("Password", "كلمة المرور")}
                <input type="password" name="password" required />
              </label>
              <button className="danger-solid">{t("Delete account", "حذف الحساب")}</button>
            </form>
          </details>
        </section>
      </div>
    </div>
  );
}
