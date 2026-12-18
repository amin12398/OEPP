import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, canWrite } from "../api";
import { MetricChart } from "../components/MetricChart";
import { Field, Status, Tile } from "../components/ui";
import { ago, fmt, METRIC_META, usePolling } from "../format";
import { useI18n } from "../i18n";
import { ZoneTile } from "./Overview";

/** Greenhouse dashboard: climate against the band set by the agronomist, every zone, every sensor. */
export default function Greenhouse() {
  const { t, tc } = useI18n();
  const ghId = Number(useParams().id);
  const summary = usePolling(() => api.greenhouseSummary(ghId), 15000, [ghId]);
  const temps = usePolling(() => api.timeseries("air_temperature", { greenhouse_id: ghId }, 72, 30), 60000, [ghId]);
  const hum = usePolling(() => api.timeseries("air_humidity", { greenhouse_id: ghId }, 72, 30), 60000, [ghId]);
  const [min, setMin] = useState<string | null>(null);
  const [max, setMax] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const g = summary.data;
  if (summary.error && !g) return <div className="error-banner">{summary.error}</div>;
  if (!g) return <div className="empty">{t("common.loading")}</div>;

  const band = g.air_temp_band;
  const temp = g.latest.air_temperature;
  const out = band && temp != null && ((band.max_c != null && temp > band.max_c) || (band.min_c != null && temp < band.min_c));
  const editable = canWrite(g.role);
  const stale = g.sensors.filter((s) => s.active && s.stale).length;

  const saveBand = async (e: FormEvent) => {
    e.preventDefault();
    const val = (v: string | null, cur: number | null | undefined) => (v === null ? cur ?? null : v.trim() === "" ? null : Number(v));
    try {
      await api.updateGreenhouse(g.id, { air_temp_min_c: val(min, band?.min_c), air_temp_max_c: val(max, band?.max_c) });
      setMsg(t("common.saved"));
      setMin(null);
      setMax(null);
      summary.reload();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const refs = [
    ...(band?.max_c != null ? [{ value: band.max_c, label: t("zone.max") }] : []),
    ...(band?.min_c != null ? [{ value: band.min_c, label: t("zone.min") }] : []),
  ];

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumbs"><Link to="/">{t("nav.overview")}</Link> / {g.farm.name}</div>
          <h1>{g.name}</h1>
          <div className="muted" style={{ marginTop: 4 }}>
            {fmt(g.area_m2, 0)} m² · {g.cover_type} · {t("gh.etFactor", { v: fmt(g.et_factor, 2) })}
            {g.water_ec_ds_m != null && ` · ${t("gh.waterEc", { v: fmt(g.water_ec_ds_m, 2) })}`}
          </div>
        </div>
        {g.farm.paused_at && <Status tone="critical">{t("op.paused")}</Status>}
      </div>

      <div className="grid grid-4">
        <Tile label={t("metric.air_temperature")} value={fmt(temp, 1, " °C")}
          sub={band ? (out ? <Status tone="warning">{temp! > (band.max_c ?? Infinity) ? t("gh.aboveBand") : t("gh.belowBand")}</Status>
            : t("gh.band", { min: fmt(band.min_c, 0), max: fmt(band.max_c, 0) })) : t("gh.noBand")} />
        <Tile label={t("metric.air_humidity")} value={fmt(g.latest.air_humidity, 0, " %")} sub={t("gh.measured")} />
        <Tile label={t("gh.sensors")} value={g.sensors.length}
          sub={stale ? <Status tone="warning">{t("gh.staleN", { n: stale })}</Status> : <Status tone="good">{t("gh.allReporting")}</Status>} />
        <Tile label={t("ov.openAlerts")} value={g.open_alerts} sub={<Link to="/alerts">{t("zone.allAlerts")}</Link>} />
      </div>

      <div className="grid grid-2" style={{ marginTop: 16 }}>
        <MetricChart metric="air_temperature" points={temps.data} hours={72} references={refs} />
        <MetricChart metric="air_humidity" points={hum.data} hours={72} />
      </div>

      {editable && (
        <form className="card" style={{ marginTop: 16 }} onSubmit={saveBand}>
          <div className="card-head"><h2>{t("gh.bandTitle")}</h2></div>
          <p className="muted small">{t("gh.bandHelp")}</p>
          <div className="row" style={{ alignItems: "end" }}>
            <Field label={t("gh.bandMin")}>
              <input type="number" step="0.5" value={min ?? band?.min_c ?? ""} onChange={(e) => setMin(e.target.value)} style={{ width: 110 }} />
            </Field>
            <Field label={t("gh.bandMax")}>
              <input type="number" step="0.5" value={max ?? band?.max_c ?? ""} onChange={(e) => setMax(e.target.value)} style={{ width: 110 }} />
            </Field>
            <button className="primary" type="submit">{t("common.save")}</button>
            {msg && <span className="small muted" role="status">{msg}</span>}
          </div>
        </form>
      )}

      <div className="section-title"><h2>{t("gh.zones")}</h2></div>
      <div className="grid zones">{g.zones.map((z) => <ZoneTile key={z.id} z={z} />)}</div>

      <div className="section-title"><h2>{t("gh.sensorTable")}</h2><Link to="/devices" className="small muted">{t("nav.devices")}</Link></div>
      <div className="card" style={{ overflowX: "auto" }}>
        <table>
          <thead>
            <tr><th>{t("dev.sensor")}</th><th>{t("dev.metric")}</th><th>{t("w.zone")}</th><th>{t("dev.device")}</th>
              <th className="r">{t("dev.lastValue")}</th><th>{t("dev.lastSeen")}</th><th>{t("dev.state")}</th></tr>
          </thead>
          <tbody>
            {g.sensors.map((s) => {
              const meta = METRIC_META[s.metric] ?? { unit: "", digits: 1 };
              return (
                <tr key={s.id}>
                  <td dir="ltr">{s.key}{s.depth_cm != null && <span className="muted small"> · {fmt(s.depth_cm, 0)} cm</span>}
                    {s.position && <div className="muted small">{s.position}</div>}</td>
                  <td>{tc("metric", s.metric)}</td>
                  <td>{s.zone ?? t("gh.wholeGreenhouse")}</td>
                  <td dir="ltr" className="small">{s.device_id}</td>
                  <td className="r">{fmt(s.last_value, meta.digits, meta.unit)}</td>
                  <td className="small">{ago(s.last_seen_at)}</td>
                  <td>
                    {!s.active ? <span className="chip">{t("dev.inactive")}</span>
                      : s.stale ? <Status tone="warning">{t("dev.stale")}</Status> : <Status tone="good">{t("dev.ok")}</Status>}
                    {s.calibrated && <span className="chip" style={{ marginInlineStart: 6 }}>{t("dev.calibrated")}</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
