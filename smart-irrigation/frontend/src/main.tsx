import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import { usePolling } from "./format";
import Alerts from "./pages/Alerts";
import Overview from "./pages/Overview";
import Water from "./pages/Water";
import ZoneDetail from "./pages/ZoneDetail";
import "./styles.css";

function Shell() {
  const alerts = usePolling(() => api.alerts("open"), 20000);
  const count = alerts.data?.length ?? 0;
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="logo">
          <div className="logo-mark" aria-hidden>💧</div>
          <div>OEPP Irrigation<small>Smart irrigation platform</small></div>
        </div>
        <nav className="nav">
          <NavLink to="/" end>Overview</NavLink>
          <NavLink to="/alerts">Alerts {count > 0 && <span className="count">{count}</span>}</NavLink>
          <NavLink to="/water">Water use</NavLink>
        </nav>
        <div className="sidebar-foot">FAO-56 water balance · v0.1</div>
      </aside>
      <main>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/zones/:id" element={<ZoneDetail />} />
          <Route path="/alerts" element={<Alerts />} />
          <Route path="/water" element={<Water />} />
          <Route path="*" element={<div className="empty">Page not found</div>} />
        </Routes>
      </main>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  </React.StrictMode>,
);
