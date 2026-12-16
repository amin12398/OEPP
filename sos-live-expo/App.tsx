import { CameraView, useCameraPermissions, useMicrophonePermissions } from 'expo-camera';
import { useKeepAwake } from 'expo-keep-awake';
import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  AppState,
  BackHandler,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  Vibration,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import {
  checkPin,
  getPosition,
  hasPin as loadHasPin,
  loadSettings,
  openSms,
  requestAllPermissions,
  saveSettings,
  saveVideo,
  setPin,
} from './src/device';
import {
  DEFAULT_SETTINGS,
  Position,
  Settings,
  alertMessage,
  formatDuration,
  isValidPhone,
  isValidPin,
  missingSetup,
  normalizePhone,
  positionMessage,
  stopMessage,
  testMessage,
} from './src/lib';

const RED = '#D32F2F';
const DARK_RED = '#7F0000';
/** Durée d'un fichier vidéo : si le téléphone est cassé, on ne perd que la dernière minute. */
const SEGMENT_SECONDS = 60;

type Screen = 'loading' | 'home' | 'settings' | 'alert';

export default function App() {
  const [screen, setScreen] = useState<Screen>('loading');
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [pinSet, setPinSet] = useState(false);

  const reload = useCallback(async () => {
    const [s, p] = await Promise.all([loadSettings(), loadHasPin()]);
    setSettings(s);
    setPinSet(p);
    return { s, p };
  }, []);

  useEffect(() => {
    reload().then(({ s, p }) => setScreen(missingSetup(s, p).length ? 'settings' : 'home'));
  }, [reload]);

  return (
    <SafeAreaProvider>
      <SafeAreaView style={[styles.fill, screen === 'alert' && { backgroundColor: '#000' }]}>
        <StatusBar style={screen === 'alert' ? 'light' : 'dark'} />
        {screen === 'loading' && <ActivityIndicator style={styles.fill} color={RED} />}
        {screen === 'home' && (
          <HomeScreen
            settings={settings}
            pinSet={pinSet}
            onAlert={() => setScreen('alert')}
            onSettings={() => setScreen('settings')}
          />
        )}
        {screen === 'settings' && (
          <SettingsScreen
            settings={settings}
            pinSet={pinSet}
            onDone={async () => {
              await reload();
              setScreen('home');
            }}
          />
        )}
        {screen === 'alert' && <AlertScreen settings={settings} onFinished={() => setScreen('home')} />}
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

// ---------------------------------------------------------------- Accueil

function HomeScreen(props: { settings: Settings; pinSet: boolean; onAlert: () => void; onSettings: () => void }) {
  const [cam, requestCam] = useCameraPermissions();
  const [mic, requestMic] = useMicrophonePermissions();
  const missing = missingSetup(props.settings, props.pinSet);
  const permissionsOk = !!cam?.granted && !!mic?.granted;

  const askPermissions = async () => {
    await requestCam();
    await requestMic();
    await requestAllPermissions();
  };

  useEffect(() => {
    if (cam && mic && (!cam.granted || !mic.granted)) askPermissions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam?.granted, mic?.granted]);

  return (
    <View style={[styles.fill, styles.center, { padding: 24 }]}>
      <Text style={styles.title}>SOS Live</Text>
      <Text style={styles.subtitle}>
        Un appui : vidéo avec le son, et SMS avec votre position prêt à envoyer à vos proches.
      </Text>

      {!permissionsOk && (
        <View style={styles.card}>
          <Text style={{ color: DARK_RED, marginBottom: 8 }}>Autorisez la caméra, le micro et la position.</Text>
          <Button title="Autoriser" onPress={askPermissions} />
        </View>
      )}

      <View style={[styles.fill, styles.center]}>
        <Pressable
          onPress={props.onAlert}
          disabled={missing.length > 0}
          style={({ pressed }) => [styles.sos, (pressed || missing.length > 0) && { opacity: 0.6 }]}
        >
          <Text style={styles.sosText}>SOS</Text>
        </Pressable>
        {missing.length > 0 && (
          <Text style={{ color: DARK_RED, marginTop: 12, textAlign: 'center' }}>
            Avant la première utilisation : {missing.join(', ')}.
          </Text>
        )}
      </View>

      <Text style={styles.small}>
        Version Expo Go : gardez l'appli ouverte pendant l'alerte (l'écran reste allumé, utilisez « Écran
        noir » pour être discret).
      </Text>
      <Button title="Réglages" onPress={props.onSettings} outline />
    </View>
  );
}

// ---------------------------------------------------------------- Alerte

function AlertScreen({ settings, onFinished }: { settings: Settings; onFinished: () => void }) {
  useKeepAwake(); // l'écran ne s'éteint pas : sinon Expo Go couperait la caméra
  const [cam, requestCam] = useCameraPermissions();
  const [mic, requestMic] = useMicrophonePermissions();
  const camRef = useRef<CameraView>(null);
  const active = useRef(true);
  const recording = useRef(false);
  const appActive = useRef(AppState.currentState === 'active');
  const saveQueue = useRef<Promise<void>>(Promise.resolve());

  const [startedAt] = useState(Date.now());
  const [now, setNow] = useState(Date.now());
  const [isRecording, setIsRecording] = useState(false);
  const [saved, setSaved] = useState(0);
  const [position, setPosition] = useState<Position | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [darkScreen, setDarkScreen] = useState(false);
  const [pin, setPinInput] = useState('');
  const [error, setError] = useState('');
  const [stopped, setStopped] = useState(false);
  const [stopping, setStopping] = useState(false);

  // N'ajoute pas deux fois de suite le même message (ex. caméra qui redémarre).
  const addLog = useCallback(
    (m: string) => setLog((l) => (l[l.length - 1] === m ? l : [...l, m].slice(-15))),
    [],
  );
  const retryAt = useRef(0);

  // Enregistre en boucle des fichiers d'une minute, copiés un à un dans la galerie.
  const recordLoop = useCallback(async () => {
    if (recording.current || !active.current || !appActive.current || !camRef.current) return;
    if (Date.now() < retryAt.current) return;
    recording.current = true;
    setIsRecording(true);
    try {
      while (active.current && appActive.current && camRef.current) {
        const result = await camRef.current.recordAsync({ maxDuration: SEGMENT_SECONDS });
        if (result?.uri) {
          const uri = result.uri;
          saveQueue.current = saveQueue.current
            .then(() => saveVideo(uri))
            .then(
              () => setSaved((n) => n + 1),
              (e) => addLog(`Vidéo non copiée dans la galerie : ${String(e?.message ?? e)}`),
            );
        } else {
          break;
        }
      }
    } catch (e: any) {
      if (active.current) addLog(`Caméra interrompue : ${String(e?.message ?? e)}`);
      retryAt.current = Date.now() + 3000; // nouvel essai dans 3 s
    } finally {
      recording.current = false;
      setIsRecording(false);
    }
  }, [addLog]);

  // Démarrage : vibration discrète, permissions, puis SMS avec la position.
  useEffect(() => {
    Vibration.vibrate(150);
    (async () => {
      if (!cam?.granted) await requestCam();
      if (!mic?.granted) await requestMic();
      const p = await getPosition(8_000);
      setPosition(p);
      addLog(p ? 'Position trouvée' : 'Position indisponible');
      const opened = await openSms(settings.contacts, alertMessage(settings.userName, p));
      addLog(opened ? "SMS d'alerte préparé (vérifiez qu'il est bien parti)" : "Impossible d'ouvrir les SMS");
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Retour dans l'appli (après l'envoi du SMS par ex.) : la vidéo reprend.
  useEffect(() => {
    const sub = AppState.addEventListener('change', (state) => {
      appActive.current = state === 'active';
      if (!appActive.current) camRef.current?.stopRecording();
    });
    // Filet de sécurité : relance l'enregistrement s'il s'est arrêté.
    const timer = setInterval(() => {
      setNow(Date.now());
      if (active.current && appActive.current && !recording.current) recordLoop();
    }, 1000);
    // Le bouton retour d'Android ne quitte pas l'alerte.
    const back = BackHandler.addEventListener('hardwareBackPress', () => active.current);
    return () => {
      sub.remove();
      clearInterval(timer);
      back.remove();
    };
  }, [recordLoop]);

  const resendPosition = async () => {
    const p = await getPosition(8_000);
    if (!p) return addLog('Position indisponible');
    setPosition(p);
    await openSms(settings.contacts, positionMessage(settings.userName, p));
  };

  const tryStop = async () => {
    if (!(await checkPin(pin))) {
      setPinInput('');
      setError('Code incorrect');
      return;
    }
    setStopping(true);
    active.current = false;
    camRef.current?.stopRecording();
    // Laisse le temps au dernier fichier d'être fermé puis copié.
    await new Promise((r) => setTimeout(r, 1500));
    await saveQueue.current;
    Vibration.vibrate([0, 80, 120, 80]);
    setStopping(false);
    setStopped(true);
  };

  if (stopped) {
    return (
      <View style={[styles.fill, styles.center, { padding: 24, backgroundColor: '#fff' }]}>
        <Text style={styles.title}>Alerte arrêtée</Text>
        <Text style={styles.subtitle}>
          {saved} fichier(s) vidéo dans la galerie, album « SOS Live ».
        </Text>
        <Button
          title="Prévenir mes proches que tout va bien"
          onPress={() => openSms(settings.contacts, stopMessage(settings.userName))}
        />
        <Button title="Retour à l'accueil" onPress={onFinished} outline />
      </View>
    );
  }

  const camOk = !!cam?.granted && !!mic?.granted;
  const elapsed = (now - startedAt) / 1000;

  return (
    <View style={styles.fill}>
      {camOk ? (
        <CameraView
          ref={camRef}
          style={StyleSheet.absoluteFill}
          mode="video"
          facing={settings.useFrontCamera ? 'front' : 'back'}
          videoQuality="720p"
          onCameraReady={() => recordLoop()}
        />
      ) : (
        <View style={[StyleSheet.absoluteFill, { backgroundColor: '#000' }]} />
      )}

      <ScrollView style={styles.fill} contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
        <View style={styles.overlay}>
          <Text style={styles.alertTitle}>ALERTE EN COURS</Text>
          <Text style={styles.timer}>{formatDuration(elapsed)}</Text>
          <Line label="Vidéo" value={!camOk ? 'caméra non autorisée' : isRecording ? '● enregistrement' : 'en pause'} />
          <Line label="Fichiers sauvés" value={String(saved)} />
          <Line
            label="Position"
            value={position ? `${position.latitude.toFixed(5)}, ${position.longitude.toFixed(5)}` : 'en attente…'}
          />
        </View>

        <View style={styles.overlay}>
          <Button title="Renvoyer ma position par SMS" onPress={resendPosition} />
          <Button title="Écran noir (discret)" onPress={() => setDarkScreen(true)} outline light />
        </View>

        <View style={styles.overlay}>
          <TextInput
            value={pin}
            onChangeText={(v) => {
              setPinInput(v.replace(/[^0-9]/g, '').slice(0, 8));
              setError('');
            }}
            placeholder="Code secret pour arrêter"
            placeholderTextColor="#999"
            keyboardType="number-pad"
            secureTextEntry
            style={[styles.input, { color: '#fff', borderColor: '#666' }]}
          />
          {!!error && <Text style={{ color: '#FF8A80' }}>{error}</Text>}
          <Button title={stopping ? 'Arrêt…' : "Arrêter l'alerte"} onPress={tryStop} disabled={pin.length < 4 || stopping} />
        </View>

        {log
          .slice()
          .reverse()
          .map((m, i) => (
            <Text key={i} style={{ color: '#ddd', fontSize: 12 }}>
              • {m}
            </Text>
          ))}
      </ScrollView>

      {darkScreen && (
        <Pressable style={[StyleSheet.absoluteFill, styles.dark]} onLongPress={() => setDarkScreen(false)} delayLongPress={1000}>
          <Text style={{ color: '#222', fontSize: 12 }}>Appui long pour rallumer</Text>
        </Pressable>
      )}
    </View>
  );
}

// ---------------------------------------------------------------- Réglages

function SettingsScreen(props: { settings: Settings; pinSet: boolean; onDone: () => void }) {
  const [name, setName] = useState(props.settings.userName);
  const [contacts, setContacts] = useState<string[]>(props.settings.contacts);
  const [newNumber, setNewNumber] = useState('');
  const [pin1, setPin1] = useState('');
  const [pin2, setPin2] = useState('');
  const [front, setFront] = useState(props.settings.useFrontCamera);
  const [message, setMessage] = useState('');

  const addNumber = () => {
    if (!isValidPhone(newNumber)) return setMessage('Numéro invalide.');
    const n = normalizePhone(newNumber);
    if (!contacts.includes(n)) setContacts([...contacts, n]);
    setNewNumber('');
    setMessage('');
  };

  const save = async (): Promise<boolean> => {
    if (pin1 || !props.pinSet) {
      if (!isValidPin(pin1)) return setMessage('Le code secret doit faire 4 à 8 chiffres.'), false;
      if (pin1 !== pin2) return setMessage('Les deux codes ne sont pas identiques.'), false;
    }
    if (contacts.length === 0) return setMessage('Ajoutez au moins un proche.'), false;
    await saveSettings({ userName: name.trim(), contacts, useFrontCamera: front });
    if (pin1) await setPin(pin1);
    setPin1('');
    setPin2('');
    return true;
  };

  return (
    <ScrollView contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
      <Text style={styles.title}>Réglages</Text>

      <Section title="Vous" />
      <TextInput value={name} onChangeText={setName} placeholder="Votre prénom (dans le SMS)" style={styles.input} />

      <Section title="Proches prévenus par SMS" />
      {contacts.map((c) => (
        <View key={c} style={styles.row}>
          <Text style={styles.fill}>{c}</Text>
          <Button title="Retirer" onPress={() => setContacts(contacts.filter((x) => x !== c))} outline small />
        </View>
      ))}
      <View style={styles.row}>
        <TextInput
          value={newNumber}
          onChangeText={setNewNumber}
          placeholder="Numéro, ex. 06 12 34 56 78"
          keyboardType="phone-pad"
          style={[styles.input, styles.fill]}
          onSubmitEditing={addNumber}
        />
        <Button title="Ajouter" onPress={addNumber} small />
      </View>

      <Section title={props.pinSet ? "Code secret (laisser vide pour garder l'actuel)" : "Code secret pour arrêter l'alerte"} />
      <PinInput value={pin1} onChange={setPin1} placeholder="Code (4 à 8 chiffres)" />
      <PinInput value={pin2} onChange={setPin2} placeholder="Confirmer le code" />

      <Section title="Vidéo" />
      <View style={styles.row}>
        <Text style={styles.fill}>Caméra avant (selfie)</Text>
        <Switch value={front} onValueChange={setFront} />
      </View>
      <Text style={styles.small}>Les vidéos sont copiées dans la galerie, album « SOS Live », en fichiers d'une minute.</Text>

      {!!message && <Text style={{ color: DARK_RED, marginTop: 12 }}>{message}</Text>}

      <View style={{ height: 16 }} />
      <Button title="Enregistrer" onPress={async () => (await save()) && props.onDone()} />
      <Button
        title="Enregistrer et envoyer un SMS de test"
        onPress={async () => {
          if (await save()) await openSms(contacts, testMessage(name));
        }}
        outline
      />
      {missingSetup(props.settings, props.pinSet).length === 0 && (
        <Button title="Annuler" onPress={props.onDone} outline />
      )}
    </ScrollView>
  );
}

// ---------------------------------------------------------------- Petits composants

function Button(props: {
  title: string;
  onPress: () => void;
  outline?: boolean;
  light?: boolean;
  small?: boolean;
  disabled?: boolean;
}) {
  const color = props.light ? '#fff' : RED;
  return (
    <Pressable
      onPress={props.onPress}
      disabled={props.disabled}
      style={({ pressed }) => [
        styles.button,
        props.small && styles.buttonSmall,
        props.outline ? { borderWidth: 1.5, borderColor: color } : { backgroundColor: RED },
        (pressed || props.disabled) && { opacity: 0.5 },
      ]}
    >
      <Text style={{ color: props.outline ? color : '#fff', fontWeight: '600', textAlign: 'center' }}>{props.title}</Text>
    </Pressable>
  );
}

function Section({ title }: { title: string }) {
  return <Text style={styles.section}>{title}</Text>;
}

function Line({ label, value }: { label: string; value: string }) {
  return (
    <View style={[styles.row, { justifyContent: 'space-between' }]}>
      <Text style={{ color: '#aaa' }}>{label}</Text>
      <Text style={{ color: '#fff' }}>{value}</Text>
    </View>
  );
}

function PinInput(props: { value: string; onChange: (v: string) => void; placeholder: string }) {
  return (
    <TextInput
      value={props.value}
      onChangeText={(v) => props.onChange(v.replace(/[^0-9]/g, '').slice(0, 8))}
      placeholder={props.placeholder}
      keyboardType="number-pad"
      secureTextEntry
      style={styles.input}
    />
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  center: { alignItems: 'center', justifyContent: 'center' },
  title: { fontSize: 28, fontWeight: 'bold', color: DARK_RED, textAlign: 'center' },
  subtitle: { textAlign: 'center', marginTop: 8, marginBottom: 16, fontSize: 15 },
  small: { fontSize: 12, color: '#555', textAlign: 'center', marginVertical: 8 },
  card: { backgroundColor: '#FFEBEE', borderRadius: 12, padding: 16, alignSelf: 'stretch' },
  sos: {
    width: 240,
    height: 240,
    borderRadius: 120,
    backgroundColor: RED,
    alignItems: 'center',
    justifyContent: 'center',
    elevation: 8,
  },
  sosText: { color: '#fff', fontSize: 64, fontWeight: '900' },
  section: { fontWeight: '600', marginTop: 24, marginBottom: 8, fontSize: 16 },
  input: { borderWidth: 1, borderColor: '#bbb', borderRadius: 8, padding: 12, marginVertical: 4, fontSize: 16 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, marginVertical: 2 },
  button: { borderRadius: 24, paddingVertical: 12, paddingHorizontal: 20, marginVertical: 6, alignSelf: 'stretch' },
  buttonSmall: { paddingVertical: 8, paddingHorizontal: 14, alignSelf: 'auto' },
  overlay: { backgroundColor: 'rgba(0,0,0,0.6)', borderRadius: 12, padding: 16, marginBottom: 12 },
  alertTitle: { color: '#FF5252', fontSize: 24, fontWeight: '900', textAlign: 'center' },
  timer: { color: '#fff', fontSize: 40, textAlign: 'center', marginBottom: 8 },
  dark: { backgroundColor: '#000', alignItems: 'center', justifyContent: 'flex-end', paddingBottom: 40 },
});
