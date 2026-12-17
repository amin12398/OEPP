import {
  Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { TooltipProps } from "recharts";
import type { Point } from "../api";
import { METRIC_META, dateTime, fmt, time } from "../format";

export interface Reference {
  value: number;
  label: string;
}

interface Props {
  metric: string;
  points: Point[] | null;
  references?: Reference[];
  hours: number;
  height?: number;
  /** Show the min–max band of each time bucket behind the mean line. */
  band?: boolean;
}

function ChartTooltip({ active, payload, unit, digits }: TooltipProps<number, string> & { unit: string; digits: number }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload as Point & { range?: [number, number] };
  return (
    <div className="tooltip">
      <div className="tt">{dateTime(p.t)}</div>
      <div>
        <span className="tk" style={{ background: "var(--series-1)" }} />
        <span className="tv">{fmt(p.v, digits, unit)}</span>
      </div>
      {p.min != null && p.max != null && p.min !== p.max && (
        <div className="tt">range {fmt(p.min, digits)}–{fmt(p.max, digits, unit)}</div>
      )}
    </div>
  );
}

export function MetricChart({ metric, points, references = [], hours, height = 200, band = true }: Props) {
  const meta = METRIC_META[metric];
  const data = (points ?? []).map((p) => ({ ...p, ts: new Date(p.t).getTime(), range: [p.min ?? p.v, p.max ?? p.v] }));
  const latest = data.length ? data[data.length - 1].v : null;
  const tickFmt = (ts: number) =>
    hours > 48 ? new Date(ts).toLocaleDateString([], { day: "2-digit", month: "short" }) : time(new Date(ts).toISOString());

  return (
    <div className="card chart-card">
      <div className="spread" style={{ alignItems: "baseline" }}>
        <h3>{meta.label}</h3>
        <span className="latest">{fmt(latest, meta.digits, meta.unit)}</span>
      </div>
      <div className="muted small" style={{ marginBottom: 8 }}>
        last {hours} h{references.length ? " · " + references.map((r) => `${r.label} ${fmt(r.value, meta.digits, meta.unit)}`).join(" · ") : ""}
      </div>
      {points === null ? (
        <div className="empty" style={{ height }}>Loading…</div>
      ) : data.length === 0 ? (
        <div className="empty" style={{ height }}>No readings in this period</div>
      ) : (
        <ResponsiveContainer width="100%" height={height}>
          <ComposedChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -12 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis
              dataKey="ts" type="number" scale="time" domain={["dataMin", "dataMax"]}
              tickFormatter={tickFmt} tick={{ fontSize: 11, fill: "var(--ink-2)" }}
              stroke="var(--axis)" tickLine={false} minTickGap={40}
            />
            <YAxis
              tick={{ fontSize: 11, fill: "var(--ink-2)" }} stroke="transparent" tickLine={false} width={48}
              domain={["auto", "auto"]} tickFormatter={(v: number) => fmt(v, meta.digits > 1 ? 1 : 0)}
            />
            <Tooltip
              content={<ChartTooltip unit={meta.unit} digits={meta.digits} />}
              cursor={{ stroke: "var(--ink-3)", strokeWidth: 1 }}
            />
            {band && <Area dataKey="range" stroke="none" fill="var(--series-1-wash)" isAnimationActive={false} />}
            {references.map((r) => (
              <ReferenceLine
                key={r.label} y={r.value} stroke="var(--ink-2)" strokeWidth={1.5} strokeDasharray="6 4"
                ifOverflow="extendDomain"
                label={{ value: `${r.label} ${fmt(r.value, meta.digits)}`, position: "insideTopRight", fontSize: 11, fill: "var(--ink-2)" }}
              />
            ))}
            <Line
              dataKey="v" stroke="var(--series-1)" strokeWidth={2} dot={false} strokeLinecap="round"
              strokeLinejoin="round" isAnimationActive={false}
              activeDot={{ r: 4, fill: "var(--series-1)", stroke: "var(--surface)", strokeWidth: 2 }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      )}
      {data.length > 0 && (
        <details className="table-view">
          <summary>Table view</summary>
          <div style={{ maxHeight: 200, overflow: "auto" }}>
            <table>
              <thead><tr><th>Time</th><th className="r">Mean</th><th className="r">Min</th><th className="r">Max</th></tr></thead>
              <tbody>
                {[...data].reverse().map((p) => (
                  <tr key={p.t}><td>{dateTime(p.t)}</td><td className="r">{fmt(p.v, meta.digits)}</td>
                    <td className="r">{fmt(p.min, meta.digits)}</td><td className="r">{fmt(p.max, meta.digits)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}
