import { useEffect, useState, type FormEvent } from "react";
import { api, type CropProfile, type RejectionReason, type Stage, type Zone } from "../api";
import { dateTime, fmt, litres, shortDate, usePolling } from "../format";
import { useI18n, type Key } from "../i18n";
import { Field, Status } from "./ui";

type Run = (fn: () => Promise<unknown>, ok: string) => Promise<void>;

export const REJECTION_REASONS: RejectionReason[] = [
  "rain_or_wet", "already_irrigated", "sensor_doubt", "field_work", "water_unavailable", "too_much", "too_little", "other",
];

/** Reject a proposal with a reason: feedback reviewed by the agronomist, never used to retrain silently. */
export function RejectForm({ recId, busy, run, onCancel }: { recId: number; busy: boolean; run: Run; onCancel: () => void }) {
  const { t } = useI18n();
  const [reason, setReason] = useState<RejectionReason>("already_irrigated");
  const [feedback, setFeedback] = useState("");
  return (
    <form className="card" style={{ marginTop: 10, background: "var(--surface-2)" }}
      onSubmit={(e) => { e.preventDefault(); run(() => api.reject(recId, reason, feedback), t("zone.rejected")); onCancel(); }}>
      <div className="row" style={{ alignItems: "end", flexWrap: "wrap" }}>
        <Field label={t("rej.reason")}>
          <select value={reason} onChange={(e) => setReason(e.target.value as RejectionReason)}>
            {REJECTION_REASONS.map((r) => <option key={r} value={r}>{t(`rej.${r}` as Key)}</option>)}
          </select>
        </Field>
        <Field label={t("rej.comment")}>
          <input value={feedback} maxLength={1000} onChange={(e) => setFeedback(e.target.value)} style={{ width: 260 }} />
        </Field>
        <button className="danger" type="submit" disabled={busy}>{t("zone.reject")}</button>
        <button type="button" className="ghost" onClick={onCancel}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}

export function ForecastPanel({ zoneId }: { zoneId: number }) {
  const { t } = useI18n();
  const { data } = usePolling(() => api.forecast(zoneId), 300000, [zoneId]);
  return (
    <div className="card">
      <div className="card-head">
        <h2>{t("fc.title")}</h2>
        <span className="chip">{t("fc.estimated")}</span>
      </div>
      {!data ? <div className="muted small">{t("common.loading")}</div> : data.days.length === 0 ? (
        <div className="muted small">{t("fc.none")}</div>
      ) : (
        <>
          <table className="subtable">
            <thead><tr><th>{t("w.date")}</th><th className="r">{t("fc.et0")}</th><th className="r">{t("fc.etc")}</th><th className="r">{t("fc.need")}</th></tr></thead>
            <tbody>
              {data.days.map((d) => (
                <tr key={d.day}>
                  <td>{shortDate(d.day)}{d.t_max_c != null && <span className="muted small"> · {fmt(d.t_max_c, 0, "°")}</span>}</td>
                  <td className="r">{fmt(d.et0_outside_mm, 1, " mm")}</td>
                  <td className="r">{fmt(d.etc_mm, 2, " mm")}</td>
                  <td className="r">{litres(d.requirement_l)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="kv" style={{ gridTemplateColumns: "1fr 1fr", marginBottom: 0 }}>
            <div><span>{t("fc.total")}</span><b>{litres(data.total_l)}</b></div>
            <div><span>{t("fc.nextIrrigation")}</span><b>{data.hours_until_irrigation != null ? t("fc.inHours", { h: fmt(data.hours_until_irrigation, 0) })
              : data.urgency === "now" || data.urgency === "critical" ? t("urgency.now") : "—"}</b></div>
          </div>
          <p className="estimate-note">
            {data.method === "weather_forecast" ? t("fc.methodWeather") : t("fc.methodRecent")}
            {data.limitations.filter((l) => l !== "no_weather_forecast").map((l) => ` ${t(`fc.lim.${l}` as Key)}`).join("")}
          </p>
        </>
      )}
    </div>
  );
}

const STAGES: Stage[] = ["initial", "development", "mid_season", "late_season"];

export function CropCyclePanel({ zone, editable, run, onChanged }: { zone: Zone; editable: boolean; run: Run; onChanged: () => void }) {
  const { t, tc } = useI18n();
  const cycles = usePolling(() => api.cycles(zone.id), 120000, [zone.id]);
  const [profiles, setProfiles] = useState<CropProfile[]>([]);
  const [mode, setMode] = useState<"none" | "open" | "close">("none");
  const [form, setForm] = useState({ crop: "", planted: new Date().toISOString().slice(0, 10), plants: "", variety: "", ended: new Date().toISOString().slice(0, 10), yield: "" });
  useEffect(() => { api.cropProfiles().then(setProfiles).catch(() => setProfiles([])); }, []);
  const current = cycles.data?.find((c) => c.ended_on == null) ?? null;
  const crop = (id: number) => profiles.find((p) => p.id === id);
  const set = (k: keyof typeof form, v: string) => setForm((f) => ({ ...f, [k]: v }));
  const done = () => { setMode("none"); cycles.reload(); onChanged(); };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mode === "open") {
      run(async () => {
        await api.openCycle(zone.id, {
          crop_profile_id: Number(form.crop || profiles[0]?.id), planted_on: form.planted,
          plant_count: form.plants ? Number(form.plants) : undefined, variety: form.variety || undefined,
        });
        done();
      }, t("cyc.opened"));
    } else if (current) {
      run(async () => {
        await api.closeCycle(current.id, { ended_on: form.ended, yield_kg: form.yield ? Number(form.yield) : null });
        done();
      }, t("cyc.closed"));
    }
  };

  return (
    <div className="card">
      <div className="card-head"><h2>{t("cyc.title")}</h2>
        {current ? <Status tone="good">{t("cyc.inProgress")}</Status> : <span className="chip">{t("cyc.noneOpen")}</span>}
      </div>
      {current && (
        <div className="kv" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div><span>{t("cyc.crop")}</span><b>{tc("crop", crop(current.crop_profile_id)?.crop)}{current.variety ? ` · ${current.variety}` : ""}</b></div>
          <div><span>{t("cyc.planted")}</span><b>{shortDate(current.planted_on)}</b></div>
          <div><span>{t("zs.plants")}</span><b>{current.plant_count || "—"}</b></div>
          <div><span>{t("cyc.expectedEnd")}</span><b>{current.expected_end_on ? shortDate(current.expected_end_on) : "—"}</b></div>
        </div>
      )}

      <Field label={t("cyc.stage")} hint={t("cyc.stageHelp")}>
        <select value={zone.stage_override ?? ""} disabled={!editable}
          onChange={(e) => run(async () => { await api.updateZone(zone.id, { stage_override: (e.target.value || null) as Stage | null }); onChanged(); }, t("common.saved"))}>
          <option value="">{t("cyc.stageCalendar")}</option>
          {STAGES.map((s) => <option key={s} value={s}>{tc("stage", s)}</option>)}
        </select>
      </Field>

      {editable && mode === "none" && (
        <div className="row" style={{ marginTop: 10 }}>
          {current
            ? <button onClick={() => setMode("close")}>{t("cyc.close")}</button>
            : <button className="primary" onClick={() => setMode("open")}>{t("cyc.open")}</button>}
        </div>
      )}
      {mode !== "none" && (
        <form onSubmit={submit} className="form-grid" style={{ marginTop: 10 }}>
          {mode === "open" ? (
            <>
              <Field label={t("cyc.crop")}>
                <select value={form.crop} onChange={(e) => set("crop", e.target.value)}>
                  {profiles.map((p) => <option key={p.id} value={p.id}>{tc("crop", p.crop)} · {p.variety}</option>)}
                </select>
              </Field>
              <Field label={t("cyc.planted")}><input type="date" required value={form.planted} onChange={(e) => set("planted", e.target.value)} /></Field>
              <Field label={t("zs.plants")}><input type="number" min={0} value={form.plants} onChange={(e) => set("plants", e.target.value)} /></Field>
              <Field label={t("cyc.variety")}><input value={form.variety} onChange={(e) => set("variety", e.target.value)} /></Field>
            </>
          ) : (
            <>
              <Field label={t("cyc.ended")}><input type="date" required value={form.ended} onChange={(e) => set("ended", e.target.value)} /></Field>
              <Field label={t("cyc.yield")}><input type="number" min={0} step="any" value={form.yield} onChange={(e) => set("yield", e.target.value)} /></Field>
            </>
          )}
          <div className="row">
            <button className="primary" type="submit">{t("common.save")}</button>
            <button type="button" className="ghost" onClick={() => setMode("none")}>{t("common.cancel")}</button>
          </div>
        </form>
      )}

      {cycles.data && cycles.data.filter((c) => c.ended_on).length > 0 && (
        <table className="subtable" style={{ marginTop: 10 }}>
          <thead><tr><th>{t("cyc.crop")}</th><th>{t("cyc.planted")}</th><th>{t("cyc.ended")}</th><th className="r">{t("cyc.yield")}</th></tr></thead>
          <tbody>
            {cycles.data.filter((c) => c.ended_on).map((c) => (
              <tr key={c.id}><td>{tc("crop", crop(c.crop_profile_id)?.crop)}</td><td>{shortDate(c.planted_on)}</td>
                <td>{shortDate(c.ended_on!)}</td><td className="r">{fmt(c.yield_kg, 0, " kg")}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export function RecHistoryPanel({ zoneId }: { zoneId: number }) {
  const { t, tc } = useI18n();
  const { data } = usePolling(() => api.recHistory(zoneId, 30), 60000, [zoneId]);
  if (!data) return null;
  return (
    <div className="card" style={{ overflowX: "auto" }}>
      <div className="card-head">
        <h2>{t("rh.title")}</h2>
        <span className="muted small">{t("rh.summary", { n: data.total, acc: fmt(data.acceptance_pct, 0, " %"), adj: data.adjusted })}</span>
      </div>
      {Object.keys(data.rejection_reasons).length > 0 && (
        <div className="pill-list" style={{ marginBottom: 8 }}>
          {Object.entries(data.rejection_reasons).map(([r, n]) => <span key={r} className="chip">{t(`rej.${r}` as Key) ?? r} × {n}</span>)}
        </div>
      )}
      {data.items.length === 0 ? <div className="muted small">{t("rh.none")}</div> : (
        <table>
          <thead><tr><th>{t("zone.requested")}</th><th className="r">{t("zone.planned")}</th><th>{t("zone.status")}</th><th>{t("rh.by")}</th><th>{t("rh.feedback")}</th></tr></thead>
          <tbody>
            {data.items.slice(0, 15).map((r) => (
              <tr key={r.id}>
                <td>{dateTime(r.created_at)}</td>
                <td className="r">{litres(r.volume_l)} · {fmt(r.duration_min, 0)} {t("common.min")}
                  {r.approved_duration_min != null && <div className="muted small">{t("rh.adjustedTo", { n: fmt(r.approved_duration_min, 0) })}</div>}</td>
                <td>{tc("rec", r.status)}</td>
                <td className="small">{r.decided_by ?? "—"}</td>
                <td className="small">{r.rejection_reason ? t(`rej.${r.rejection_reason}` as Key) : ""}{r.feedback ? ` — ${r.feedback}` : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
