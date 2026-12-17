import { useCallback, useEffect, useRef, useState } from "react";

export const fmt = (v: number | null | undefined, digits = 1, unit = "") =>
  v === null || v === undefined ? "—" : `${v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits })}${unit}`;

export const litres = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : v >= 10000 ? `${(v / 1000).toFixed(1)} m³` : `${Math.round(v).toLocaleString("en-US")} L`;

export const time = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "—";

export const dateTime = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString([], { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })
    : "—";

export const ago = (iso: string | null | undefined) => {
  if (!iso) return "—";
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  if (m < 48 * 60) return `${Math.round(m / 60)} h ago`;
  return `${Math.round(m / 1440)} d ago`;
};

export const label = (s: string | null | undefined) => (s ? s.replace(/_/g, " ") : "—");

export const METRIC_META: Record<string, { label: string; unit: string; digits: number }> = {
  soil_moisture: { label: "Soil moisture", unit: "%", digits: 1 },
  soil_temperature: { label: "Soil temperature", unit: "°C", digits: 1 },
  air_temperature: { label: "Air temperature", unit: "°C", digits: 1 },
  air_humidity: { label: "Air humidity", unit: "%", digits: 0 },
  ec: { label: "Root-zone EC", unit: " dS/m", digits: 2 },
  water_flow: { label: "Water flow", unit: " L/min", digits: 1 },
  water_pressure: { label: "Line pressure", unit: " bar", digits: 2 },
};

/** Fetch data and refresh it periodically; `reload` forces an immediate refresh. */
export function usePolling<T>(fetcher: () => Promise<T>, intervalMs = 15000, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const reload = useCallback(async () => {
    try {
      setData(await fetcherRef.current());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    setData(null);
    reload();
    const id = window.setInterval(reload, intervalMs);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reload, intervalMs, ...deps]);

  return { data, error, reload };
}
