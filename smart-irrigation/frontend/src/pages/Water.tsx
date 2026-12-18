import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { TooltipProps } from "recharts";
import { api, canWrite, download } from "../api";
import { useAuth } from "../auth";
import { Status, Tile } from "../components/ui";
import { fmt, litres, shortDate, usePolling } from "../format";
import { useI18n, type Key } from "../i18n";

const SERIES: { key: "applied" | "required"; label: Key; color: string }[] = [
  { key: "applied", label: "w.seriesApplied", color: "var(--series-1)" },
  { key: "required", label: "w.seriesRequired", color: "var(--series-2)" },
];

function DayTooltip({ active, payload, label }: TooltipProps<number, string>) {
  const { t } = useI18n();
  if (!active || !payload?.length) return null;
  return (
    <div className="tooltip">
      <div className="tt">{shortDate(label as string)}</div>
      {SERIES.map((s) => {
        const v = payload.find((p) => p.dataKey === s.key)?.value;
        return (
          <div key={s.key}>
            <span className="tk" style={{ background: s.color }} />
            <span className="tv">{litres(v as number)}</span> <span className="tt">{t(s.label)}</span>
          </div>
        );
      })}
    </div>
  );
}

/** Zone comparison, recommendation follow-up and outside weather for one farm. */
function FarmAnalytics({ farmId, days, role }: { farmId: number; days: number; role: "owner" | "manager" | "viewer" }) {
  const { t, tc } = useI18n();
  const a = usePolling(() => api.analytics(farmId, days), 120000, [farmId, days]);
  const w = usePolling(() => api.weather(farmId), 600000, [farmId]);
  const [msg, setMsg] = useState<string | null>(null);
  const rec = a.data?.recommendations;
  const refresh = async () => {
    try {
      await api.refreshWeather(farmId);
      w.reload();
      setMsg(null);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <>
      <div className="section-title"><h2>{t("an.compare")}</h2>
        {a.data?.water.measured_share_pct != null && <span className="muted small">{t("an.measuredShare", { v: fmt(a.data.water.measured_share_pct, 0) })}</span>}
      </div>
      <div className="card" style={{ overflowX: "auto" }}>
        <table>
          <thead>
            <tr><th>{t("w.zone")}</th><th>{t("an.cropStage")}</th><th className="r">{t("an.perDay")}</th><th className="r">{t("an.perM2")}</th>
              <th className="r">{t("an.perPlant")}</th><th className="r">{t("an.events")}</th><th className="r">{t("an.interval")}</th>
              <th className="r">{t("an.duration")}</th><th className="r">{t("an.trend")}</th><th className="r">{t("ov.moisture")}</th></tr>
          </thead>
          <tbody>
            {(a.data?.zones ?? []).map((z) => (
              <tr key={z.zone_id}>
                <td>{z.zone}<div className="muted small">{z.greenhouse}</div></td>
                <td>{z.crop ? `${tc("crop", z.crop)} · ${tc("stage", z.stage)}` : "—"}</td>
                <td className="r">{litres(z.l_per_day)}{z.requirement_l_day != null && <div className="muted small">{t("an.need", { v: litres(z.requirement_l_day) })}</div>}</td>
                <td className="r">{fmt(z.l_per_m2_day, 2, t("an.lUnit"))}</td>
                <td className="r">{fmt(z.l_per_plant_day, 2, t("an.lUnit"))}</td>
                <td className="r">{z.events}</td>
                <td className="r">{fmt(z.mean_interval_h, 1, " h")}</td>
                <td className="r">{fmt(z.mean_duration_min, 0, " min")}</td>
                <td className="r">{z.trend_l_per_day2 == null ? <span className="muted small">{t("an.trendNa")}</span>
                  : `${z.trend_l_per_day2 > 0 ? "↗" : z.trend_l_per_day2 < 0 ? "↘" : "→"} ${fmt(z.trend_l_per_day2, 1, t("an.lPerDayUnit"))}`}</td>
                <td className="r">{fmt(z.soil_moisture_pct, 1, " %")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="estimate-note">{t("an.compareHelp")}</p>
      </div>

      <div className="grid grid-2" style={{ marginTop: 16, alignItems: "start" }}>
        <div className="card">
          <div className="card-head"><h2>{t("rh.farmTitle")}</h2></div>
          {rec ? (
            <div className="kv" style={{ gridTemplateColumns: "1fr 1fr" }}>
              <div><span>{t("rh.proposals")}</span><b>{rec.total}</b></div>
              <div><span>{t("rh.acceptance")}</span><b>{fmt(rec.acceptance_pct, 0, " %")}</b></div>
              <div><span>{t("rec.rejected")}</span><b>{rec.by_status.rejected ?? 0}</b></div>
              <div><span>{t("rh.adjusted")}</span><b>{rec.adjusted}</b></div>
            </div>
          ) : <div className="muted small">—</div>}
          {rec && Object.keys(rec.rejection_reasons).length > 0 && (
            <div className="pill-list">{Object.entries(rec.rejection_reasons).map(([r, n]) => <span key={r} className="chip">{t(`rej.${r}` as Key)} × {n}</span>)}</div>
          )}
          <p className="estimate-note">{t("rh.help")}</p>
        </div>

        <div className="card" style={{ overflowX: "auto" }}>
          <div className="card-head"><h2>{t("wx.title")}</h2>
            {canWrite(role) && <button className="ghost small" onClick={refresh}>↻ {t("wx.refresh")}</button>}
          </div>
          {msg && <div className="small"><Status tone="warning">{msg}</Status></div>}
          {w.data && w.data.days.length > 0 ? (
            <table className="subtable">
              <thead><tr><th>{t("w.date")}</th><th className="r">{t("wx.temp")}</th><th className="r">{t("wx.et0")}</th><th className="r">{t("wx.rain")}</th><th /></tr></thead>
              <tbody>
                {w.data.days.map((d) => (
                  <tr key={d.day} style={d.day === w.data!.today ? { fontWeight: 600 } : undefined}>
                    <td>{shortDate(d.day)}</td>
                    <td className="r">{fmt(d.t_min_c, 0)}–{fmt(d.t_max_c, 0, " °C")}</td>
                    <td className="r">{fmt(d.et0_mm, 1, " mm")}</td>
                    <td className="r">{fmt(d.precipitation_mm, 1, " mm")}</td>
                    <td className="small muted">{d.is_forecast ? t("wx.forecast") : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="muted small">{t("wx.none")}</div>}
          <p className="estimate-note">{t("wx.help")}</p>
        </div>
      </div>
    </>
  );
}

export default function Water() {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const [days, setDays] = useState(14);
  const { data, error } = usePolling(() => api.water(days), 60000, [days]);

  const byDay = new Map<string, { date: string; applied: number; required: number }>();
  for (const r of data?.rows ?? []) {
    const d = byDay.get(r.date) ?? { date: r.date, applied: 0, required: 0 };
    d.applied += r.applied_l;
    d.required += r.required_l ?? 0;
    byDay.set(r.date, d);
  }
  const daily = [...byDay.values()].sort((a, b) => a.date.localeCompare(b.date));
  const rtl = lang === "ar";

  return (
    <>
      <div className="page-head">
        <div><h1>{t("w.title")}</h1><div className="muted" style={{ marginTop: 4 }}>{t("w.subtitle")}</div></div>
        <div className="row">
          <button className="ghost" onClick={() => download(`/api/exports/water.csv?days=${days}`, `water-${days}d.csv`)}>
            ⤓ {t("w.export")}
          </button>
          <div className="segmented" role="group" aria-label={t("w.period")}>
            {[7, 14, 30].map((d) => (
              <button key={d} className={days === d ? "on" : ""} onClick={() => setDays(d)}>{t("w.days", { n: d })}</button>
            ))}
          </div>
        </div>
      </div>
      {error && <div className="error-banner">{error}</div>}
      {data && (
        <>
          <div className="grid grid-3">
            <Tile label={t("w.applied")} value={litres(data.total_applied_l)} sub={t("w.appliedSub", { n: days })} />
            <Tile label={t("w.requirement")} value={litres(data.total_required_l)} sub={t("w.requirementSub")} />
            <Tile
              label={data.excess_l > 0 ? t("w.above") : t("w.below")}
              value={litres(Math.abs(data.excess_l))}
              sub={data.total_required_l ? t("w.pctApplied", { v: fmt((100 * data.total_applied_l) / data.total_required_l, 0) }) : "—"}
            />
          </div>

          <div className="card" style={{ marginTop: 16 }}>
            <div className="card-head"><h2>{t("w.daily")}</h2></div>
            <div className="legend">
              {SERIES.map((s) => <span key={s.key}><i style={{ background: s.color }} />{t(s.label)}</span>)}
            </div>
            {daily.length === 0 ? <div className="empty">{t("w.noData")}</div> : (
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={daily} barGap={2} barCategoryGap="30%" margin={{ top: 6, right: 8, bottom: 0, left: 8 }}>
                  <CartesianGrid stroke="var(--grid)" vertical={false} />
                  {/* time runs right-to-left in Arabic, like the text */}
                  <XAxis dataKey="date" reversed={rtl} tick={{ fontSize: 11, fill: "var(--ink-2)" }} stroke="var(--axis)"
                    tickLine={false} tickFormatter={(d: string) => shortDate(d)} />
                  <YAxis orientation={rtl ? "right" : "left"} tick={{ fontSize: 11, fill: "var(--ink-2)" }} stroke="transparent"
                    tickLine={false} width={64} tickFormatter={(v: number) => litres(v)} />
                  <Tooltip content={<DayTooltip />} cursor={{ fill: "var(--surface-2)" }} />
                  {SERIES.map((s) => (
                    <Bar key={s.key} dataKey={s.key} fill={s.color} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>

          <div className="card" style={{ marginTop: 16, overflowX: "auto" }}>
            <div className="card-head"><h2>{t("w.byZone")}</h2></div>
            <table>
              <thead>
                <tr><th>{t("w.date")}</th><th>{t("w.zone")}</th><th className="r">{t("w.irrigations")}</th>
                  <th className="r">{t("w.seriesApplied")}</th><th className="r">{t("w.need")}</th><th className="r">{t("w.covered")}</th></tr>
              </thead>
              <tbody>
                {[...data.rows].reverse().map((r) => (
                  <tr key={`${r.date}-${r.zone_id}`}>
                    <td>{shortDate(r.date)}</td><td>{r.zone}</td><td className="r">{r.irrigations}</td>
                    <td className="r">{litres(r.applied_l)}</td><td className="r">{litres(r.required_l)}</td>
                    <td className="r">{fmt(r.coverage_pct, 0, " %")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {me?.farms.map((f) => <FarmAnalytics key={f.id} farmId={f.id} days={days} role={f.role} />)}
    </>
  );
}
