import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { TooltipProps } from "recharts";
import { api, download } from "../api";
import { Tile } from "../components/ui";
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

export default function Water() {
  const { t, lang } = useI18n();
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
    </>
  );
}
