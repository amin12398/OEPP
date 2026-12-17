import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Metric, type Point, type RecommendationDetail, type Zone } from "../api";
import { MetricChart } from "../components/MetricChart";
import { MoistureGauge, SeverityStatus, Status, UrgencyStatus } from "../components/ui";
import { ago, dateTime, fmt, label, litres, usePolling } from "../format";

const RANGES = [
  { hours: 24, bucket: 10, label: "24 h" },
  { hours: 72, bucket: 30, label: "3 days" },
  { hours: 24 * 7, bucket: 60, label: "7 days" },
];

function RecommendationCard({
  rec, zoneId, busy, run,
}: { rec: RecommendationDetail | null; zoneId: number; busy: boolean; run: (fn: () => Promise<unknown>, ok: string) => void }) {
  const [minutes, setMinutes] = useState<string>("");
  if (!rec) {
    return (
      <div className="card">
        <div className="card-head"><h2>Irrigation recommendation</h2></div>
        <p className="muted">No recommendation computed yet.</p>
        <button className="primary" disabled={busy} onClick={() => run(() => api.computeRecommendation(zoneId), "Recommendation updated")}>
          Compute now
        </button>
      </div>
    );
  }
  const d = rec.details;
  const pending = rec.status === "pending";
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Irrigation recommendation</h2>
          <div className="muted small">computed {ago(rec.created_at)} · confidence {rec.confidence} · {label(rec.status)}</div>
        </div>
        <UrgencyStatus rec={{ urgency: rec.urgency, hours_until_irrigation: d.hours_until_irrigation }} />
      </div>

      {rec.should_irrigate && (
        <div className="row" style={{ gap: 18, margin: "4px 0 6px" }}>
          <div><div className="muted small">Next pulse</div><div style={{ fontSize: 24, fontWeight: 600 }}>{litres(rec.volume_l)}</div></div>
          <div><div className="muted small">Duration</div><div style={{ fontSize: 24, fontWeight: 600 }}>{fmt(rec.duration_min, 0)} min</div></div>
          {d.pulses > 1 && (
            <div><div className="muted small">Total to refill</div><div style={{ fontSize: 24, fontWeight: 600 }}>{litres(d.total_volume_l)}</div>
              <div className="muted small">{d.pulses} pulses</div></div>
          )}
        </div>
      )}

      <div className="kv">
        <div><span>ET₀ (greenhouse)</span><b>{fmt(d.et0_mm, 2)} mm/d</b></div>
        <div><span>Kc · ETc</span><b>{fmt(d.kc, 2)} · {fmt(d.etc_mm, 2)} mm/d</b></div>
        <div><span>Depletion</span><b>{fmt(d.depletion_mm, 1)} / {fmt(d.taw_mm, 0)} mm</b></div>
        <div><span>Daily crop need</span><b>{litres(rec.daily_requirement_l)}</b></div>
        <div><span>Root depth</span><b>{fmt(d.root_depth_m * 100, 0)} cm</b></div>
        <div><span>Stress threshold (RAW)</span><b>{fmt(d.raw_mm, 1)} mm</b></div>
        <div><span>Leaching fraction</span><b>{fmt(d.leaching_fraction * 100, 0)} %</b></div>
        <div><span>VPD</span><b>{fmt(d.vpd_kpa, 2)} kPa</b></div>
      </div>

      <h3 style={{ marginBottom: 6 }}>Why</h3>
      <ul className="reasons">{d.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      {d.warnings.length > 0 && <ul className="warnings">{d.warnings.map((w) => <li key={w}>⚠ {w}</li>)}</ul>}

      <div className="row" style={{ marginTop: 14 }}>
        {pending && (
          <>
            <button className="primary" disabled={busy}
              onClick={() => run(() => api.approve(rec.id, minutes ? Number(minutes) : undefined), "Irrigation started")}>
              Approve &amp; irrigate
            </button>
            <input type="number" min={1} max={180} placeholder={`${Math.round(rec.duration_min)} min`} value={minutes}
              onChange={(e) => setMinutes(e.target.value)} style={{ width: 96 }} aria-label="Adjust duration in minutes" />
            <button disabled={busy} onClick={() => run(() => api.reject(rec.id), "Recommendation rejected")}>Reject</button>
          </>
        )}
        <button className="ghost" disabled={busy} onClick={() => run(() => api.computeRecommendation(zoneId), "Recommendation updated")}>
          ↻ Recompute
        </button>
      </div>
    </div>
  );
}

export default function ZoneDetail() {
  const zoneId = Number(useParams().id);
  const [range, setRange] = useState(RANGES[0]);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [manual, setManual] = useState("20");

  const summary = usePolling(() => api.zoneSummary(zoneId), 10000, [zoneId]);
  const zone = usePolling<Zone>(() => api.zone(zoneId), 60000, [zoneId]);
  const events = usePolling(() => api.events(zoneId), 15000, [zoneId]);
  const alerts = usePolling(() => api.alerts("open", zoneId), 15000, [zoneId]);
  const series = usePolling(async () => {
    const s = await api.zoneSummary(zoneId);
    const zoneMetrics: Metric[] = ["soil_moisture", "ec", "water_flow", "water_pressure"];
    const ghMetrics: Metric[] = ["air_temperature", "air_humidity"];
    const out: Partial<Record<Metric, Point[]>> = {};
    await Promise.all([
      ...zoneMetrics.map(async (m) => { out[m] = await api.timeseries(m, { zone_id: zoneId }, range.hours, range.bucket); }),
      ...ghMetrics.map(async (m) => { out[m] = await api.timeseries(m, { greenhouse_id: s.greenhouse.id }, range.hours, range.bucket); }),
    ]);
    return out;
  }, 30000, [zoneId, range]);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      setToast(ok);
    } catch (e) {
      setToast(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      summary.reload(); events.reload(); alerts.reload();
      window.setTimeout(() => setToast(null), 4000);
    }
  };

  const s = summary.data;
  const z = zone.data;
  if (summary.error && !s) return <div className="error-banner">{summary.error}</div>;
  if (!s || !z) return <div className="empty">Loading…</div>;

  const fcPct = z.field_capacity * 100;
  const wpPct = z.wilting_point * 100;
  const triggerPct = fcPct - (z.trigger_depletion_pct / 100) * (fcPct - wpPct);
  const sd = series.data;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumbs"><Link to="/">Overview</Link> / {s.greenhouse.name}</div>
          <h1>{s.name}</h1>
          <div className="muted" style={{ marginTop: 4 }}>
            {label(s.crop)} · {label(s.stage)} (day {s.days_after_planting}) · {s.area_m2} m²
          </div>
        </div>
        <div className="row">
          <label className="small muted" htmlFor="mode">Automation</label>
          <select id="mode" value={z.automation_mode} disabled={busy}
            onChange={(e) => run(async () => { await api.updateZone(zoneId, { automation_mode: e.target.value as Zone["automation_mode"] }); zone.reload(); }, "Automation mode updated")}>
            <option value="manual">Manual — advice only</option>
            <option value="approval">Approval — I confirm each irrigation</option>
            <option value="auto">Automatic</option>
          </select>
        </div>
      </div>

      <div className="grid grid-3" style={{ gridTemplateColumns: "minmax(0,2fr) minmax(0,1fr)" }}>
        <RecommendationCard rec={s.recommendation_detail} zoneId={zoneId} busy={busy} run={run} />

        <div className="grid" style={{ alignContent: "start" }}>
          <div className="card">
            <div className="card-head">
              <h2>Root zone</h2>
              <span className="muted small">{fmt(s.latest.soil_moisture, 1, "%")} moisture</span>
            </div>
            <MoistureGauge value={s.latest.soil_moisture} fc={+fcPct.toFixed(1)} wp={+wpPct.toFixed(1)} triggerPct={z.trigger_depletion_pct} />
            <div className="kv" style={{ gridTemplateColumns: "1fr 1fr", marginBottom: 0 }}>
              <div><span>EC</span><b>{fmt(s.latest.ec, 2, " dS/m")}</b></div>
              <div><span>Soil temperature</span><b>{fmt(s.latest.soil_temperature, 1, " °C")}</b></div>
              <div><span>Air</span><b>{fmt(s.greenhouse.latest.air_temperature, 1, " °C")} · {fmt(s.greenhouse.latest.air_humidity, 0, "%")}</b></div>
              <div><span>Water today</span><b>{litres(s.water_today_l)}</b></div>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <h2>Valve</h2>
              {s.valve_state === "open" ? <span className="chip water">💧 Open</span> : <span className="chip">{s.valve_state ?? "—"}</span>}
            </div>
            <div className="kv" style={{ gridTemplateColumns: "1fr 1fr", marginTop: 0 }}>
              <div><span>Flow</span><b>{fmt(s.latest.water_flow, 1, " L/min")}</b></div>
              <div><span>Pressure</span><b>{fmt(s.latest.water_pressure, 2, " bar")}</b></div>
            </div>
            {s.active_event ? (
              <div className="row">
                <span className="small muted">{label(s.active_event.status)} · {s.active_event.source} · {fmt(s.active_event.planned_duration_min, 0)} min</span>
                <button className="danger" disabled={busy} onClick={() => run(() => api.stop(zoneId), "Stop command sent")}>Stop</button>
              </div>
            ) : (
              <div className="row">
                <input type="number" min={1} max={180} value={manual} onChange={(e) => setManual(e.target.value)} style={{ width: 80 }} aria-label="Manual duration in minutes" />
                <span className="small muted">min</span>
                <button disabled={busy || !Number(manual)} onClick={() => run(() => api.irrigate(zoneId, Number(manual)), "Manual irrigation started")}>
                  Irrigate manually
                </button>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head"><h2>Alerts</h2><Link to="/alerts" className="small muted">all alerts →</Link></div>
            {alerts.data?.length ? alerts.data.map((a) => (
              <div key={a.id} style={{ marginBottom: 10 }}>
                <div className="row"><SeverityStatus severity={a.severity} /><b>{label(a.kind)}</b></div>
                <div className="small muted" style={{ marginTop: 4 }}>{a.message}</div>
              </div>
            )) : <div className="row"><Status tone="good">No open alerts</Status></div>}
          </div>
        </div>
      </div>

      <div className="section-title">
        <h2>Measurements</h2>
        <div className="segmented" role="group" aria-label="Time range">
          {RANGES.map((r) => (
            <button key={r.label} className={r === range ? "on" : ""} onClick={() => setRange(r)}>{r.label}</button>
          ))}
        </div>
      </div>
      <div className="grid grid-2">
        <MetricChart metric="soil_moisture" points={sd?.soil_moisture ?? null} hours={range.hours}
          references={[{ value: +fcPct.toFixed(1), label: "Field capacity" }, { value: +triggerPct.toFixed(1), label: "Trigger" }]} />
        <MetricChart metric="ec" points={sd?.ec ?? null} hours={range.hours} />
        <MetricChart metric="air_temperature" points={sd?.air_temperature ?? null} hours={range.hours} />
        <MetricChart metric="air_humidity" points={sd?.air_humidity ?? null} hours={range.hours} />
        <MetricChart metric="water_flow" points={sd?.water_flow ?? null} hours={range.hours} band={false} />
        <MetricChart metric="water_pressure" points={sd?.water_pressure ?? null} hours={range.hours} band={false}
          references={[{ value: z.pressure_min_bar, label: "Min" }, { value: z.pressure_max_bar, label: "Max" }]} />
      </div>

      <div className="section-title"><h2>Irrigation history</h2></div>
      <div className="card" style={{ overflowX: "auto" }}>
        {events.data?.length ? (
          <table>
            <thead>
              <tr><th>Requested</th><th>Source</th><th>Status</th><th className="r">Planned</th><th className="r">Applied</th>
                <th className="r">Moisture before → after</th><th>Note</th></tr>
            </thead>
            <tbody>
              {events.data.map((e) => (
                <tr key={e.id}>
                  <td>{dateTime(e.requested_at)}</td>
                  <td>{e.source}</td>
                  <td>{label(e.status)}</td>
                  <td className="r">{fmt(e.planned_duration_min, 0)} min · {litres(e.planned_volume_l)}</td>
                  <td className="r">{litres(e.actual_volume_l)}</td>
                  <td className="r">{fmt(e.moisture_before, 1, "%")} → {fmt(e.moisture_after, 1, "%")}</td>
                  <td className="muted small">{e.note ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">No irrigation recorded yet.</div>}
      </div>
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
