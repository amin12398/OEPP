// Accès au téléphone : réglages, code secret, position, SMS, galerie.

import * as Crypto from 'expo-crypto';
import * as Location from 'expo-location';
import { Album, Asset, requestPermissionsAsync as requestMediaPermissions } from 'expo-media-library';
import * as SecureStore from 'expo-secure-store';
import * as SMS from 'expo-sms';
import { DEFAULT_SETTINGS, Position, Settings, isValidPin } from './lib';

const SETTINGS_KEY = 'sos_settings';
const PIN_KEY = 'sos_pin';
const ALBUM = 'SOS Live';

// ---------------------------------------------------------------- Réglages

export async function loadSettings(): Promise<Settings> {
  try {
    const raw = await SecureStore.getItemAsync(SETTINGS_KEY);
    return raw ? { ...DEFAULT_SETTINGS, ...JSON.parse(raw) } : DEFAULT_SETTINGS;
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export async function saveSettings(settings: Settings): Promise<void> {
  await SecureStore.setItemAsync(SETTINGS_KEY, JSON.stringify(settings));
}

// ---------------------------------------------------------------- Code secret
// Stocké haché (SHA-256 salé) dans le stockage sécurisé du téléphone, jamais en clair.

function toHex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

async function hashPin(pin: string, salt: string): Promise<string> {
  return Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, `${salt}:${pin}`);
}

export async function hasPin(): Promise<boolean> {
  return (await SecureStore.getItemAsync(PIN_KEY)) != null;
}

export async function setPin(pin: string): Promise<void> {
  if (!isValidPin(pin)) throw new Error('Le code doit contenir 4 à 8 chiffres');
  const salt = toHex(Crypto.getRandomBytes(16));
  await SecureStore.setItemAsync(PIN_KEY, JSON.stringify({ salt, hash: await hashPin(pin, salt) }));
}

export async function checkPin(pin: string): Promise<boolean> {
  const raw = await SecureStore.getItemAsync(PIN_KEY);
  if (!raw) return false;
  const { salt, hash } = JSON.parse(raw) as { salt: string; hash: string };
  return (await hashPin(pin, salt)) === hash;
}

// ---------------------------------------------------------------- Position

function toPosition(loc: Location.LocationObject): Position {
  return {
    latitude: loc.coords.latitude,
    longitude: loc.coords.longitude,
    accuracyMeters: loc.coords.accuracy ?? null,
    timeMillis: loc.timestamp,
  };
}

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T | null> {
  return Promise.race([promise, new Promise<null>((resolve) => setTimeout(() => resolve(null), ms))]);
}

/**
 * Position la plus rapide possible : la dernière connue si elle a moins de 2 minutes,
 * sinon une position fraîche (au plus `timeoutMs`), sinon la dernière connue même ancienne.
 */
export async function getPosition(timeoutMs: number): Promise<Position | null> {
  try {
    const perm = await Location.getForegroundPermissionsAsync();
    if (!perm.granted) return null;
    const recent = await Location.getLastKnownPositionAsync({ maxAge: 120_000 }).catch(() => null);
    if (recent) return toPosition(recent);
    const fresh = await withTimeout(
      Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High }).catch(() => null),
      timeoutMs,
    );
    if (fresh) return toPosition(fresh);
    const old = await Location.getLastKnownPositionAsync().catch(() => null);
    return old ? toPosition(old) : null;
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------- SMS

/**
 * Ouvre l'appli Messages avec les destinataires et le texte déjà remplis.
 * Limite d'Expo Go : c'est à vous d'appuyer sur « Envoyer ».
 */
export async function openSms(numbers: string[], text: string): Promise<boolean> {
  try {
    if (!(await SMS.isAvailableAsync())) return false;
    await SMS.sendSMSAsync(numbers, text);
    return true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------- Permissions

export async function requestAllPermissions(): Promise<void> {
  await Location.requestForegroundPermissionsAsync().catch(() => null);
  await requestMediaPermissions(true).catch(() => null);
}

// ---------------------------------------------------------------- Galerie

/** Copie une vidéo enregistrée dans la galerie, album « SOS Live ». */
export async function saveVideo(uri: string): Promise<void> {
  const asset = await Asset.create(uri);
  try {
    const album = await Album.get(ALBUM);
    if (album) await album.add(asset);
    else await Album.create(ALBUM, [asset], false);
  } catch {
    // La vidéo est déjà dans la galerie ; seul le rangement dans l'album a échoué.
  }
}
