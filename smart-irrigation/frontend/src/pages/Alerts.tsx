import { useState } from "react";
import { Link } from "react-router-dom";
import { api, canWrite } from "../api";
import { SeverityStatus, Status } from "../components/ui";
import { ago, dateTime, usePolling } from "../format";
import { useI18n } from "../i18n";

export default function Alerts() {
  const { t, tc } = useI18n();
  const [status, setStatus] = useState<"open" | "resolved" | "all">("open");
  const { data, error, reload } = usePolling(() => api.alerts(status), 15000, [status]);
  const overview = usePolling(api.overview, 60000);
  const zoneInfo = (id: number | null) => {
    for (const f of overview.data?.farms ?? []) {
      for (const g of f.greenhouses) {
        const z = g.zones.find((x) => x.id === id);
        if (z) return { name: z.name, role: f.role };
      }
    }
    return null;
  };

  const act = async (fn: () => Promise<unknown>) => {
    await fn();
    reload();
  };

  return (
    <>
      <div className="page-head">
        <div><h1>{t("al.title")}</h1><div className="muted" style={{ marginTop: 4 }}>{t("al.subtitle")}</div></div>
        <div className="segmented" role="group" aria-label={t("al.status")}>
          {(["open", "resolved", "all"] as const).map((s) => (
            <button key={s} className={status === s ? "on" : ""} onClick={() => setStatus(s)}>{t(`al.${s}`)}</button>
          ))}
        </div>
      </div>
      {error && <div className="error-banner">{error}</div>}
      <div className="card">
        {!data ? <div className="empty">{t("common.loading")}</div> : data.length === 0 ? (
          <div className="empty"><Status tone="good">{t("al.none")}</Status></div>
        ) : data.map((a) => {
          const zone = zoneInfo(a.zone_id);
          return (
            <div className="alert-row" key={a.id}>
              <SeverityStatus severity={a.severity} />
              <div>
                <div className="row">
                  <b>{tc("alert", a.kind)}</b>
                  {a.zone_id && <Link to={`/zones/${a.zone_id}`} className="small muted">{zone?.name ?? t("al.zone", { id: a.zone_id })}</Link>}
                </div>
                <div style={{ marginTop: 4, lineHeight: 1.45 }}>{a.message}</div>
                <div className="small muted" style={{ marginTop: 4 }}>
                  {t("al.firstSeen", { t: dateTime(a.created_at) })} · {t("al.lastSeen", { ago: ago(a.last_seen_at) })}
                  {a.acknowledged_at && ` · ${t("al.acked", { ago: ago(a.acknowledged_at) })}`}
                  {a.resolved_at && ` · ${t("al.resolvedAgo", { ago: ago(a.resolved_at) })}`}
                </div>
              </div>
              {!a.resolved_at && (
                <div className="row">
                  {!a.acknowledged_at && <button onClick={() => act(() => api.acknowledge(a.id))}>{t("al.acknowledge")}</button>}
                  {canWrite(zone?.role) && <button onClick={() => act(() => api.resolve(a.id))}>{t("al.resolve")}</button>}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}
