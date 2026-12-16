// Tests de la logique pure : `npm test` (Node 22.18+ lit le TypeScript directement).
import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  alertMessage,
  formatDuration,
  isValidPhone,
  isValidPin,
  mapsLink,
  missingSetup,
  normalizePhone,
  positionMessage,
  stopMessage,
  testMessage,
  type Position,
} from './lib.ts';

// Alphabet GSM 03.38 (base + extension) : tout autre caractère force l'Unicode.
const GSM =
  '@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !"#¤%&\'()*+,-./0123456789:;<=>?' +
  '¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà^{}\\[~]|€';

function assertGsm(text: string) {
  const bad = [...text].filter((c) => !GSM.includes(c)).join('');
  assert.equal(bad, '', `caractères hors alphabet GSM dans : ${text}`);
}

const now = 1_700_000_000_000;
const pos: Position = { latitude: 48.8566, longitude: 2.3522, accuracyMeters: 12.4, timeMillis: now };

test('code secret : 4 à 8 chiffres', () => {
  assert.ok(isValidPin('1234'));
  assert.ok(isValidPin('12345678'));
  assert.ok(!isValidPin('123'));
  assert.ok(!isValidPin('123456789'));
  assert.ok(!isValidPin('12a4'));
});

test('numéros de téléphone', () => {
  assert.equal(normalizePhone(' 06 12.34-56 78 '), '0612345678');
  assert.equal(normalizePhone('+33 6 12 34 56 78'), '+33612345678');
  assert.ok(isValidPhone('112'));
  assert.ok(!isValidPhone('ab'));
});

test('configuration manquante', () => {
  assert.deepEqual(missingSetup({ userName: '', contacts: [], useFrontCamera: false }, false), [
    'choisir un code secret',
    'ajouter au moins un proche',
  ]);
  assert.deepEqual(missingSetup({ userName: '', contacts: ['0612'], useFrontCamera: false }, true), []);
});

test('lien Google Maps', () => {
  assert.equal(mapsLink(pos), 'https://maps.google.com/?q=48.856600,2.352200');
});

test("SMS d'alerte complet", () => {
  const text = alertMessage('Amina', pos, now);
  assert.match(text, /Amina/);
  assert.match(text, /maps\.google\.com\/\?q=48\.856600,2\.352200/);
  assert.match(text, /~12 m/);
  assert.match(text, /112/);
  assertGsm(text);
});

test("SMS d'alerte sans position ni prénom", () => {
  const text = alertMessage('', null, now);
  assert.match(text, /Votre proche/);
  assert.match(text, /Position indisponible/);
  assertGsm(text);
});

test('position ancienne : son âge est indiqué', () => {
  assert.match(alertMessage('A', { ...pos, timeMillis: now - 10 * 60_000 }, now), /il y a 10 min/);
});

test("tous les SMS restent dans l'alphabet GSM", () => {
  assertGsm(positionMessage('Amina', pos, now));
  assertGsm(stopMessage('Amina'));
  assertGsm(testMessage('Amina'));
});

test('durée affichée', () => {
  assert.equal(formatDuration(0), '00:00');
  assert.equal(formatDuration(75), '01:15');
});
