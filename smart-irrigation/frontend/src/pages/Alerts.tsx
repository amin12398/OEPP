import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { SeverityStatus, Status } from "../components/ui";
import { ago, dateTime, label, usePolling } from "../format";

export default function Alerts() {
  const [status, setStatus] = useState<"open" | "resolved" | "all">("open");
  const { data, error, reload } = usePolling(() => api.alerts(status), 15000, [status]);
  const zones = usePolling(api.overview, 60000);
  const zoneName = (id: number | null) =>
    zones.data?.farms.flatMap((f) => f.greenhouses.flatMap((g) => g.zones)).find((z) => z.id === id)?.name;

  const act = async (fn: () => Promise<unknown>) => {
    await fn();
    reload();
  };

  return (
    <>
      <div className="page-head">
        <div><h1>Alerts</h1><div className="muted" style={{ marginTop: 4 }}>Leaks, abnormal flow or pressure, excess consumption and sensor faults</div></div>
        <div className="segmented" role="group" aria-label="Alert status">
          {(["open", "resolved", "all"] as const).map((s) => (
            <button key={s} className={status === s ? "on" : ""} onClick={() => setStatus(s)}>{s}</button>
          ))}
        </div>
      </div>
      {error && <div className="error-banner">{error}</div>}
      <div className="card">
        {!data ? <div className="empty">Loading…</div> : data.length === 0 ? (
          <div className="empty"><Status tone="good">No {status === "all" ? "" : status} alerts</Status></div>
        ) : data.map((a) => (
          <div className="alert-row" key={a.id}>
            <SeverityStatus severity={a.severity} />
            <div>
              <div className="row">
                <b>{label(a.kind)}</b>
                {a.zone_id && <Link to={`/zones/${a.zone_id}`} className="small muted">{zoneName(a.zone_id) ?? `zone ${a.zone_id}`}</Link>}
              </div>
              <div style={{ marginTop: 4, lineHeight: 1.45 }}>{a.message}</div>
              <div className="small muted" style={{ marginTop: 4 }}>
                first seen {dateTime(a.created_at)} · last seen {ago(a.last_seen_at)}
                {a.acknowledged_at && ` · acknowledged ${ago(a.acknowledged_at)}`}
                {a.resolved_at && ` · resolved ${ago(a.resolved_at)}`}
              </div>
            </div>
            {!a.resolved_at && (
              <div className="row">
                {!a.acknowledged_at && <button onClick={() => act(() => api.acknowledge(a.id))}>Acknowledge</button>}
                <button onClick={() => act(() => api.resolve(a.id))}>Resolve</button>
              </div>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
