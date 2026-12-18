import { Link } from "react-router-dom";
import { api, type ZoneCard } from "../api";
import { MoistureGauge, Status, Tile, UrgencyStatus } from "../components/ui";
import { ago, fmt, litres, usePolling } from "../format";
import { useI18n } from "../i18n";

function ZoneTile({ z }: { z: ZoneCard }) {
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
  const { data, error } = usePolling(api.overview, 15000);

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

      {data.farms.map((farm) =>
        farm.greenhouses.map((gh) => (
          <section key={gh.id}>
            <div className="section-title">
              <h2>{gh.name} <span className="muted small" style={{ fontWeight: 400 }}>· {farm.name}{farm.region ? `, ${farm.region}` : ""}</span></h2>
              <span className="row small muted">
                <span>🌡 {fmt(gh.latest.air_temperature, 1, " °C")}</span>
                <span>💧 {fmt(gh.latest.air_humidity, 0, " %")}</span>
              </span>
            </div>
            <div className="grid zones">
              {gh.zones.map((z) => <ZoneTile key={z.id} z={z} />)}
            </div>
          </section>
        )),
      )}
      {data.farms.length === 0 && <div className="card empty">{t("ov.noFarm")}</div>}
    </>
  );
}
