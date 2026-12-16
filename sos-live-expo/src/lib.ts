// Logique pure (sans React Native) : testable avec `npm test`.

export type Position = {
  latitude: number;
  longitude: number;
  accuracyMeters: number | null;
  timeMillis: number;
};

export type Settings = {
  userName: string;
  contacts: string[];
  useFrontCamera: boolean;
};

export const DEFAULT_SETTINGS: Settings = {
  userName: '',
  contacts: [],
  useFrontCamera: false,
};

export function isValidPin(pin: string): boolean {
  return /^[0-9]{4,8}$/.test(pin);
}

/** Garde les chiffres, le + initial et supprime espaces, points, tirets. */
export function normalizePhone(raw: string): string {
  const trimmed = raw.trim();
  const plus = trimmed.startsWith('+') ? '+' : '';
  return plus + trimmed.replace(/[^0-9]/g, '');
}

export function isValidPhone(raw: string): boolean {
  const digits = normalizePhone(raw).replace('+', '');
  return digits.length >= 3 && digits.length <= 15;
}

export function missingSetup(settings: Settings, hasPin: boolean): string[] {
  const missing: string[] = [];
  if (!hasPin) missing.push('choisir un code secret');
  if (settings.contacts.length === 0) missing.push('ajouter au moins un proche');
  return missing;
}

export function mapsLink(p: Position): string {
  return `https://maps.google.com/?q=${p.latitude.toFixed(6)},${p.longitude.toFixed(6)}`;
}

function pad2(n: number): string {
  return n < 10 ? `0${n}` : `${n}`;
}

/**
 * Les SMS n'utilisent que l'alphabet GSM (é, è, à, ù oui ; ê, ç, emoji non) :
 * un seul caractère hors de cet alphabet fait passer le SMS en Unicode (70 caractères
 * au lieu de 160), donc plus de SMS et plus de risques d'échec.
 */
function describe(p: Position | null, now: number): string {
  if (!p) return "Position indisponible pour l'instant (pas de signal GPS).";
  const d = new Date(p.timeMillis);
  const time = `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  const acc = p.accuracyMeters != null ? ` (précision ~${Math.round(p.accuracyMeters)} m)` : '';
  const ageMin = Math.floor((now - p.timeMillis) / 60_000);
  const age = ageMin >= 2 ? `, relevée il y a ${ageMin} min` : '';
  return `Position à ${time}${acc}${age} : ${mapsLink(p)}`;
}

function who(name: string): string {
  return name.trim() || 'Votre proche';
}

export function alertMessage(name: string, p: Position | null, now = Date.now()): string {
  return (
    `ALERTE SOS - ${who(name)} a déclenché une alerte et pourrait avoir besoin d'aide. ` +
    `${describe(p, now)} Si vous ne pouvez pas le/la joindre, appelez le 112.`
  );
}

export function positionMessage(name: string, p: Position, now = Date.now()): string {
  return `SOS - ${who(name)} : alerte toujours en cours. ${describe(p, now)}`;
}

export function stopMessage(name: string): string {
  return `SOS - ${who(name)} a mis fin à l'alerte avec son code secret. Tout va bien.`;
}

export function testMessage(name: string): string {
  return `Test SOS Live : ${who(name)} vérifie que les alertes vous arrivent bien. Aucune action nécessaire.`;
}

export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${pad2(Math.floor(s / 60))}:${pad2(s % 60)}`;
}
