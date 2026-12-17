import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { TooltipProps } from "recharts";
import { api } from "../api";
import { Tile } from "../components/ui";
import { fmt, litres, usePolling } from "../format";

const SERIES = [
  { key: "applied", label: "Applied", color: "var(--series-1)" },
  { key: "required", label: "Crop requirement", color: "var(--series-2)" },
] as const;

function DayTooltip({ active, payload, label }: TooltipProps<number, string>) {
  if (!active || !payload?.length) return null;
  return (
    <div className="tooltip">
      <div className="tt">{label}</div>
      {SERIES.map((s) => {
        const v = payload.find((p) => p.dataKey === s.key)?.value;
        return (
          <div key={s.key}>
            <span className="tk" style={{ background: s.color }} />
            <span className="tv">{litres(v as number)}</span> <span className="tt">{s.label}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function Water() {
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

  return (
    <>
      <div className="page-head">
        <div><h1>Water use</h1><div className="muted" style={{ marginTop: 4 }}>Applied irrigation compared with the crop water requirement (ETc)</div></div>
        <div className="segmented" role="group" aria-label="Period">
          {[7, 14, 30].map((d) => (
            <button key={d} className={days === d ? "on" : ""} onClick={() => setDays(d)}>{d} days</button>
          ))}
        </div>
      </div>
      {error && <div className="error-banner">{error}</div>}
      {data && (
        <>
          <div className="grid grid-3">
            <Tile label="Water applied" value={litres(data.total_applied_l)} sub={`last ${days} days, all zones`} />
            <Tile label="Crop requirement" value={litres(data.total_required_l)} sub="estimated from ETc, efficiency and leaching" />
            <Tile
              label={data.excess_l > 0 ? "Above requirement" : "Below requirement"}
              value={litres(Math.abs(data.excess_l))}
              sub={data.total_required_l ? `${fmt((100 * data.total_applied_l) / data.total_required_l, 0)} % of requirement applied` : "—"}
            />
          </div>

          <div className="card" style={{ marginTop: 16 }}>
            <div className="card-head"><h2>Daily volume</h2></div>
            <div className="legend">
              {SERIES.map((s) => <span key={s.key}><i style={{ background: s.color }} />{s.label}</span>)}
            </div>
            {daily.length === 0 ? <div className="empty">No data for this period yet.</div> : (
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={daily} barGap={2} barCategoryGap="30%" margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                  <CartesianGrid stroke="var(--grid)" vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: "var(--ink-2)" }} stroke="var(--axis)" tickLine={false}
                    tickFormatter={(d: string) => new Date(d).toLocaleDateString([], { day: "2-digit", month: "short" })} />
                  <YAxis tick={{ fontSize: 11, fill: "var(--ink-2)" }} stroke="transparent" tickLine={false} width={56}
                    tickFormatter={(v: number) => (v >= 1000 ? `${v / 1000} m³` : `${v} L`)} />
                  <Tooltip content={<DayTooltip />} cursor={{ fill: "var(--surface-2)" }} />
                  {SERIES.map((s) => (
                    <Bar key={s.key} dataKey={s.key} fill={s.color} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>

          <div className="card" style={{ marginTop: 16, overflowX: "auto" }}>
            <div className="card-head"><h2>By zone and day</h2></div>
            <table>
              <thead><tr><th>Date</th><th>Zone</th><th className="r">Irrigations</th><th className="r">Applied</th><th className="r">Requirement</th><th className="r">Need covered</th></tr></thead>
              <tbody>
                {[...data.rows].reverse().map((r) => (
                  <tr key={`${r.date}-${r.zone_id}`}>
                    <td>{r.date}</td><td>{r.zone}</td><td className="r">{r.irrigations}</td>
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
