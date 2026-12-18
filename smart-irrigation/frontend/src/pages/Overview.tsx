import { useState } from "react";
import { Link } from "react-router-dom";
import { api, canWrite, type Overview as OverviewData, type ZoneCard } from "../api";
import { MoistureGauge, Status, Tile, UrgencyStatus } from "../components/ui";
import { ago, fmt, litres, usePolling } from "../format";
import { useI18n } from "../i18n";

/** Farm status line: devices online, emergency stop / resume. */
export function FarmBar({ farm, onChange }: { farm: OverviewData["farms"][number]; onChange: () => void }) {
  const { t, tc } = useI18n();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const editable = canWrite(farm.role);
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      setMsg(ok);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      onChange();
      window.setTimeout(() => setMsg(null), 5000);
    }
  };
  const stop = () => {
    if (!window.confirm(t("op.stopConfirm", { farm: farm.name }))) return;
    act(async () => {
      const r = await api.emergencyStop(farm.id);
      return r;
    }, t("op.stopped"));
  };
  return (
    <div className={`card farm-bar${farm.paused_at ? " paused" : ""}`}>
      <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
        <b>{farm.name}</b>
        {farm.water_source && <span className="chip">{t("op.waterSource")}: {tc("water", farm.water_source)}</span>}
        <Link to="/devices" className="chip">
          {farm.devices.offline > 0
            ? <Status tone="warning">{t("op.devicesOffline", { n: farm.devices.offline, total: farm.devices.total })}</Status>
            : <Status tone="good">{t("op.devicesOnline", { n: farm.devices.online })}</Status>}
        </Link>
        {farm.paused_at && <Status tone="critical">{t("op.pausedSince", { ago: ago(farm.paused_at), by: farm.paused_by ?? "—" })}</Status>}
      </div>
      {editable && (
        <div className="row">
          {msg && <span className="small muted" role="status">{msg}</span>}
          {farm.paused_at
            ? <button className="primary" disabled={busy} onClick={() => act(() => api.resume(farm.id), t("op.resumed"))}>{t("op.resume")}</button>
            : <button className="danger" disabled={busy} onClick={stop}>⏻ {t("op.emergencyStop")}</button>}
        </div>
      )}
    </div>
  );
}

export function ZoneTile({ z }: { z: ZoneCard }) {
  const { t, tc } = useI18n();
  const rec = z.recommendation;
  return (
    <Link to={`/zones/${z.id}`} className="card zone-card">
      <div className="zc-head">
        <div className="zc-title">
          <h2>{z.name}</h2>
          <div className="muted small" style={{ marginTop: 2 }}>
            {z.crop
              ? t("ov.cropLine", { crop: tc("crop", z.crop), stage: tc("stage", z.stage), day: z.days_after_planting ?? "—" })
              : t("ov.noCrop")}
          </div>
        </div>
        {z.active_event ? <span className="chip water">💧 {t("ov.irrigating")}</span> : <UrgencyStatus rec={rec} />}
      </div>

      <MoistureGauge value={z.latest.soil_moisture} fc={z.field_capacity_pct} wp={z.wilting_point_pct} />

      <div className="metrics">
        <div className="metric"><div className="m-label">{t("ov.moisture")}</div><div className="m-value">{fmt(z.latest.soil_moisture, 1, "%")}</div></div>
        <div className="metric"><div className="m-label">{t("ov.ec")}</div><div className="m-value">{fmt(z.latest.ec, 2)}</div></div>
        <div className="metric"><div className="m-label">{t("ov.soilTemp")}</div><div className="m-value">{fmt(z.latest.soil_temperature, 1, "°")}</div></div>
      </div>

      <div className="spread small muted">
        <span>
          {rec?.should_irrigate && rec.status === "pending"
            ? t("ov.proposed", { v: litres(rec.volume_l), d: fmt(rec.duration_min, 0) })
            : t("ov.waterTodayShort", { v: litres(z.water_today_l) })}
        </span>
        <span className="row">
          {z.open_alerts > 0 && <Status tone="critical">{t("ov.alertsN", { n: z.open_alerts })}</Status>}
          <span className="chip">{tc("mode", z.automation_mode)}</span>
        </span>
      </div>
    </Link>
  );
}

export default function Overview() {
  const { t } = useI18n();
  const { data, error, reload } = usePolling(api.overview, 15000);

  if (error && !data) return <div className="error-banner">{t("common.unreachable", { error })}</div>;
  if (!data) return <div className="empty">{t("common.loading")}</div>;

  const zones = data.farms.flatMap((f) => f.greenhouses.flatMap((g) => g.zones));
  const toIrrigate = zones.filter((z) => z.recommendation?.should_irrigate && z.recommendation.status === "pending").length;
  const waterToday = zones.reduce((s, z) => s + z.water_today_l, 0);
  const requirement = zones.reduce((s, z) => s + (z.recommendation?.daily_requirement_l ?? 0), 0);
  const irrigating = zones.filter((z) => z.active_event);

  return (
    <>
      {error && <div className="error-banner">{t("common.connectionLost", { error })}</div>}
      <div className="page-head">
        <div>
          <div className="crumbs">{data.farms.map((f) => f.name).join(", ")}</div>
          <h1>{t("ov.title")}</h1>
        </div>
        <span className="muted small">{t("ov.updated", { ago: ago(data.generated_at) })}</span>
      </div>

      <div className="grid grid-4">
        <Tile label={t("ov.toIrrigate")} value={toIrrigate} sub={t("ov.ofZones", { n: zones.length })} />
        <Tile label={t("ov.waterToday")} value={litres(waterToday)} sub={t("ov.cropUse", { v: litres(requirement) })} />
        <Tile
          label={t("ov.openAlerts")}
          value={data.open_alerts}
          sub={data.critical_alerts ? <Status tone="critical">{t("ov.criticalN", { n: data.critical_alerts })}</Status> : t("ov.noneCritical")}
        />
        <Tile
          label={t("ov.irrigatingNow")}
          value={irrigating.length}
          sub={irrigating.map((z) => z.name).join(", ") || t("ov.allClosed")}
        />
      </div>

      {data.farms.map((farm) => (
        <div key={farm.id}>
          <FarmBar farm={farm} onChange={reload} />
          {farm.greenhouses.map((gh) => {
            const hot = gh.air_temp_band?.max_c != null && gh.latest.air_temperature != null && gh.latest.air_temperature > gh.air_temp_band.max_c;
            const cold = gh.air_temp_band?.min_c != null && gh.latest.air_temperature != null && gh.latest.air_temperature < gh.air_temp_band.min_c;
            return (
              <section key={gh.id}>
                <div className="section-title">
                  <h2><Link to={`/greenhouses/${gh.id}`}>{gh.name}</Link> <span className="muted small" style={{ fontWeight: 400 }}>· {farm.name}{farm.region ? `, ${farm.region}` : ""}</span></h2>
                  <span className="row small muted">
                    <span>🌡 {fmt(gh.latest.air_temperature, 1, " °C")}</span>
                    {(hot || cold) && <Status tone="warning">{hot ? t("gh.aboveBand") : t("gh.belowBand")}</Status>}
                    <span>💧 {fmt(gh.latest.air_humidity, 0, " %")}</span>
                  </span>
                </div>
                <div className="grid zones">
                  {gh.zones.map((z) => <ZoneTile key={z.id} z={z} />)}
                </div>
              </section>
            );
          })}
        </div>
      ))}
      {data.farms.length === 0 && <div className="card empty">{t("ov.noFarm")}</div>}
    </>
  );
}
