import { useState, type FormEvent } from "react";
import { api, canWrite, type DataQuality } from "../api";
import { useAuth } from "../auth";
import { Field, Status, Tile } from "../components/ui";
import { ago, dateTime, fmt, usePolling } from "../format";
import { useI18n } from "../i18n";

type Row = DataQuality["sensors"][number];

function CalibrationForm({ row, onDone }: { row: Row; onDone: (msg: string) => void }) {
  const { t, tc } = useI18n();
  const [method, setMethod] = useState<"offset" | "linear" | "two_point" | "reset">("offset");
  const [gain, setGain] = useState("1");
  const [offset, setOffset] = useState("0");
  const [r1, setR1] = useState("");
  const [v1, setV1] = useState("");
  const [r2, setR2] = useState("");
  const [v2, setV2] = useState("");
  const [notes, setNotes] = useState("");
  const history = usePolling(() => api.calibrations(row.sensor_id), 60000, [row.sensor_id]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api.calibrate(row.sensor_id, {
        method,
        gain: method === "linear" ? Number(gain) : undefined,
        offset: method === "offset" || method === "linear" ? Number(offset) : undefined,
        points: method === "two_point" ? [{ raw: Number(r1), reference: Number(v1) }, { raw: Number(r2), reference: Number(v2) }] : undefined,
        notes: notes || undefined,
      });
      history.reload();
      onDone(t("dev.calSaved"));
    } catch (err) {
      onDone(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="card" style={{ marginTop: 8 }}>
      <div className="card-head"><h3>{t("dev.calTitle", { sensor: row.sensor })}</h3><span className="muted small">{tc("metric", row.metric)}</span></div>
      <p className="muted small">{t("dev.calHelp")}</p>
      <form onSubmit={submit} className="row" style={{ alignItems: "end", flexWrap: "wrap" }}>
        <Field label={t("dev.calMethod")}>
          <select value={method} onChange={(e) => setMethod(e.target.value as typeof method)}>
            <option value="offset">{t("dev.cal.offset")}</option>
            <option value="linear">{t("dev.cal.linear")}</option>
            <option value="two_point">{t("dev.cal.two_point")}</option>
            <option value="reset">{t("dev.cal.reset")}</option>
          </select>
        </Field>
        {method === "linear" && <Field label={t("dev.gain")}><input type="number" step="any" value={gain} onChange={(e) => setGain(e.target.value)} style={{ width: 90 }} /></Field>}
        {(method === "offset" || method === "linear") && (
          <Field label={t("dev.offset")}><input type="number" step="any" value={offset} onChange={(e) => setOffset(e.target.value)} style={{ width: 90 }} /></Field>
        )}
        {method === "two_point" && (
          <>
            <Field label={t("dev.raw1")}><input type="number" step="any" required value={r1} onChange={(e) => setR1(e.target.value)} style={{ width: 80 }} /></Field>
            <Field label={t("dev.ref1")}><input type="number" step="any" required value={v1} onChange={(e) => setV1(e.target.value)} style={{ width: 80 }} /></Field>
            <Field label={t("dev.raw2")}><input type="number" step="any" required value={r2} onChange={(e) => setR2(e.target.value)} style={{ width: 80 }} /></Field>
            <Field label={t("dev.ref2")}><input type="number" step="any" required value={v2} onChange={(e) => setV2(e.target.value)} style={{ width: 80 }} /></Field>
          </>
        )}
        <Field label={t("dev.calNotes")}><input value={notes} onChange={(e) => setNotes(e.target.value)} style={{ width: 200 }} /></Field>
        <button className="primary" type="submit">{t("common.save")}</button>
      </form>
      {history.data && history.data.length > 0 && (
        <table className="subtable" style={{ marginTop: 10 }}>
          <thead><tr><th>{t("dev.calDate")}</th><th>{t("dev.calMethod")}</th><th className="r">{t("dev.gain")}</th><th className="r">{t("dev.offset")}</th><th>{t("dev.calBy")}</th></tr></thead>
          <tbody>
            {history.data.map((c) => (
              <tr key={c.id}><td>{dateTime(c.created_at)}</td><td>{t(`dev.cal.${c.method}` as "dev.cal.offset")}</td>
                <td className="r">{fmt(c.gain, 4)}</td><td className="r">{fmt(c.offset, 3)}</td><td className="small">{c.created_by ?? "—"}{c.notes ? ` · ${c.notes}` : ""}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export default function Devices() {
  const { t, tc } = useI18n();
  const { me } = useAuth();
  const [farmId, setFarmId] = useState<number | null>(me?.farms[0]?.id ?? null);
  const [hours, setHours] = useState(24);
  const [open, setOpen] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const farm = me?.farms.find((f) => f.id === farmId) ?? null;
  const devices = usePolling(() => (farmId ? api.devices(farmId) : Promise.resolve([])), 20000, [farmId]);
  const dq = usePolling(() => (farmId ? api.dataQuality(farmId, hours) : Promise.resolve(null)), 60000, [farmId, hours]);
  if (!me) return null;
  if (!farm) return <div className="empty">{t("set.noFarm")}</div>;
  const editable = canWrite(farm.role);
  const devs = devices.data ?? [];
  const online = devs.filter((d) => d.online).length;
  const notify = (m: string) => {
    setToast(m);
    dq.reload();
    window.setTimeout(() => setToast(null), 4000);
  };

  return (
    <>
      <div className="page-head">
        <div><h1>{t("dev.title")}</h1><div className="muted" style={{ marginTop: 4 }}>{t("dev.subtitle")}</div></div>
        {me.farms.length > 1 && (
          <label className="row small muted">{t("set.farm")}
            <select value={farmId ?? ""} onChange={(e) => setFarmId(Number(e.target.value))}>
              {me.farms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </label>
        )}
      </div>

      <div className="grid grid-3">
        <Tile label={t("dev.controllers")} value={`${online} / ${devs.length}`} sub={t("dev.onlineSub")} />
        <Tile label={t("dev.completeness")} value={fmt(dq.data?.overall_completeness_pct, 0, " %")} sub={t("dev.completenessSub", { n: hours })} />
        <Tile label={t("dev.rejectedUnknown")} value={dq.data?.rejected_unknown_sensor ?? "—"} sub={t("dev.rejectedUnknownSub")} />
      </div>

      <div className="section-title"><h2>{t("dev.controllers")}</h2></div>
      <div className="card" style={{ overflowX: "auto" }}>
        {devs.length === 0 ? <div className="empty">{t("dev.none")}</div> : (
          <table>
            <thead>
              <tr><th>{t("dev.device")}</th><th>{t("dev.state")}</th><th>{t("dev.lastSeen")}</th><th>{t("dev.firmware")}</th>
                <th className="r">{t("dev.signal")}</th><th className="r">{t("dev.supply")}</th><th className="r">{t("dev.buffered")}</th>
                <th className="r">{t("dev.io")}</th><th className="r">{t("dev.period")}</th></tr>
            </thead>
            <tbody>
              {devs.map((d) => (
                <tr key={d.id}>
                  <td><b dir="ltr">{d.device_id}</b>{d.name && d.name !== d.device_id && <div className="muted small">{d.name}</div>}</td>
                  <td>{d.online ? <Status tone="good">{t("dev.online")}</Status> : <Status tone="warning">{t("dev.offline")}</Status>}</td>
                  <td className="small">{ago(d.last_seen_at)}</td>
                  <td className="small" dir="ltr">{d.firmware_version ?? "—"}</td>
                  <td className="r">{fmt(d.rssi_dbm, 0, " dBm")}</td>
                  <td className="r">{fmt(d.supply_v, 1, " V")}</td>
                  <td className="r">{d.buffered ?? "—"}</td>
                  <td className="r">{t("dev.ioCount", { s: d.sensors, a: d.actuators })}</td>
                  <td className="r">{fmt(d.sample_period_s, 0, " s")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="estimate-note">{t("dev.heartbeatHelp")}</p>
      </div>

      <div className="section-title">
        <h2>{t("dev.quality")}</h2>
        <div className="segmented" role="group" aria-label={t("w.period")}>
          {[6, 24, 72].map((h) => <button key={h} className={hours === h ? "on" : ""} onClick={() => setHours(h)}>{h} h</button>)}
        </div>
      </div>
      <div className="card" style={{ overflowX: "auto" }}>
        <table>
          <thead>
            <tr><th>{t("dev.sensor")}</th><th>{t("dev.metric")}</th><th className="r">{t("dev.received")}</th><th className="r">{t("dev.completeness")}</th>
              <th className="r">{t("dev.largestGap")}</th><th className="r">{t("dev.rejected")}</th><th>{t("dev.calibration")}</th></tr>
          </thead>
          <tbody>
            {(dq.data?.sensors ?? []).map((r) => (
              <tr key={r.sensor_id}>
                <td dir="ltr">{r.sensor}</td>
                <td>{tc("metric", r.metric)}</td>
                <td className="r">{r.received} / {r.expected}</td>
                <td className="r">
                  {r.completeness_pct != null && r.completeness_pct < 80
                    ? <Status tone="warning">{fmt(r.completeness_pct, 0, " %")}</Status> : fmt(r.completeness_pct, 0, " %")}
                </td>
                <td className="r">{fmt(r.largest_gap_min, 0, " min")}</td>
                <td className="r">{r.rejected || "—"}</td>
                <td>
                  {r.calibrated ? <span className="chip">{t("dev.calibrated")}</span> : <span className="muted small">{t("dev.factory")}</span>}
                  {editable && (
                    <button className="ghost small" style={{ marginInlineStart: 6 }} onClick={() => setOpen(open === r.sensor_id ? null : r.sensor_id)}>
                      {t("dev.calibrate")}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {open != null && dq.data && (() => {
          const row = dq.data.sensors.find((s) => s.sensor_id === open);
          return row ? <CalibrationForm row={row} onDone={notify} /> : null;
        })()}
        <p className="estimate-note">{t("dev.qualityHelp")}</p>
      </div>
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
