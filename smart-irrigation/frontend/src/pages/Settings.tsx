import { useState, type FormEvent } from "react";
import { api, canWrite, download, type DeviceKey, type Me, type Role } from "../api";
import { useAuth } from "../auth";
import { Field, LanguageSwitcher } from "../components/ui";
import { ago, dateTime, usePolling } from "../format";
import { useI18n, type Key } from "../i18n";

type Tab = "profile" | "team" | "devices" | "exports" | "audit" | "subscription";
type Notify = (msg: string) => void;

function errText(e: unknown) {
  return e instanceof Error ? e.message : String(e);
}

function Profile({ me, notify }: { me: Me; notify: Notify }) {
  const { t } = useI18n();
  const { setMe, setToken, logout } = useAuth();
  const [name, setName] = useState(me.name);
  const [phone, setPhone] = useState(me.phone ?? "");
  const [channels, setChannels] = useState<Me["notify_channels"]>(me.notify_channels);
  const [severity, setSeverity] = useState(me.notify_min_severity);
  const [approvals, setApprovals] = useState(me.notify_approvals);
  const [irrigationDone, setIrrigationDone] = useState(me.notify_irrigation_done);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const messages = usePolling(api.notifications, 30000);

  const toggle = (c: "sms" | "whatsapp") =>
    setChannels((cs) => (cs.includes(c) ? cs.filter((x) => x !== c) : [...cs, c]));

  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setMe(await api.updateMe({
        name, phone: phone.trim() || null, notify_channels: channels, notify_min_severity: severity, notify_approvals: approvals,
        notify_irrigation_done: irrigationDone,
      }));
      notify(t("common.saved"));
    } catch (err) {
      notify(errText(err));
    }
  };

  const changePassword = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const res = await api.changePassword(current, next);
      setToken(res.token);
      setCurrent("");
      setNext("");
      notify(t("set.passwordChanged"));
    } catch (err) {
      notify(errText(err));
    }
  };

  const test = async () => {
    try {
      await api.testNotification();
      notify(t("set.testQueued"));
      messages.reload();
    } catch (err) {
      notify(errText(err));
    }
  };

  return (
    <div className="grid grid-2" style={{ alignItems: "start" }}>
      <form className="card" onSubmit={save}>
        <div className="card-head"><h2>{t("set.profile")}</h2></div>
        <div className="form-grid one">
          <Field label={t("login.email")}><input value={me.email} disabled dir="ltr" /></Field>
          <Field label={t("set.name")}><input value={name} onChange={(e) => setName(e.target.value)} required /></Field>
          <Field label={t("nav.language")}><LanguageSwitcher /></Field>
          <Field label={t("set.phone")}>
            <input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+212612345678" dir="ltr" pattern="\+[1-9][0-9]{7,14}" />
          </Field>
          <fieldset className="field">
            <span>{t("set.channels")}</span>
            <div className="row">
              <label className="check"><input type="checkbox" checked={channels.includes("sms")} onChange={() => toggle("sms")} /> {t("set.sms")}</label>
              <label className="check"><input type="checkbox" checked={channels.includes("whatsapp")} onChange={() => toggle("whatsapp")} /> {t("set.whatsapp")}</label>
            </div>
          </fieldset>
          <Field label={t("set.minSeverity")}>
            <select value={severity} onChange={(e) => setSeverity(e.target.value as Me["notify_min_severity"])}>
              <option value="critical">{t("severity.critical")}</option>
              <option value="warning">{t("severity.warning")}</option>
              <option value="info">{t("severity.info")}</option>
            </select>
          </Field>
          <label className="check"><input type="checkbox" checked={approvals} onChange={(e) => setApprovals(e.target.checked)} /> {t("set.approvals")}</label>
          <label className="check"><input type="checkbox" checked={irrigationDone} onChange={(e) => setIrrigationDone(e.target.checked)} /> {t("set.irrigationDone")}</label>
        </div>
        <div className="row" style={{ marginTop: 14 }}>
          <button className="primary" type="submit">{t("common.save")}</button>
          <button type="button" className="ghost" onClick={test} disabled={!me.phone || !me.notify_channels.length}>{t("set.testMessage")}</button>
        </div>
      </form>

      <div className="grid" style={{ alignContent: "start" }}>
        <div className="card">
          <div className="card-head"><h2>{t("set.recent")}</h2></div>
          {messages.data?.length ? (
            <table>
              <tbody>
                {messages.data.map((n) => (
                  <tr key={n.id}>
                    <td className="small">{dateTime(n.created_at)}<br /><span className="muted">{n.channel} · {t(`set.status.${n.status}` as Key)}</span></td>
                    <td className="small" style={{ whiteSpace: "pre-line" }}>{n.body}{n.error && <div className="muted">{n.error}</div>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="muted small">{t("set.noMessages")}</div>}
        </div>

        <form className="card" onSubmit={changePassword}>
          <div className="card-head"><h2>{t("set.password")}</h2></div>
          <div className="form-grid one">
            <Field label={t("set.currentPassword")}>
              <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required dir="ltr" />
            </Field>
            <Field label={t("set.newPassword")}>
              <input type="password" autoComplete="new-password" minLength={10} value={next} onChange={(e) => setNext(e.target.value)} required dir="ltr" />
            </Field>
          </div>
          <div className="row" style={{ marginTop: 14 }}>
            <button type="submit">{t("set.password")}</button>
            <button type="button" className="ghost" onClick={async () => { await api.logoutAll(); logout(); }}>{t("set.logoutAll")}</button>
          </div>
        </form>
      </div>
    </div>
  );
}

function Team({ farmId, role, notify }: { farmId: number; role: Role; notify: Notify }) {
  const { t } = useI18n();
  const members = usePolling(() => api.members(farmId), 60000, [farmId]);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [newRole, setNewRole] = useState<Role>("viewer");
  const isOwner = role === "owner";

  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    try {
      await fn();
      if (ok) notify(ok);
    } catch (err) {
      notify(errText(err));
    }
    members.reload();
  };

  const add = (e: FormEvent) => {
    e.preventDefault();
    act(async () => {
      await api.addMember(farmId, { email, role: newRole, name: name || undefined, password: password || undefined });
      setEmail(""); setName(""); setPassword("");
    }, t("set.memberAdded"));
  };

  const roles: Role[] = ["owner", "manager", "viewer"];
  return (
    <div className="grid grid-2" style={{ alignItems: "start" }}>
      <div className="card">
        <div className="card-head"><div><h2>{t("set.members")}</h2><div className="muted small">{t("set.rolesHelp")}</div></div></div>
        <table>
          <thead><tr><th>{t("set.name")}</th><th>{t("set.role")}</th><th /></tr></thead>
          <tbody>
            {members.data?.map((m) => (
              <tr key={m.user_id}>
                <td>{m.name}<div className="muted small" dir="ltr" style={{ textAlign: "start" }}>{m.email}</div></td>
                <td>
                  {isOwner ? (
                    <select value={m.role} onChange={(e) => act(() => api.setRole(farmId, m.user_id, e.target.value as Role), t("common.saved"))}>
                      {roles.map((r) => <option key={r} value={r}>{t(`set.role.${r}` as Key)}</option>)}
                    </select>
                  ) : t(`set.role.${m.role}` as Key)}
                </td>
                <td className="r">
                  {isOwner && (
                    <button className="ghost small" onClick={() => {
                      if (window.confirm(t("set.removeConfirm", { name: m.name }))) act(() => api.removeMember(farmId, m.user_id));
                    }}>{t("set.remove")}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {isOwner && (
        <form className="card" onSubmit={add}>
          <div className="card-head"><h2>{t("set.addMember")}</h2></div>
          <div className="form-grid one">
            <Field label={t("set.email")}><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required dir="ltr" /></Field>
            <Field label={t("set.role")}>
              <select value={newRole} onChange={(e) => setNewRole(e.target.value as Role)}>
                {roles.map((r) => <option key={r} value={r}>{t(`set.role.${r}` as Key)}</option>)}
              </select>
            </Field>
            <Field label={t("set.name")}><input value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label={t("set.firstPassword")}>
              <input type="password" autoComplete="new-password" minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr" />
            </Field>
          </div>
          <div className="row" style={{ marginTop: 14 }}><button className="primary" type="submit">{t("common.add")}</button></div>
        </form>
      )}
    </div>
  );
}

function Devices({ farmId, notify }: { farmId: number; notify: Notify }) {
  const { t } = useI18n();
  const keys = usePolling<DeviceKey[]>(() => api.deviceKeys(farmId), 60000, [farmId]);
  const [name, setName] = useState("");
  const [created, setCreated] = useState<DeviceKey | null>(null);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setCreated(await api.createDeviceKey(farmId, name));
      setName("");
      keys.reload();
    } catch (err) {
      notify(errText(err));
    }
  };

  return (
    <div className="card">
      <div className="card-head"><div><h2>{t("set.devices")}</h2><div className="muted small">{t("set.keysHelp")}</div></div></div>
      {created?.key && (
        <div className="info-banner">
          {t("set.newKey")}<br /><code className="secret" dir="ltr">{created.key}</code>
        </div>
      )}
      <table>
        <thead><tr><th>{t("set.name")}</th><th>{t("set.prefix")}</th><th>{t("set.created")}</th><th>{t("set.lastUsed")}</th><th /></tr></thead>
        <tbody>
          {keys.data?.map((k) => (
            <tr key={k.id} className={k.revoked_at ? "muted" : ""}>
              <td>{k.name}</td>
              <td><code dir="ltr">{k.prefix}…</code></td>
              <td>{dateTime(k.created_at)}</td>
              <td>{k.last_used_at ? ago(k.last_used_at) : t("set.never")}</td>
              <td className="r">
                {k.revoked_at ? t("set.revoked") : (
                  <button className="ghost small" onClick={async () => {
                    if (!window.confirm(t("set.revokeConfirm", { name: k.name }))) return;
                    try { await api.revokeDeviceKey(farmId, k.id); } catch (err) { notify(errText(err)); }
                    keys.reload();
                  }}>{t("set.revoke")}</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="row" style={{ marginTop: 14 }} onSubmit={create}>
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder={t("set.keyName")} required style={{ flex: 1, minWidth: 200 }} />
        <button type="submit">{t("set.createKey")}</button>
      </form>
    </div>
  );
}

function Exports({ notify }: { notify: Notify }) {
  const { t } = useI18n();
  const [days, setDays] = useState(90);
  const get = (path: string, name: string) => download(`${path}?days=${days}`, name).catch((e) => notify(errText(e)));
  return (
    <div className="card">
      <div className="card-head"><div><h2>{t("set.exports")}</h2><div className="muted small">{t("set.exportsHelp")}</div></div></div>
      <div className="row" style={{ flexWrap: "wrap" }}>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t("w.period")}>
          {[30, 90, 180, 365].map((d) => <option key={d} value={d}>{t("set.lastDays", { n: d })}</option>)}
        </select>
        <button onClick={() => get("/api/exports/irrigation.csv", `irrigation-${days}d.csv`)}>⤓ {t("set.exportIrrigation")}</button>
        <button onClick={() => get("/api/exports/water.csv", `water-${days}d.csv`)}>⤓ {t("set.exportWater")}</button>
      </div>
    </div>
  );
}

function Audit({ farmId }: { farmId: number }) {
  const { t } = useI18n();
  const { data, error } = usePolling(() => api.audit(farmId, 200), 60000, [farmId]);
  if (error) return <div className="error-banner">{error}</div>;
  return (
    <div className="card" style={{ overflowX: "auto" }}>
      <p className="muted small">{t("aud.help")}</p>
      {!data?.length ? <div className="empty">{t("aud.none")}</div> : (
        <table>
          <thead><tr><th>{t("aud.when")}</th><th>{t("aud.who")}</th><th>{t("aud.action")}</th><th>{t("aud.details")}</th></tr></thead>
          <tbody>
            {data.map((a) => (
              <tr key={a.id}>
                <td className="small">{dateTime(a.at)}</td>
                <td className="small" dir="ltr">{a.actor}</td>
                <td>{t(`aud.a.${a.action}` as Key) === `aud.a.${a.action}` ? a.action : t(`aud.a.${a.action}` as Key)}
                  {a.object_type && <span className="muted small"> · {a.object_type} {a.object_id ?? ""}</span>}</td>
                <td className="small muted" dir="ltr" style={{ maxWidth: 420, wordBreak: "break-word" }}>
                  {Object.entries(a.details).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function SubscriptionTab() {
  const { t } = useI18n();
  const orgs = usePolling(api.organizations, 300000);
  const org = orgs.data?.[0];
  const usage = usePolling(() => (org ? api.orgUsage(org.id) : Promise.resolve(null)), 300000, [org?.id]);
  const subs = usePolling(() => (org ? api.subscriptions(org.id) : Promise.resolve([])), 300000, [org?.id]);
  if (orgs.data && !org) return <div className="card empty">{t("org.none")}</div>;
  if (!org) return <div className="empty">{t("common.loading")}</div>;
  const u = usage.data;
  return (
    <div className="grid grid-2" style={{ alignItems: "start" }}>
      <div className="card">
        <div className="card-head"><h2>{org.name}</h2><span className="chip">{t(`org.status.${org.status}` as Key)}</span></div>
        <div className="kv" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div><span>{t("org.plan")}</span><b>{u?.plan ?? "—"}</b></div>
          <div><span>{t("org.zones")}</span><b>{u ? (u.max_zones != null ? `${u.zones} / ${u.max_zones}` : u.zones) : "—"}</b></div>
          <div><span>{t("org.farms")}</span><b>{u?.farm_list.map((f) => f.name).join(", ") || "—"}</b></div>
          <div><span>{t("org.ends")}</span><b>{u?.ends_on ?? "—"}</b></div>
          {org.ice && <div><span>ICE</span><b dir="ltr">{org.ice}</b></div>}
          {org.contact_email && <div><span>{t("set.email")}</span><b dir="ltr">{org.contact_email}</b></div>}
        </div>
        <p className="estimate-note">{t("org.help")}</p>
      </div>
      <div className="card" style={{ overflowX: "auto" }}>
        <div className="card-head"><h2>{t("org.subscriptions")}</h2></div>
        <table>
          <thead><tr><th>{t("org.plan")}</th><th>{t("org.period")}</th><th className="r">{t("org.zonesBilled")}</th><th>{t("org.statusCol")}</th><th>{t("org.invoice")}</th></tr></thead>
          <tbody>
            {(subs.data ?? []).map((s) => (
              <tr key={s.id}><td>{s.plan.name}</td><td className="small">{s.starts_on} → {s.ends_on ?? "…"}</td><td className="r">{s.zones_billed}</td>
                <td>{t(`org.sub.${s.status}` as Key)}</td><td className="small" dir="ltr">{s.invoice_ref ?? "—"}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function Settings() {
  const { t } = useI18n();
  const { me } = useAuth();
  const [tab, setTab] = useState<Tab>("profile");
  const [farmId, setFarmId] = useState<number | null>(me?.farms[0]?.id ?? null);
  const [toast, setToast] = useState<string | null>(null);
  if (!me) return null;

  const farm = me.farms.find((f) => f.id === farmId) ?? null;
  const notify: Notify = (msg) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 4000);
  };
  const tabs: { id: Tab; label: Key; show: boolean }[] = [
    { id: "profile", label: "set.profile", show: true },
    { id: "team", label: "set.team", show: !!farm },
    { id: "devices", label: "set.devices", show: !!farm && canWrite(farm.role) },
    { id: "exports", label: "set.exports", show: true },
    { id: "audit", label: "set.audit", show: !!farm && farm.role === "owner" },
    { id: "subscription", label: "set.subscription", show: me.is_admin || me.farms.some((f) => f.role === "owner") },
  ];

  return (
    <>
      <div className="page-head">
        <h1>{t("set.title")}</h1>
        {me.farms.length > 1 && (tab === "team" || tab === "devices" || tab === "audit") && (
          <label className="row small muted">
            {t("set.farm")}
            <select value={farmId ?? ""} onChange={(e) => setFarmId(Number(e.target.value))}>
              {me.farms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </label>
        )}
      </div>
      <div className="tabs" role="tablist">
        {tabs.filter((x) => x.show).map((x) => (
          <button key={x.id} role="tab" aria-selected={tab === x.id} className={tab === x.id ? "on" : ""} onClick={() => setTab(x.id)}>
            {t(x.label)}
          </button>
        ))}
      </div>
      {tab === "profile" && <Profile me={me} notify={notify} />}
      {tab === "team" && (farm ? <Team farmId={farm.id} role={farm.role} notify={notify} /> : <div className="empty">{t("set.noFarm")}</div>)}
      {tab === "devices" && farm && <Devices farmId={farm.id} notify={notify} />}
      {tab === "exports" && <Exports notify={notify} />}
      {tab === "audit" && farm && <Audit farmId={farm.id} />}
      {tab === "subscription" && <SubscriptionTab />}
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
