import type { ReactNode } from "react";
import type { RecommendationSummary } from "../api";
import { fmt } from "../format";
import { LANGS, useI18n, type Lang } from "../i18n";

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
  const { t } = useI18n();
  if (!rec) return <Status tone="info">{t("urgency.none")}</Status>;
  const h = fmt(rec.hours_until_irrigation, 0);
  switch (rec.urgency) {
    case "critical":
      return <Status tone="critical">{t("urgency.critical")}</Status>;
    case "now":
      return <Status tone="serious">{t("urgency.now")}</Status>;
    case "soon":
      return <Status tone="warning">{t("urgency.soon", { h })}</Status>;
    case "hold":
      return <Status tone="warning">{t("urgency.hold")}</Status>;
    default:
      return <Status tone="good">{rec.hours_until_irrigation != null ? t("urgency.goodNext", { h }) : t("urgency.good")}</Status>;
  }
}

export function SeverityStatus({ severity }: { severity: "info" | "warning" | "critical" }) {
  const { tc } = useI18n();
  const tone: Tone = severity === "critical" ? "critical" : severity === "warning" ? "warning" : "info";
  return <Status tone={tone}>{tc("severity", severity)}</Status>;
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
  const { t } = useI18n();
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
        aria-label={t("gauge.label")}
      >
        {value != null && <div className="fill" style={{ width: pos(value) }} />}
        <div className="mark" style={{ insetInlineStart: pos(fc) }} title={t("gauge.fcTitle", { v: fmt(fc, 0) })} />
        {trigger != null && (
          <div className="mark" style={{ insetInlineStart: pos(trigger) }} title={t("gauge.triggerTitle", { v: fmt(trigger, 1) })} />
        )}
      </div>
      <div className="gauge-legend">
        <span>{t("gauge.wp", { v: fmt(wp, 0) })}</span>
        {trigger != null && <span>{t("gauge.trigger", { v: fmt(trigger, 1) })}</span>}
        <span>{t("gauge.fc", { v: fmt(fc, 0) })}</span>
      </div>
    </div>
  );
}

export function LanguageSwitcher({ compact = false }: { compact?: boolean }) {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="segmented lang-switch" role="group" aria-label={t("nav.language")}>
      {LANGS.map((l) => (
        <button key={l.code} type="button" className={lang === l.code ? "on" : ""} lang={l.code}
          onClick={() => setLang(l.code as Lang)}>
          {compact ? l.code.toUpperCase() : l.label}
        </button>
      ))}
    </div>
  );
}

/** Labelled form control. */
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small className="muted">{hint}</small>}
    </label>
  );
}
