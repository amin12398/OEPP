import { useCallback, useEffect, useRef, useState } from "react";

// Moroccan locales: Latin digits, decimal comma in French and Arabic.
const LOCALES: Record<string, string> = { fr: "fr-MA", ar: "ar-MA", en: "en-GB" };
let locale = "fr-MA";
let lang = "fr";

/** Called by the i18n provider whenever the language changes. */
export function setFormatLocale(l: string) {
  lang = l;
  locale = LOCALES[l] ?? "fr-MA";
}

const num = (v: number, digits: number) =>
  v.toLocaleString(locale, { maximumFractionDigits: digits, minimumFractionDigits: digits, numberingSystem: "latn" } as Intl.NumberFormatOptions);

export const fmt = (v: number | null | undefined, digits = 1, unit = "") =>
  v === null || v === undefined ? "—" : `${num(v, digits)}${unit}`;

const UNITS: Record<string, { l: string; m3: string }> = {
  fr: { l: "L", m3: "m³" },
  en: { l: "L", m3: "m³" },
  ar: { l: "لتر", m3: "م³" },
};

export const litres = (v: number | null | undefined) => {
  if (v === null || v === undefined) return "—";
  const u = UNITS[lang] ?? UNITS.fr;
  return v >= 10000 ? `${num(v / 1000, 1)} ${u.m3}` : `${num(Math.round(v), 0)} ${u.l}`;
};

export const time = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit", numberingSystem: "latn" } as Intl.DateTimeFormatOptions) : "—";

export const dateTime = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString(locale, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", numberingSystem: "latn" } as Intl.DateTimeFormatOptions)
    : "—";

export const shortDate = (d: string | number) =>
  new Date(d).toLocaleDateString(locale, { day: "2-digit", month: "short", numberingSystem: "latn" } as Intl.DateTimeFormatOptions);

const AGO: Record<string, [string, string, string, string]> = {
  en: ["just now", "{n} min ago", "{n} h ago", "{n} d ago"],
  fr: ["à l’instant", "il y a {n} min", "il y a {n} h", "il y a {n} j"],
  ar: ["الآن", "منذ {n} دقيقة", "منذ {n} ساعة", "منذ {n} يوم"],
};

export const ago = (iso: string | null | undefined) => {
  if (!iso) return "—";
  const [now, min, h, d] = AGO[lang] ?? AGO.fr;
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (m < 1) return now;
  if (m < 60) return min.replace("{n}", String(m));
  if (m < 48 * 60) return h.replace("{n}", String(Math.round(m / 60)));
  return d.replace("{n}", String(Math.round(m / 1440)));
};

export const METRIC_META: Record<string, { unit: string; digits: number }> = {
  soil_moisture: { unit: "%", digits: 1 },
  soil_temperature: { unit: "°C", digits: 1 },
  air_temperature: { unit: "°C", digits: 1 },
  air_humidity: { unit: "%", digits: 0 },
  ec: { unit: " dS/m", digits: 2 },
  ph: { unit: "", digits: 2 },
  water_flow: { unit: " L/min", digits: 1 },
  water_pressure: { unit: " bar", digits: 2 },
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
