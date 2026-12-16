# SOS Live – version Expo Go

Version de SOS Live qui s'ouvre dans l'appli **Expo Go** (Android et iPhone), sans installer d'APK.

> ⚠️ **Première version, pas encore testée sur un vrai téléphone.** Le code est vérifié
> (TypeScript sans erreur, 9 tests automatiques, l'appli se construit), mais la caméra, les SMS
> et le GPS n'ont pas encore été essayés. En cas de danger, appelez le **112**.

## Ce que fait cette version

Un appui sur **SOS** :

1. **filme avec le son**, en fichiers d'une minute copiés dans la galerie (album « SOS Live ») ;
2. **ouvre l'appli Messages** avec vos proches et votre position (lien Google Maps) déjà remplis :
   **appuyez sur « Envoyer »** ;
3. la vidéo reprend dès que vous revenez dans SOS Live.

Pendant l'alerte : « Renvoyer ma position par SMS », « Écran noir (discret) » (appui long pour
rallumer), et le **code secret** pour arrêter. Le bouton retour d'Android ne quitte pas l'alerte.
Une fois l'alerte arrêtée, un bouton prépare le SMS « tout va bien » pour vos proches.

## Différences avec la version Android complète (dossier `app/`)

Expo Go n'autorise que ses propres modules. Trois fonctions de la version complète sont donc impossibles ici :

| Fonction | Version Android complète | Version Expo Go |
|---|---|---|
| SMS | envoyé automatiquement | Messages s'ouvre, **vous devez appuyer sur Envoyer** |
| Vidéo écran éteint / appli fermée | oui | **non** : l'appli doit rester ouverte (l'écran reste allumé, « Écran noir » le masque) |
| Direct sur X | oui (si X l'autorise) | **non** |
| Position renvoyée automatiquement | toutes les N minutes | bouton « Renvoyer ma position » |
| Widget / tuile de déclenchement | oui | non (ouvrir l'appli dans Expo Go) |

Pour une vraie protection, la version Android complète reste préférable. Cette version sert à
essayer l'appli rapidement.

## Lancer l'appli dans Expo Go

Il faut un ordinateur avec [Node.js](https://nodejs.org) (version 22 ou plus) et l'appli
**Expo Go** sur le téléphone (Play Store ou App Store).

```bash
cd sos-live-expo
```

```bash
npm install
```

```bash
npx expo start
```

Un QR code s'affiche dans le terminal :

- **Android** : ouvrez Expo Go → « Scan QR code » ;
- **iPhone** : scannez avec l'appareil photo.

Le téléphone et l'ordinateur doivent être sur le même Wi-Fi. Sinon, lancez
`npx expo start --tunnel`.

Au premier lancement : acceptez caméra, micro, position et photos/vidéos, puis remplissez les
réglages (prénom, proches, code secret). Faites « Enregistrer et envoyer un SMS de test ».

## À tester sur le téléphone

- [ ] l'appli Messages s'ouvre avec les bons numéros et une position juste ;
- [ ] après l'envoi du SMS, la vidéo reprend en revenant dans SOS Live ;
- [ ] les fichiers apparaissent dans la galerie (album « SOS Live ») et ont le son ;
- [ ] « Écran noir » n'arrête pas l'enregistrement ;
- [ ] un mauvais code n'arrête rien, le bon code arrête l'alerte.

## Développement

```bash
npm test
```

```bash
npm run typecheck
```

| Fichier | Rôle |
|---|---|
| `App.tsx` | écrans : accueil, réglages, alerte en cours |
| `src/device.ts` | réglages et code secret (stockage sécurisé), position, SMS, galerie |
| `src/lib.ts` | textes des SMS et règles de validation (testés dans `src/lib.test.ts`) |
