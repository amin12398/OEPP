import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, canWrite, type Metric, type Point, type RecommendationDetail, type Zone } from "../api";
import { MetricChart } from "../components/MetricChart";
import { MoistureGauge, SeverityStatus, Status, UrgencyStatus } from "../components/ui";
import { CropCyclePanel, ForecastPanel, RecHistoryPanel, RejectForm } from "../components/ZonePanels";
import { Schedules, ZoneSettings } from "../components/ZoneSettings";
import { ago, dateTime, fmt, litres, usePolling } from "../format";
import { useI18n, type Key } from "../i18n";

const RANGES: { hours: number; bucket: number; label: Key }[] = [
  { hours: 24, bucket: 10, label: "range.24h" },
  { hours: 72, bucket: 30, label: "range.3d" },
  { hours: 24 * 7, bucket: 60, label: "range.7d" },
];

type Run = (fn: () => Promise<unknown>, ok: string) => Promise<void>;

function RecommendationCard({
  rec, zoneId, busy, run, editable,
}: { rec: RecommendationDetail | null; zoneId: number; busy: boolean; run: Run; editable: boolean }) {
  const { t, tc } = useI18n();
  const [minutes, setMinutes] = useState<string>("");
  const [rejecting, setRejecting] = useState(false);
  if (!rec) {
    return (
      <div className="card">
        <div className="card-head"><h2>{t("zone.recTitle")}</h2></div>
        <p className="muted">{t("zone.noRec")}</p>
        {editable && (
          <button className="primary" disabled={busy} onClick={() => run(() => api.computeRecommendation(zoneId), t("zone.recUpdated"))}>
            {t("zone.computeNow")}
          </button>
        )}
      </div>
    );
  }
  const d = rec.details;
  const pending = rec.status === "pending";
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>{t("zone.recTitle")}</h2>
          <div className="muted small">
            {t("zone.computed", { ago: ago(rec.created_at), conf: tc("conf", rec.confidence), status: tc("rec", rec.status) })}
          </div>
        </div>
        <UrgencyStatus rec={{ urgency: rec.urgency, hours_until_irrigation: d.hours_until_irrigation }} />
      </div>

      {rec.should_irrigate && (
        <div className="row" style={{ gap: 18, margin: "4px 0 6px" }}>
          <div><div className="muted small">{t("zone.nextPulse")}</div><div className="big-num">{litres(rec.volume_l)}</div></div>
          <div><div className="muted small">{t("zone.duration")}</div><div className="big-num">{fmt(rec.duration_min, 0)} {t("common.min")}</div></div>
          {d.pulses > 1 && (
            <div><div className="muted small">{t("zone.totalRefill")}</div><div className="big-num">{litres(d.total_volume_l)}</div>
              <div className="muted small">{t("zone.pulses", { n: d.pulses })}</div></div>
          )}
        </div>
      )}

      <div className="kv">
        <div><span>{t("zone.et0")}</span><b>{fmt(d.et0_mm, 2)} mm/24 h</b></div>
        <div><span>{t("zone.kcEtc")}</span><b>{fmt(d.kc, 2)} · {fmt(d.etc_mm, 2)} mm</b></div>
        <div><span>{t("zone.depletion")}</span><b>{fmt(d.depletion_mm, 1)} / {fmt(d.taw_mm, 0)} mm</b></div>
        <div><span>{t("zone.dailyNeed")}</span><b>{litres(rec.daily_requirement_l)}</b></div>
        <div><span>{t("zone.rootDepth")}</span><b>{fmt(d.root_depth_m * 100, 0)} cm</b></div>
        <div><span>{t("zone.raw")}</span><b>{fmt(d.raw_mm, 1)} mm</b></div>
        <div><span>{t("zone.leaching")}</span><b>{fmt(d.leaching_fraction * 100, 0)} %</b></div>
        <div><span>{t("zone.vpd")}</span><b>{fmt(d.vpd_kpa, 2)} kPa</b></div>
      </div>

      <h3 style={{ marginBottom: 6 }}>{t("zone.why")}</h3>
      <ul className="reasons">{d.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      {d.warnings.length > 0 && <ul className="warnings">{d.warnings.map((w) => <li key={w}>⚠ {w}</li>)}</ul>}

      {editable && (
        <div className="row" style={{ marginTop: 14 }}>
          {pending && (
            <>
              <button className="primary" disabled={busy}
                onClick={() => run(() => api.approve(rec.id, minutes ? Number(minutes) : undefined), t("zone.started"))}>
                {t("zone.approve")}
              </button>
              <input type="number" min={1} max={180} placeholder={`${Math.round(rec.duration_min)} ${t("common.min")}`} value={minutes}
                onChange={(e) => setMinutes(e.target.value)} style={{ width: 96 }} aria-label={t("zone.adjust")} />
              <button disabled={busy} onClick={() => setRejecting(true)}>{t("zone.reject")}…</button>
            </>
          )}
          <button className="ghost" disabled={busy} onClick={() => run(() => api.computeRecommendation(zoneId), t("zone.recUpdated"))}>
            ↻ {t("zone.recompute")}
          </button>
        </div>
      )}
      {editable && pending && rejecting && <RejectForm recId={rec.id} busy={busy} run={run} onCancel={() => setRejecting(false)} />}
    </div>
  );
}

export default function ZoneDetail() {
  const { t, tc } = useI18n();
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

  const run: Run = async (fn, ok) => {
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
  if (!s || !z) return <div className="empty">{t("common.loading")}</div>;

  const editable = canWrite(s.role);
  const fcPct = z.field_capacity * 100;
  const wpPct = z.wilting_point * 100;
  const triggerPct = fcPct - (z.trigger_depletion_pct / 100) * (fcPct - wpPct);
  const sd = series.data;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumbs"><Link to="/">{t("nav.overview")}</Link> / <Link to={`/greenhouses/${s.greenhouse.id}`}>{s.greenhouse.name}</Link></div>
          <h1>{s.name}</h1>
          <div className="muted" style={{ marginTop: 4 }}>
            {s.crop ? `${tc("crop", s.crop)} · ${tc("stage", s.stage)} (${z.stage_override ? t("cyc.stageSetByHand") : t("zone.day", { n: s.days_after_planting ?? "—" })})` : t("ov.noCrop")}
            {" · "}{fmt(s.area_m2, 0)} m²
          </div>
        </div>
        <div className="row">
          <label className="small muted" htmlFor="mode">{t("zone.automation")}</label>
          <select id="mode" value={z.automation_mode} disabled={busy || !editable}
            onChange={(e) => run(async () => { await api.updateZone(zoneId, { automation_mode: e.target.value as Zone["automation_mode"] }); zone.reload(); }, t("zone.modeUpdated"))}>
            <option value="manual">{t("mode.manualLong")}</option>
            <option value="approval">{t("mode.approvalLong")}</option>
            <option value="auto">{t("mode.autoLong")}</option>
          </select>
        </div>
      </div>

      <div className="grid grid-3" style={{ gridTemplateColumns: "minmax(0,2fr) minmax(0,1fr)" }}>
        <RecommendationCard rec={s.recommendation_detail} zoneId={zoneId} busy={busy} run={run} editable={editable} />

        <div className="grid" style={{ alignContent: "start" }}>
          <div className="card">
            <div className="card-head">
              <h2>{t("zone.rootZone")}</h2>
              <span className="muted small">{t("zone.moistureV", { v: fmt(s.latest.soil_moisture, 1, "%") })}</span>
            </div>
            <MoistureGauge value={s.latest.soil_moisture} fc={+fcPct.toFixed(1)} wp={+wpPct.toFixed(1)} triggerPct={z.trigger_depletion_pct} />
            <div className="kv" style={{ gridTemplateColumns: "1fr 1fr", marginBottom: 0 }}>
              <div><span>{t("ov.ec")}</span><b>{fmt(s.latest.ec, 2, " dS/m")}</b></div>
              <div><span>{t("metric.soil_temperature")}</span><b>{fmt(s.latest.soil_temperature, 1, " °C")}</b></div>
              <div><span>{t("zone.air")}</span><b>{fmt(s.greenhouse.latest.air_temperature, 1, " °C")} · {fmt(s.greenhouse.latest.air_humidity, 0, "%")}</b></div>
              <div><span>{t("zone.waterToday")}</span><b>{litres(s.water_today_l)}</b></div>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <h2>{t("zone.valve")}</h2>
              {s.valve_state === "open"
                ? <span className="chip water">💧 {t("zone.valveOpen")}</span>
                : <span className="chip">{s.valve_state === "closed" ? t("zone.valveClosed") : s.valve_state ?? "—"}</span>}
            </div>
            <div className="kv" style={{ gridTemplateColumns: "1fr 1fr", marginTop: 0 }}>
              <div><span>{t("zone.flow")}</span><b>{fmt(s.latest.water_flow, 1, " L/min")}</b></div>
              <div><span>{t("zone.pressure")}</span><b>{fmt(s.latest.water_pressure, 2, " bar")}</b></div>
            </div>
            {s.active_event ? (
              <div className="row">
                <span className="small muted">
                  {tc("evstatus", s.active_event.status)} · {tc("source", s.active_event.source)} · {fmt(s.active_event.planned_duration_min, 0)} {t("common.min")}
                </span>
                {editable && <button className="danger" disabled={busy} onClick={() => run(() => api.stop(zoneId), t("zone.stopSent"))}>{t("zone.stop")}</button>}
              </div>
            ) : editable ? (
              <div className="row">
                <input type="number" min={1} max={180} value={manual} onChange={(e) => setManual(e.target.value)} style={{ width: 80 }}
                  aria-label={t("zone.manualDuration")} />
                <span className="small muted">{t("common.min")}</span>
                <button disabled={busy || !Number(manual)} onClick={() => run(() => api.irrigate(zoneId, Number(manual)), t("zone.manualStarted"))}>
                  {t("zone.irrigateManually")}
                </button>
              </div>
            ) : null}
          </div>

          <div className="card">
            <div className="card-head"><h2>{t("zone.alerts")}</h2><Link to="/alerts" className="small muted">{t("zone.allAlerts")}</Link></div>
            {alerts.data?.length ? alerts.data.map((a) => (
              <div key={a.id} style={{ marginBottom: 10 }}>
                <div className="row"><SeverityStatus severity={a.severity} /><b>{tc("alert", a.kind)}</b></div>
                <div className="small muted" style={{ marginTop: 4 }}>{a.message}</div>
              </div>
            )) : <div className="row"><Status tone="good">{t("zone.noAlerts")}</Status></div>}
          </div>
        </div>
      </div>

      <div className="grid grid-2" style={{ marginTop: 16, alignItems: "start" }}>
        <ForecastPanel zoneId={zoneId} />
        <CropCyclePanel zone={z} editable={editable} run={run} onChanged={() => { zone.reload(); summary.reload(); }} />
      </div>

      <div className="section-title">
        <h2>{t("zone.measurements")}</h2>
        <div className="segmented" role="group" aria-label={t("zone.timeRange")}>
          {RANGES.map((r) => (
            <button key={r.label} className={r === range ? "on" : ""} onClick={() => setRange(r)}>{t(r.label)}</button>
          ))}
        </div>
      </div>
      <div className="grid grid-2">
        <MetricChart metric="soil_moisture" points={sd?.soil_moisture ?? null} hours={range.hours}
          references={[{ value: +fcPct.toFixed(1), label: t("zone.fieldCapacity") }, { value: +triggerPct.toFixed(1), label: t("zone.trigger") }]} />
        <MetricChart metric="ec" points={sd?.ec ?? null} hours={range.hours} />
        <MetricChart metric="air_temperature" points={sd?.air_temperature ?? null} hours={range.hours} />
        <MetricChart metric="air_humidity" points={sd?.air_humidity ?? null} hours={range.hours} />
        <MetricChart metric="water_flow" points={sd?.water_flow ?? null} hours={range.hours} band={false} />
        <MetricChart metric="water_pressure" points={sd?.water_pressure ?? null} hours={range.hours} band={false}
          references={[{ value: z.pressure_min_bar, label: t("zone.min") }, { value: z.pressure_max_bar, label: t("zone.max") }]} />
      </div>

      <div className="section-title"><h2>{t("zone.history")}</h2></div>
      <div className="card" style={{ overflowX: "auto" }}>
        {events.data?.length ? (
          <table>
            <thead>
              <tr><th>{t("zone.requested")}</th><th>{t("zone.source")}</th><th>{t("zone.status")}</th><th className="r">{t("zone.planned")}</th>
                <th className="r">{t("zone.applied")}</th><th className="r">{t("zone.moistureBA")}</th><th>{t("zone.note")}</th></tr>
            </thead>
            <tbody>
              {events.data.map((e) => (
                <tr key={e.id}>
                  <td>{dateTime(e.requested_at)}</td>
                  <td>{tc("source", e.source)}</td>
                  <td>{tc("evstatus", e.status)}</td>
                  <td className="r">{fmt(e.planned_duration_min, 0)} {t("common.min")} · {litres(e.planned_volume_l)}</td>
                  <td className="r">{litres(e.actual_volume_l)}</td>
                  <td className="r">{fmt(e.moisture_before, 1, "%")} → {fmt(e.moisture_after, 1, "%")}</td>
                  <td className="muted small">{e.note ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">{t("zone.noHistory")}</div>}
      </div>

      <div style={{ marginTop: 16 }}><RecHistoryPanel zoneId={zoneId} /></div>

      <div className="section-title"><h2>{t("zs.title")}</h2></div>
      <div className="grid grid-3" style={{ gridTemplateColumns: "minmax(0,3fr) minmax(0,2fr)", alignItems: "start" }}>
        <ZoneSettings zone={z} editable={editable} onSaved={zone.reload} run={run} />
        <Schedules zoneId={zoneId} editable={editable} run={run} />
      </div>
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
