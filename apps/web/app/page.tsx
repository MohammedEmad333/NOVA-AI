"use client";
import { useEffect, useState } from "react";
import { api } from "../../../packages/api-client";
import Thread from "./thread";
import Recovery from "./recovery";
import Settings, { type Key, type Provider } from "./settings";
import { providerStatus } from "./provider-status";
import { Close, Globe, Logo, Moon, Sun } from "./icons";

type Theme = "light" | "dark" | null;

export default function Home() {
  const [ar, setAr] = useState(false),
    [theme, setTheme] = useState<Theme>(null),
    [keys, setKeys] = useState<Key[] | null>(null),
    [providers, setProviders] = useState<Provider[]>([]),
    [status, setStatus] = useState(""),
    [busy, setBusy] = useState(false),
    [signup, setSignup] = useState(false),
    [view, setView] = useState<"chat" | "settings">("chat");
  const t = (en: string, arabic: string) => (ar ? arabic : en);

  async function refresh() {
    const [k, p] = await Promise.all([
      api<Key[]>("credentials"),
      api<Provider[]>("providers"),
    ]);
    setProviders(p);
    setKeys(k);
  }

  useEffect(() => {
    setAr(document.documentElement.lang === "ar");
    const saved = localStorage.getItem("nova-theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
    const url = new URL(window.location.href);
    const result = url.searchParams.get("google_link");
    if (result || url.searchParams.get("providers") === "1") {
      setView("settings");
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

  function toggleTheme() {
    const systemDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const next = (theme ?? (systemDark ? "dark" : "light")) === "dark" ? "light" : "dark";
    localStorage.setItem("nova-theme", next);
    setTheme(next);
  }

  const prefs = (
    <div className="prefs">
      <button type="button" className="icon-button" aria-label={t("Change theme", "تغيير المظهر")} title={t("Change theme", "تغيير المظهر")} onClick={toggleTheme}>
        <Moon className="when-light" />
        <Sun className="when-dark" />
      </button>
      <button type="button" className="ghost lang" onClick={language}>
        <Globe />
        {ar ? "English" : "العربية"}
      </button>
    </div>
  );

  const statusText =
    status === "service_unavailable"
      ? t(
          "The server could not complete this action. Check the server diagnostics before retrying.",
          "تعذّر على الخادم إكمال العملية. افحص سجلات الخادم قبل إعادة المحاولة.",
        )
      : providerStatus(status, ar);

  return (
    <main className={"nova" + (theme ? " " + theme : "")}>
      {keys === null ? (
        <div className="auth">
          <div className="auth-top">{prefs}</div>
          <section className="auth-card">
            <div className="brand brand-large">
              <Logo size={40} />
              <span>NOVA AI</span>
            </div>
            <h1>
              {signup
                ? t("Create an account", "إنشاء حساب")
                : t("Sign in", "تسجيل الدخول")}
            </h1>
            <p className="muted">
              {t(
                "Chat with free AI models using your own provider keys.",
                "تحدّث مع نماذج ذكاء اصطناعي مجانية باستخدام مفاتيحك الخاصة.",
              )}
            </p>
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                void run(async () => {
                  const body = {
                    email: f.get("email"),
                    password: f.get("password"),
                  };
                  if (signup) {
                    await api("accounts", "POST", body);
                    setSignup(false);
                    setStatus(t("Check your email and confirm the code before signing in.", "تحقق من بريدك وأكد الرمز قبل الدخول."));
                    return;
                  }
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
                {t("Password (12 characters minimum)", "كلمة المرور (١٢ حرفًا على الأقل)")}
                <input
                  type="password"
                  name="password"
                  minLength={12}
                  maxLength={128}
                  required
                  autoComplete={signup ? "new-password" : "current-password"}
                />
              </label>
              <button className="primary" disabled={busy}>
                {signup ? t("Register", "تسجيل") : t("Sign in", "دخول")}
              </button>
            </form>
            <button type="button" className="link-button" onClick={() => setSignup(!signup)}>
              {signup
                ? t("Use an existing account", "لدي حساب")
                : t("Create an account", "إنشاء حساب")}
            </button>
            <Recovery ar={ar} />
          </section>
        </div>
      ) : view === "chat" ? (
        <Thread credentials={keys} ar={ar} prefs={prefs} settings={() => setView("settings")} />
      ) : (
        <Settings
          ar={ar}
          keys={keys}
          providers={providers}
          busy={busy}
          prefs={prefs}
          run={run}
          refresh={refresh}
          setStatus={setStatus}
          onBack={() => setView("chat")}
          onSignedOut={() => {
            setKeys(null);
            setView("chat");
          }}
        />
      )}
      <div className={"toast" + (status ? " show" : "")}>
        <p role="status" aria-live="polite" className="status-message">
          {statusText}
        </p>
        {status && (
          <button type="button" className="icon-button" aria-label={t("Dismiss", "إغلاق")} onClick={() => setStatus("")}>
            <Close />
          </button>
        )}
      </div>
    </main>
  );
}
