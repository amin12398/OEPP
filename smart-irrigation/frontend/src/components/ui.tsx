import type { ReactNode } from "react";
import type { RecommendationSummary } from "../api";
import { fmt } from "../format";

type Tone = "good" | "warning" | "serious" | "critical" | "info";
const ICON: Record<Tone, string> = { good: "✓", warning: "!", serious: "▲", critical: "✕", info: "i" };

/** Status colour always travels with an icon and a text label, never alone. */
export function Status({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={`status ${tone}`}>
      <span className="dot" aria-hidden />
      <span className="icon" aria-hidden>{ICON[tone]}</span>
      {children}
    </span>
  );
}

export function UrgencyStatus({ rec }: { rec: Pick<RecommendationSummary, "urgency" | "hours_until_irrigation"> | null }) {
  if (!rec) return <Status tone="info">No recommendation yet</Status>;
  switch (rec.urgency) {
    case "critical":
      return <Status tone="critical">Water stress — irrigate</Status>;
    case "now":
      return <Status tone="serious">Irrigate now</Status>;
    case "soon":
      return <Status tone="warning">Irrigate in ~{fmt(rec.hours_until_irrigation, 0)} h</Status>;
    case "hold":
      return <Status tone="warning">On hold — check system</Status>;
    default:
      return (
        <Status tone="good">
          Well watered{rec.hours_until_irrigation != null ? ` · next in ~${fmt(rec.hours_until_irrigation, 0)} h` : ""}
        </Status>
      );
  }
}

export function SeverityStatus({ severity }: { severity: "info" | "warning" | "critical" }) {
  const tone: Tone = severity === "critical" ? "critical" : severity === "warning" ? "warning" : "info";
  return <Status tone={tone}>{severity}</Status>;
}

export function Tile({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="card tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      {sub && <div className="tile-sub">{sub}</div>}
    </div>
  );
}

/** Soil moisture between wilting point and field capacity, with the irrigation trigger marked. */
export function MoistureGauge({
  value, fc, wp, triggerPct,
}: { value: number | null | undefined; fc: number; wp: number; triggerPct?: number }) {
  const lo = Math.max(0, wp - 3);
  const hi = fc + 5;
  const pos = (v: number) => `${Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100))}%`;
  const trigger = triggerPct != null ? fc - (triggerPct / 100) * (fc - wp) : null;
  return (
    <div>
      <div
        className="gauge"
        role="meter"
        aria-valuemin={lo}
        aria-valuemax={hi}
        aria-valuenow={value ?? undefined}
        aria-label="Soil moisture"
      >
        {value != null && <div className="fill" style={{ width: pos(value) }} />}
        <div className="mark" style={{ left: pos(fc) }} title={`Field capacity ${fc}%`} />
        {trigger != null && <div className="mark" style={{ left: pos(trigger) }} title={`Irrigation trigger ${trigger.toFixed(1)}%`} />}
      </div>
      <div className="gauge-legend">
        <span>WP {wp}%</span>
        {trigger != null && <span>trigger {trigger.toFixed(1)}%</span>}
        <span>FC {fc}%</span>
      </div>
    </div>
  );
}
