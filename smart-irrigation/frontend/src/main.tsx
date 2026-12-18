import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import { AuthProvider, useAuth } from "./auth";
import { LanguageSwitcher } from "./components/ui";
import { usePolling } from "./format";
import { I18nProvider, useI18n } from "./i18n";
import Alerts from "./pages/Alerts";
import Devices from "./pages/Devices";
import Greenhouse from "./pages/Greenhouse";
import Login from "./pages/Login";
import Overview from "./pages/Overview";
import Settings from "./pages/Settings";
import Water from "./pages/Water";
import ZoneDetail from "./pages/ZoneDetail";
import "./styles.css";

function Shell() {
  const { t, lang } = useI18n();
  const { me, logout } = useAuth();
  const alerts = usePolling(() => api.alerts("open"), 20000);
  const count = alerts.data?.length ?? 0;
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="logo">
          <div className="logo-mark" aria-hidden>💧</div>
          <div>{t("app.name")}<small>{t("app.tagline")}</small></div>
        </div>
        <nav className="nav">
          <NavLink to="/" end>{t("nav.overview")}</NavLink>
          <NavLink to="/alerts">{t("nav.alerts")} {count > 0 && <span className="count">{count}</span>}</NavLink>
          <NavLink to="/water">{t("nav.water")}</NavLink>
          <NavLink to="/devices">{t("nav.devices")}</NavLink>
          <NavLink to="/settings">{t("nav.settings")}</NavLink>
        </nav>
        <div className="sidebar-foot">
          <LanguageSwitcher compact />
          <div className="user-box">
            <span className="small" title={me?.email}>{me?.name}</span>
            <button className="ghost small" onClick={logout}>{t("nav.logout")}</button>
          </div>
          <div>{t("app.footer")}</div>
        </div>
      </aside>
      {/* keyed by language: pages reload, so texts worded by the server follow the switch */}
      <main key={lang}>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/zones/:id" element={<ZoneDetail />} />
          <Route path="/greenhouses/:id" element={<Greenhouse />} />
          <Route path="/devices" element={<Devices />} />
          <Route path="/alerts" element={<Alerts />} />
          <Route path="/water" element={<Water />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<div className="empty">{t("common.notFound")}</div>} />
        </Routes>
      </main>
    </div>
  );
}

function Gate() {
  const { me, checking } = useAuth();
  const { t } = useI18n();
  if (checking) return <div className="empty">{t("common.loading")}</div>;
  return me ? <Shell /> : <Login />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <I18nProvider>
      <AuthProvider>
        <BrowserRouter>
          <Gate />
        </BrowserRouter>
      </AuthProvider>
    </I18nProvider>
  </React.StrictMode>,
);
