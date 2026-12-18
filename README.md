# SOS Live

> 🌱 **Autre projet de ce dépôt :** la plateforme d'irrigation intelligente pour serres
> (IoT, recommandations FAO-56, détection de fuites, tableau de bord) est dans
> [`smart-irrigation/`](smart-irrigation/README.md).

Application Android de sécurité personnelle. **Un seul appui** :

1. **filme avec le son** et enregistre la vidéo sur le téléphone (galerie, dossier `Films/SOS Live`) ;
2. **envoie un SMS avec votre position** (lien Google Maps) à vos proches, puis la renvoie
   régulièrement (toutes les 5 minutes par défaut) ;
3. **envoie la vidéo en direct sur X**, si vous l'avez configuré et si X l'autorise (voir plus bas).

L'alerte continue écran éteint et appli fermée. **Seul votre code secret l'arrête.** Vos proches
reçoivent alors un dernier SMS indiquant que l'alerte est terminée.

> 📱 **Vous utilisez Expo Go ?** Une version simplifiée qui s'y ouvre est dans le dossier
> [`sos-live-expo/`](sos-live-expo/README.md). Elle ne peut pas envoyer les SMS toute seule,
> filmer appli fermée, ni faire le direct sur X : ces limites viennent d'Expo Go.

> ⚠️ **Première version (0.1.0), pas encore testée sur un vrai téléphone.** Elle compile et
> ses tests automatiques passent, mais la caméra, les SMS, le GPS et le direct n'ont pas encore
> été essayés sur un appareil. **Ne comptez pas dessus en situation réelle** avant d'avoir fait
> les essais décrits dans « Tester l'application ». En cas de danger, appelez le **112**.

## Déclencher l'alerte

- le gros bouton **SOS** de l'appli ;
- le **widget SOS** à poser sur l'écran d'accueil (appui long sur l'écran d'accueil → Widgets → SOS Live) ;
- la **tuile SOS Live** des réglages rapides (déroulez le volet de notifications → crayon → faites glisser la tuile).

Téléphone verrouillé : Android demande de le déverrouiller avant de lancer la tuile.

## Ce qui se passe pendant l'alerte

| Étape | Détail |
|---|---|
| Vibration courte | confirme discrètement que l'alerte est partie |
| Vidéo + son | caméra arrière par défaut (avant au choix), 720p portrait, découpée en **fichiers d'une minute** : si le téléphone est cassé ou éteint de force, seule la dernière minute est perdue |
| SMS d'alerte | envoyé dès qu'une position est connue (20 s d'attente au plus pour le GPS ; à défaut, dernière position connue ou « position indisponible ») |
| SMS de position | toutes les N minutes (réglable, 0 = jamais) |
| Direct | envoyé au serveur RTMP(S) configuré ; reconnexion automatique toutes les 5 s si le réseau coupe. Si le direct échoue, l'enregistrement sur le téléphone continue |
| Notification | discrète (sans son), obligatoire sous Android pour une appli qui filme en arrière-plan |

Pour arrêter : ouvrez l'appli (ou touchez la notification), tapez votre code secret, « Arrêter l'alerte ».
Un mauvais code n'arrête rien.

Exemple de SMS reçu :

```
ALERTE SOS - Amina a déclenché une alerte et pourrait avoir besoin d'aide. Position à 21:42
(précision ~12 m) : https://maps.google.com/?q=48.856600,2.352200 Vidéo en direct (si disponible) :
https://x.com/amina Si vous ne pouvez pas le/la joindre, appelez le 112.
```

Les SMS n'utilisent que l'alphabet GSM (pas d'emoji, pas de « ê » ni « ç ») pour tenir
dans le moins de SMS possible et passer sur tous les téléphones.

## Direct sur X : ce qui est possible

X ne propose pas d'API publique permettant à une appli de **démarrer** un direct toute seule.
Ce que fait SOS Live : envoyer la vidéo en continu à une **source RTMP** que vous créez une fois
pour toutes dans X.

1. Sur ordinateur, ouvrez [x.com/i/live-studio](https://x.com/i/live-studio) (Live Studio, qui remplace
   Media Studio Producer).
2. Créez une source RTMP. X affiche une **adresse de serveur** (`rtmps://…`) et une **clé de stream**.
3. Dans SOS Live → Réglages → « Direct sur X », collez l'adresse et la clé, et mettez le lien de
   votre profil (`https://x.com/votrepseudo`) pour qu'il figure dans le SMS.

**Limite importante** : d'après la documentation des outils de diffusion tiers, envoyer le flux ne
suffit pas toujours ; il peut falloir cliquer sur « Passer en direct » dans Live Studio pour que la
diffusion devienne publique. Dans ce cas la vidéo arrive bien chez X mais n'est pas publiée
automatiquement. C'est ce que veut dire « si X l'autorise ». À vérifier avec votre compte lors d'un essai.

Gardez la clé de stream secrète : X n'authentifie pas autrement les flux RTMP, toute personne qui
la connaît peut diffuser sur votre source.

L'adresse étant un simple serveur RTMP(S), d'autres plateformes (YouTube, Twitch…) fonctionnent
aussi avec leur adresse et leur clé.

## Installer

Il faut Android 8.0 ou plus récent.

### Compiler l'APK

Prérequis : JDK 17 ou plus récent et le SDK Android (plateforme 36). Avec Android Studio, ouvrez
simplement le dossier. En ligne de commande :

```bash
./gradlew assembleDebug
```

L'APK est alors dans `app/build/outputs/apk/debug/app-debug.apk`. Copiez-le sur le téléphone et
ouvrez-le (autorisez l'installation d'applications inconnues quand Android le demande), ou avec
le téléphone branché en USB (débogage USB activé) :

```bash
adb install app/build/outputs/apk/debug/app-debug.apk
```

### Premier lancement

1. Accordez les autorisations demandées : caméra, micro, position, SMS, notifications.
2. Réglages : votre prénom, au moins un proche, un code secret de 4 à 8 chiffres.
3. « Enregistrer et envoyer un SMS de test » pour vérifier que vos proches reçoivent bien les SMS.
4. **Désactivez l'optimisation de batterie** pour SOS Live (Paramètres Android → Applications →
   SOS Live → Batterie → « Non restreinte »). Sur certains téléphones (Xiaomi, Huawei, Oppo,
   Samsung…), c'est indispensable pour que l'alerte ne soit pas coupée écran éteint.

## Tester l'application

À faire sur un vrai téléphone avant de s'y fier, en prévenant d'abord vos proches que c'est un essai :

- [ ] l'alerte démarre avec le bouton, le widget et la tuile ;
- [ ] le SMS arrive avec une position juste (essayer dehors et à l'intérieur) ;
- [ ] la vidéo continue écran éteint, téléphone dans la poche, pendant au moins 10 minutes ;
- [ ] les fichiers apparaissent dans la galerie (`Films/SOS Live`), se lisent, et ont le son ;
- [ ] la vidéo est à l'endroit (portrait) avec la caméra arrière et la caméra avant ;
- [ ] un mauvais code n'arrête pas l'alerte, le bon code l'arrête et envoie le SMS de fin ;
- [ ] le direct arrive dans X Live Studio, et s'il est publié automatiquement ou non ;
- [ ] en passant de Wi-Fi à 4G (ou en coupant le réseau), le direct se reconnecte ;
- [ ] la batterie tient : noter la consommation sur 30 minutes.

Tests automatiques (logique des SMS et du code secret) :

```bash
./gradlew testDebugUnitTest
```

## Limites connues de cette version

- **Pas testée sur un vrai téléphone** (voir plus haut).
- Si quelqu'un force l'arrêt de l'appli dans les paramètres Android ou éteint le téléphone,
  l'alerte s'arrête : aucune appli ne peut l'empêcher. Les SMS déjà partis et les fichiers vidéo
  déjà fermés restent.
- Le direct dépend de X (voir « Direct sur X »).
- Une seule caméra à la fois.
- Téléphone verrouillé : il faut le déverrouiller pour utiliser le widget ou la tuile.
- Le code secret est stocké haché (SHA-256 salé), jamais en clair. La clé de stream, elle, est
  stockée en clair dans les données privées de l'appli.
- L'envoi de SMS en arrière-plan est une autorisation que Google Play réserve à certaines applis :
  pour une publication sur le Play Store, il faudra une démarche spécifique. L'installation directe
  de l'APK n'est pas concernée.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `AlertService.kt` | service de premier plan qui mène l'alerte (vidéo, SMS, position, arrêt par code) |
| `CameraStreamer.kt` | caméra + micro → encodeur unique → enregistrement local et direct RTMP ([RootEncoder](https://github.com/pedroSG94/RootEncoder)) |
| `SegmentingRecordController.kt` | découpe l'enregistrement en fichiers d'une minute sans couper la caméra ni le direct |
| `VideoStorage.kt` | création des fichiers dans la galerie (`Films/SOS Live`) |
| `LocationProvider.kt` | position GPS / réseau, sans les services Google |
| `SmsSender.kt`, `SmsMessages.kt` | envoi et texte des SMS |
| `Settings.kt` | réglages, code secret haché |
| `MainActivity.kt` | écrans : accueil, réglages, alerte en cours |
| `TriggerActivity.kt`, `SosWidgetProvider.kt`, `SosTileService.kt` | déclenchement depuis le widget et la tuile |
