import { useEffect, useState, type FormEvent } from "react";
import { api, type CropProfile, type Schedule, type Zone } from "../api";
import { usePolling } from "../format";
import { useI18n, type Key } from "../i18n";
import { Field } from "./ui";

// Fractions are edited as percentages; the API stores them as 0–1.
const PCT = new Set(["field_capacity", "wilting_point", "wetted_fraction", "application_efficiency"]);

type NumKey = "area_m2" | "plant_count" | "field_capacity" | "wilting_point" | "wetted_fraction" | "trigger_depletion_pct"
  | "max_pulse_min" | "emitter_count" | "emitter_flow_lph" | "application_efficiency" | "pressure_min_bar"
  | "pressure_max_bar" | "max_daily_volume_l";

const NUM_FIELDS: { key: NumKey; label: Key; step: string }[] = [
  { key: "area_m2", label: "zs.area", step: "1" },
  { key: "plant_count", label: "zs.plants", step: "1" },
  { key: "field_capacity", label: "zs.fc", step: "0.1" },
  { key: "wilting_point", label: "zs.wp", step: "0.1" },
  { key: "wetted_fraction", label: "zs.wetted", step: "1" },
  { key: "trigger_depletion_pct", label: "zs.triggerPct", step: "1" },
  { key: "max_pulse_min", label: "zs.maxPulse", step: "1" },
  { key: "emitter_count", label: "zs.emitters", step: "1" },
  { key: "emitter_flow_lph", label: "zs.emitterFlow", step: "0.1" },
  { key: "application_efficiency", label: "zs.efficiency", step: "1" },
  { key: "pressure_min_bar", label: "zs.pmin", step: "0.1" },
  { key: "pressure_max_bar", label: "zs.pmax", step: "0.1" },
  { key: "max_daily_volume_l", label: "zs.maxDaily", step: "100" },
];

function toForm(z: Zone): Record<string, string> {
  const f: Record<string, string> = {
    crop_profile_id: z.crop_profile_id != null ? String(z.crop_profile_id) : "",
    planting_date: z.planting_date ?? "",
    soil_type: z.soil_type ?? "",
  };
  for (const { key } of NUM_FIELDS) {
    const v = z[key];
    f[key] = v == null ? "" : String(PCT.has(key) ? +(Number(v) * 100).toFixed(2) : v);
  }
  return f;
}

export function ZoneSettings({ zone, editable, onSaved, run }: {
  zone: Zone;
  editable: boolean;
  onSaved: () => void;
  run: (fn: () => Promise<unknown>, ok: string) => Promise<void>;
}) {
  const { t, tc } = useI18n();
  const [form, setForm] = useState<Record<string, string>>(() => toForm(zone));
  const [profiles, setProfiles] = useState<CropProfile[]>([]);
  useEffect(() => setForm(toForm(zone)), [zone]);
  useEffect(() => { api.cropProfiles().then(setProfiles).catch(() => setProfiles([])); }, []);

  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const save = (e: FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {
      crop_profile_id: form.crop_profile_id ? Number(form.crop_profile_id) : null,
      planting_date: form.planting_date || null,
      soil_type: form.soil_type,
    };
    for (const { key } of NUM_FIELDS) {
      if (form[key] === "") {
        if (key === "max_daily_volume_l") body[key] = null;
        continue;
      }
      const n = Number(form[key]);
      body[key] = PCT.has(key) ? n / 100 : n;
    }
    run(async () => { await api.updateZone(zone.id, body as Partial<Zone>); onSaved(); }, t("zs.saved"));
  };

  return (
    <form className="card" onSubmit={save}>
      <div className="card-head"><h2>{t("zs.title")}</h2></div>
      {!editable && <p className="muted small">{t("common.readOnly")}</p>}
      <fieldset disabled={!editable} className="form-grid">
        <Field label={t("zs.crop")}>
          <select value={form.crop_profile_id} onChange={(e) => set("crop_profile_id", e.target.value)}>
            <option value="">{t("zs.noCrop")}</option>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>{tc("crop", p.crop)}{p.variety !== "generic" ? ` · ${p.variety}` : ""}</option>
            ))}
          </select>
        </Field>
        <Field label={t("zs.planting")}>
          <input type="date" value={form.planting_date} onChange={(e) => set("planting_date", e.target.value)} />
        </Field>
        <Field label={t("zs.soilType")}>
          <input value={form.soil_type} onChange={(e) => set("soil_type", e.target.value)} />
        </Field>
        {NUM_FIELDS.map((f) => (
          <Field key={f.key} label={t(f.label)}>
            <input type="number" step={f.step} min={0} value={form[f.key]} onChange={(e) => set(f.key, e.target.value)} dir="ltr" />
          </Field>
        ))}
      </fieldset>
      {editable && <div className="row" style={{ marginTop: 12 }}><button className="primary" type="submit">{t("common.save")}</button></div>}
    </form>
  );
}

export function Schedules({ zoneId, editable, run }: {
  zoneId: number;
  editable: boolean;
  run: (fn: () => Promise<unknown>, ok: string) => Promise<void>;
}) {
  const { t } = useI18n();
  const list = usePolling<Schedule[]>(() => api.schedules(zoneId), 60000, [zoneId]);
  const [start, setStart] = useState("08:00");
  const [minutes, setMinutes] = useState("20");
  const [days, setDays] = useState<number[]>([0, 1, 2, 3, 4, 5, 6]);

  const toggleDay = (d: number) => setDays((ds) => (ds.includes(d) ? ds.filter((x) => x !== d) : [...ds, d].sort()));
  const dayNames = (s: string) => s.split(",").map((d) => t(`day.${d}` as Key)).join(" ");

  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!days.length || !Number(minutes)) return;
    run(async () => {
      await api.createSchedule(zoneId, { start_time: start, duration_min: Number(minutes), weekdays: days.join(","), enabled: true });
      list.reload();
    }, t("common.saved"));
  };

  return (
    <div className="card">
      <div className="card-head">
        <div><h2>{t("zs.schedules")}</h2><div className="muted small">{t("zs.schedulesHelp")}</div></div>
      </div>
      {list.data?.length ? (
        <table>
          <thead><tr><th>{t("zs.start")}</th><th className="r">{t("zone.duration")}</th><th>{t("zs.days")}</th><th>{t("zs.lastRun")}</th><th /></tr></thead>
          <tbody>
            {list.data.map((s) => (
              <tr key={s.id}>
                <td dir="ltr" style={{ textAlign: "start" }}>{s.start_time}</td>
                <td className="r">{s.duration_min} {t("common.min")}</td>
                <td>{dayNames(s.weekdays)}</td>
                <td>{s.last_run_on ?? "—"}</td>
                <td className="r">
                  {editable && (
                    <button className="ghost small" onClick={() => run(async () => { await api.deleteSchedule(s.id); list.reload(); }, t("common.saved"))}>
                      {t("common.delete")}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <div className="muted small">{t("zs.noSchedules")}</div>}
      {editable && (
        <form className="row" style={{ marginTop: 12, flexWrap: "wrap" }} onSubmit={add}>
          <input type="time" value={start} onChange={(e) => setStart(e.target.value)} aria-label={t("zs.start")} dir="ltr" />
          <input type="number" min={1} max={180} value={minutes} onChange={(e) => setMinutes(e.target.value)} style={{ width: 80 }}
            aria-label={t("zone.duration")} dir="ltr" />
          <span className="small muted">{t("common.min")}</span>
          <span className="segmented" role="group" aria-label={t("zs.days")}>
            {[0, 1, 2, 3, 4, 5, 6].map((d) => (
              <button type="button" key={d} className={days.includes(d) ? "on" : ""} onClick={() => toggleDay(d)}>
                {t(`day.${d}` as Key)}
              </button>
            ))}
          </span>
          <button type="submit">{t("zs.addSchedule")}</button>
        </form>
      )}
    </div>
  );
}
