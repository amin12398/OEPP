import { Link } from "react-router-dom";
import { api, type ZoneCard } from "../api";
import { MoistureGauge, Status, Tile, UrgencyStatus } from "../components/ui";
import { ago, fmt, label, litres, usePolling } from "../format";

function ZoneTile({ z }: { z: ZoneCard }) {
  const rec = z.recommendation;
  return (
    <Link to={`/zones/${z.id}`} className="card zone-card">
      <div className="spread" style={{ alignItems: "flex-start" }}>
        <div style={{ minWidth: 0 }}>
          <h2>{z.name}</h2>
          <div className="muted small" style={{ marginTop: 2 }}>
            {z.crop ? `${label(z.crop)} · ${label(z.stage)} · day\u00a0${z.days_after_planting}` : "No crop assigned"}
          </div>
        </div>
        {z.active_event ? <span className="chip water">💧 Irrigating</span> : <UrgencyStatus rec={rec} />}
      </div>

      <MoistureGauge value={z.latest.soil_moisture} fc={z.field_capacity_pct} wp={z.wilting_point_pct} />

      <div className="metrics">
        <div className="metric"><div className="m-label">Moisture</div><div className="m-value">{fmt(z.latest.soil_moisture, 1, "%")}</div></div>
        <div className="metric"><div className="m-label">EC</div><div className="m-value">{fmt(z.latest.ec, 2)}</div></div>
        <div className="metric"><div className="m-label">Soil temp.</div><div className="m-value">{fmt(z.latest.soil_temperature, 1, "°")}</div></div>
      </div>

      <div className="spread small muted">
        <span>
          {rec?.should_irrigate && rec.status === "pending"
            ? `Proposed: ${litres(rec.volume_l)} · ${fmt(rec.duration_min, 0)} min`
            : `Water today: ${litres(z.water_today_l)}`}
        </span>
        <span className="row">
          {z.open_alerts > 0 && <Status tone="critical">{z.open_alerts} alert{z.open_alerts > 1 ? "s" : ""}</Status>}
          <span className="chip">{z.automation_mode}</span>
        </span>
      </div>
    </Link>
  );
}

export default function Overview() {
  const { data, error } = usePolling(api.overview, 15000);

  if (error && !data) return <div className="error-banner">Cannot reach the platform: {error}</div>;
  if (!data) return <div className="empty">Loading…</div>;

  const zones = data.farms.flatMap((f) => f.greenhouses.flatMap((g) => g.zones));
  const toIrrigate = zones.filter((z) => z.recommendation?.should_irrigate && z.recommendation.status === "pending").length;
  const waterToday = zones.reduce((s, z) => s + z.water_today_l, 0);
  const requirement = zones.reduce((s, z) => s + (z.recommendation?.daily_requirement_l ?? 0), 0);

  return (
    <>
      {error && <div className="error-banner">Connection problem, showing last data: {error}</div>}
      <div className="page-head">
        <div>
          <div className="crumbs">{data.farms.map((f) => f.name).join(", ")}</div>
          <h1>Overview</h1>
        </div>
        <span className="muted small">Updated {ago(data.generated_at)}</span>
      </div>

      <div className="grid grid-4">
        <Tile label="Zones to irrigate" value={toIrrigate} sub={`of ${zones.length} zones`} />
        <Tile label="Water applied today" value={litres(waterToday)} sub={`crop use ≈ ${litres(requirement)}/day`} />
        <Tile
          label="Open alerts"
          value={data.open_alerts}
          sub={data.critical_alerts ? <Status tone="critical">{data.critical_alerts} critical</Status> : "none critical"}
        />
        <Tile
          label="Irrigating now"
          value={zones.filter((z) => z.active_event).length}
          sub={zones.filter((z) => z.active_event).map((z) => z.name).join(", ") || "all valves closed"}
        />
      </div>

      {data.farms.map((farm) =>
        farm.greenhouses.map((gh) => (
          <section key={gh.id}>
            <div className="section-title">
              <h2>{gh.name} <span className="muted small" style={{ fontWeight: 400 }}>· {farm.name}{farm.region ? `, ${farm.region}` : ""}</span></h2>
              <span className="row small muted">
                <span>🌡 {fmt(gh.latest.air_temperature, 1, " °C")}</span>
                <span>💧 {fmt(gh.latest.air_humidity, 0, " % RH")}</span>
              </span>
            </div>
            <div className="grid zones">
              {gh.zones.map((z) => <ZoneTile key={z.id} z={z} />)}
            </div>
          </section>
        )),
      )}
      {data.farms.length === 0 && (
        <div className="card empty">No farm yet. Run <code>python -m app.seed</code> or create one through the API.</div>
      )}
    </>
  );
}
