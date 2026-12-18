import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { LanguageSwitcher } from "../components/ui";
import { useI18n } from "../i18n";

export default function Login() {
  const { t } = useI18n();
  const { login, expired } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <form className="card login-card" onSubmit={submit}>
        <div className="logo" style={{ padding: 0 }}>
          <div className="logo-mark" aria-hidden>💧</div>
          <div>{t("app.name")}<small>{t("app.tagline")}</small></div>
        </div>
        <div>
          <h1>{t("login.title")}</h1>
          <div className="muted" style={{ marginTop: 4 }}>{t("login.subtitle")}</div>
        </div>
        {expired && !error && <div className="info-banner">{t("login.expired")}</div>}
        {error && <div className="error-banner" role="alert" style={{ margin: 0 }}>{error}</div>}
        <label className="field">
          <span>{t("login.email")}</span>
          <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" />
        </label>
        <label className="field">
          <span>{t("login.password")}</span>
          <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr" />
        </label>
        <button className="primary" type="submit" disabled={busy}>{busy ? t("login.busy") : t("login.submit")}</button>
        <LanguageSwitcher />
      </form>
    </div>
  );
}
