# Android-App „Wohnzimmer“ – Plan

Stand: Dezember 2026. Alle Schritte 1–7 sind umgesetzt: Pi-Seite, Koppeln, Einkaufsliste mit Offline-Modus,
Unterhaltung mit Spracheingabe und Vorlesen (je lokal oder Remote), Befehle mit Statuskarte und schaltbaren
Licht-Kacheln, WireGuard automatisch, Widget, Teilen-Ziel, Release-APK (Details unter „Stand der App“). Mockup: [android/mockup.png](android/mockup.png)
(Quelle zum Weiterbearbeiten: [android/mockup.html](android/mockup.html)),
Offline-Modus: [android/mockup_offline.png](android/mockup_offline.png).

## Ziel

Eine schlanke Android-App, mit der Ben vom Handy aus

1. **sich mit dem Assistenten unterhält** – tippen oder sprechen, Antwort als Text (wahlweise vorgelesen auf dem
   Handy oder über den Lautsprecher im Wohnzimmer),
2. **Befehle gibt** – per Schnellbefehl-Kacheln (Licht, Timer, Musik, Wäsche …) oder frei formuliert,
3. **die Einkaufsliste sieht und abhakt** – auch im Laden, mit Offline-Zwischenspeicher
   (ersetzt den Punkt „eigene Handy-App zum Abhaken im Laden“ aus [OFFENE_PUNKTE.md](OFFENE_PUNKTE.md)).

Die App enthält **keine eigene KI**: Sie ist nur eine Fernbedienung für den Pi. Gehirn, Werkzeuge,
Home Assistant und Einkaufsliste bleiben dort – dadurch gilt alles, was der Assistent kann, automatisch auch
in der App.

## Architektur

```
Handy (App)  ──HTTP/JSON, Bearer-Token──►  Webinterface :8080  ──127.0.0.1──►  Steuer-Schnittstelle :8766
                                           (assistent/web/server.py)          (assistent/steuerung.py)
                                                                                 ├─ Gehirn.fragen()  (eigener Verlauf „app“)
                                                                                 ├─ Einkaufsliste (HaListe/LokaleListe)
                                                                                 └─ Stimme.sagen()   (wenn „im Wohnzimmer antworten“)
```

- Die App spricht **nur mit dem Webinterface** (Port 8080). Das hat schon Anmeldung, Sperre nach Fehlversuchen
  und die Verbindung zur Steuer-Schnittstelle. Der Assistent selbst bleibt auf `127.0.0.1`.
- **Unterwegs** (Einkaufsliste im Laden): Der Pi ist bewusst nicht aus dem Internet erreichbar (siehe
  [SICHERHEIT.md](SICHERHEIT.md)). Lösung: Bens vorhandener **WireGuard-Tunnel** ins Heimnetz, **keine
  Portfreigabe**. Die App schaltet ihn bei Bedarf selbst ein (siehe „VPN automatisch“). Zusätzlich hält sie die
  Liste offline vor und gleicht Änderungen später ab.

## Änderungen am Pi (Python)

Die App nutzt die Routen unter `/api/app/…` des Webinterface, das sie an die Steuer-Schnittstelle des Assistenten
weiterreicht. Endpunkte, Koppeln, Zugangsschlüssel und Verhalten sind in [API.md](API.md) beschrieben.

### Schnellbefehle

Kacheln in der App sind einfach **gespeicherte Sätze** („Mach das Licht im Wohnzimmer an“), die über
`/api/app/fragen` laufen, oder (mit `entity`) ein Licht/Schalter, das direkt umgeschaltet wird. **Bearbeiten im
Webinterface, Reiter „Schnellzugriff“** – gespeichert in `config.yaml` unter `app.befehle` (Standard in `config.py`,
beschrieben in `KONFIGURATION.md`), sofort wirksam. Die App lädt sie über `GET /api/app/befehle`.
So braucht es für neue Befehle kein App-Update.

### Tests (pytest)

- Steuer-Schnittstelle: `/fragen` streamt Teile und `fertig`, `laut` ruft `Stimme.sagen`, getrennter Verlauf.
- Einkauf: hinzufügen/entfernen über Fakes von `HaListe`/`LokaleListe`.
- `/hoeren`: nutzt den eingestellten STT-Dienst (Fake), lehnt zu große/kaputte Dateien ab.
- Webinterface: Bearer-Token gültig/ungültig/widerrufen; Bearer öffnet **keine** Admin-Routen (Regressionstest).

## Die App (Android)

| Thema | Wahl | Warum |
|---|---|---|
| Sprache/UI | Kotlin, Jetpack Compose, Material 3 | aktueller Standard, wenig Code |
| Netz | OkHttp (inkl. SSE) + kotlinx.serialization | klein, Streaming eingebaut |
| Speicher | DataStore (Einstellungen), Room (Einkaufsliste offline + Warteschlange) | Offline im Laden |
| Hintergrund | WorkManager (einmaliger Auftrag: abgleichen, Tunnel aus) | kein Dauerdienst, kein Akkuverbrauch |
| Token | Android Keystore / verschlüsselte Einstellungen | Token nicht im Klartext |
| Spracheingabe | umschaltbar: **Android** `SpeechRecognizer` (Standard) oder **Remote** = Audio an den Pi, der es mit dem dort eingestellten Dienst (`stt.anbieter`) erkennt | Android ist schnell und kostenlos; Remote erkennt genauso wie im Wohnzimmer |
| Vorlesen | Android `TextToSpeech` oder „Remote“ mit der Stimme des Pi – oder Schalter „im Wohnzimmer antworten“. Schalter **„Vorlesen, während die Antwort entsteht“** (Standard an): Satz für Satz, sobald er gestreamt ist (`sprache/SatzStrom.kt`), „Moment, ich schaue nach“ also vor der Suche; aus = erst die fertige Antwort | |
| Mindestversion | Android 8 (API 26) | |
| Verteilung | APK selbst signiert, per Datei aufs Handy | kein Play Store nötig |
| Bauen | Android Studio auf Bens PC | |

**HTTP ohne TLS:** Android blockiert Klartext-HTTP standardmäßig. `network_security_config.xml` erlaubt es
allgemein – fest eingetragene Adressen würden Bens IP in die App backen; die App verbindet sich ohnehin nur mit der
Adresse aus dem Kopplungscode. (Später optional: selbstsigniertes Zertifikat auf dem Pi.)

**Heimnetz-Erlaubnis (Android 17+):** Apps brauchen `ACCESS_LOCAL_NETWORK`, um Geräte im lokalen Netz zu erreichen –
ohne sie läuft jede Verbindung zum Pi still ins Zeitlimit. Die App fragt beim ersten Start danach (Android zeigt es als
„Geräte in der Nähe“). Wurde abgelehnt, sagt die Fehlermeldung genau das statt „Pi nicht erreichbar“.

### VPN automatisch (WireGuard-App)

Die offizielle WireGuard-App lässt sich von anderen Apps steuern: Broadcast an `com.wireguard.android` mit
`com.wireguard.android.action.SET_TUNNEL_UP` bzw. `…SET_TUNNEL_DOWN` und Extra `tunnel` = Name des Tunnels.
Voraussetzungen (einmalig): in der WireGuard-App *Einstellungen → Fernsteuerung durch Apps erlauben*; unsere App
fordert die Berechtigung `com.wireguard.android.permission.CONTROL_TUNNELS` an (Android fragt einmal nach).
Beim Bau gegen die aktuelle WireGuard-Version prüfen.

Ablauf:

1. App startet oder kommt in den Vordergrund → `GET /api/app/status` mit 3 s Zeitlimit.
2. Erreichbar → fertig (zu Hause im WLAN oder Tunnel läuft schon).
3. Nicht erreichbar → Tunnel einschalten, bis ca. 5 s erneut versuchen. Hinweis „Verbinde über VPN …“.
4. Immer noch nicht erreichbar → **Offline-Modus**: oben über die ganze Breite ein gedeckt roter Balken
   „OFFLINE MODUS“ (auf allen Bildschirmen, Farbe etwa `#B85C55`, weiße Schrift). Einkaufsliste aus dem
   Zwischenspeicher, Änderungen warten (Anzahl in der Unterzeile). Unterhaltung und Befehle sind gesperrt.
   Die App prüft alle 30 s erneut, solange sie offen ist – **oder sofort, wenn man auf den Balken tippt** (dann
   steht kurz „Verbinde …“ im Balken, der 30-s-Zähler beginnt neu). Sobald der Pi antwortet, verschwindet der
   Balken und die wartenden Änderungen werden abgeglichen.
5. App geht in den Hintergrund → nach 2 Minuten Tunnel wieder aus, **nur wenn die App ihn eingeschaltet hat**.
   Ausstehende Änderungen der Einkaufsliste werden vorher abgeglichen.

**Hintergrund:** Die App läuft **nicht** dauerhaft im Hintergrund (kein Dienst, kein Akkuverbrauch). Android hält
sie nach dem Verlassen nur eine Weile im Speicher und darf sie jederzeit beenden. Schritt 5 läuft deshalb als
einmaliger **WorkManager**-Auftrag („in 2 Minuten: abgleichen, dann Tunnel aus“): Er wird auch ausgeführt, wenn
Android die App inzwischen beendet hat oder sie aus der Liste der letzten Apps gewischt wurde. Wird die App vorher
wieder geöffnet, wird der Auftrag gestrichen. Ob die App den Tunnel eingeschaltet hat, steht im DataStore. So bleibt
das auch nach einem Absturz bekannt. Nur nach „Beenden erzwingen“ in den Android-Einstellungen fällt der Auftrag
weg; dann schaltet die App den Tunnel beim nächsten Start aus, wenn sie ihn nicht mehr braucht.

Einstellungen in der App: Tunnelname (Standard „Zuhause“), „VPN automatisch“ ein/aus. Keine WLAN-Erkennung
(bräuchte die Standort-Berechtigung) – der Erreichbarkeitstest genügt. Fehlt die WireGuard-App oder die
Berechtigung, zeigt die App „Pi nicht erreichbar – VPN starten“ und öffnet die WireGuard-App.

### Bildschirme (siehe Mockup)

1. **Unterhaltung** – Chatverlauf, großer Mikrofon-Knopf, Texteingabe (wächst bei langem Text oder langem Gesprochenem
   bis 6 Zeilen in die Höhe, kein seitliches Scrollen; Eingabetaste = senden), Bilder in der Antwort (Vollbild mit
   Zoom). „Antwort auch auf dem Gerät im Raum ausgeben“ steht in den Einstellungen.
   Antwort erscheint Wort für Wort (SSE). Kopfzeile zeigt den Zustand des Assistenten (bereit/hört zu/spricht).
2. **Einkaufsliste** – offene Einträge (einzeilig, lange Texte seitlich wischen), Antippen = abhaken (wird
   `entfernen`, steht dann als erledigt), aufklappbar „Erledigte anzeigen“ mit Zurücklegen und ✕ = ganz löschen,
   Feld „Hinzufügen“ mit Spracheingabe; im Offline-Modus roter Balken „OFFLINE MODUS“ und „2 Änderungen warten“.
3. **Musik** – Musik vom NAS, die im Wohnzimmer läuft: Titel, Fortschritt, Zurück/Stopp/Abspielen/Weiter/Mischen,
   Lautstärke; Suche nach Künstlern, Alben, Playlists und Titeln, Antippen spielt ab; „Zufall aus der ganzen
   Sammlung“. Aktualisiert sich alle 2 s, solange der Reiter offen ist (siehe [MUSIK.md](MUSIK.md)).
4. **Befehle** – Kacheln aus `app.befehle`, darunter letzte Antwort; langes Drücken = Satz bearbeiten (lokal).
5. **Einstellungen** – Koppeln per QR, Verbindung testen, KI-Modell umstellen (nur das Modell des eingestellten Anbieters; Anbieter und Server bleiben dem Webinterface vorbehalten; der Assistent startet dabei neu), Vorlesen ein/aus, Farbschema Tag/Nacht (Nacht = dunkel, Standard; Tag = helles Schema der Webseite), Abmelden.

Extras für später: Startbildschirm-Widget (Einkaufsliste), „Teilen → Einkaufsliste“, Kachel in den
Schnelleinstellungen für eine Sprachfrage.

### Projekt-Ort

Neuer Ordner `android/` im Repository (Gradle-Projekt, in Android Studio öffnen). Er gehört **nicht** ins
Pi-Paket: ZIP-Befehl in `CLAUDE.md` um `'wohnzimmer-assistent/android/*'` ergänzen.

Tests: Unit-Tests für Repository/ViewModels (Fake-Server mit OkHttp `MockWebServer`), ein Compose-UI-Test je
Bildschirm.

## Reihenfolge

| Schritt | Inhalt | Ergebnis |
|---|---|---|
| 1 ✅ | Pi: `/fragen`, `/einkauf`, `/hoeren` in der Steuer-Schnittstelle, eigener App-Verlauf, Tests (`tests/test_steuerung.py`) | per `curl` am Pi nutzbar |
| 2 ✅ | Pi: `/api/app/…`, Koppeln per Code/QR, Zugangsschlüssel, Geräteliste im Webinterface, `app.*`-Einstellungen, Tests (`tests/test_app_api.py`) | per `curl` im Heimnetz nutzbar |
| 3 ✅ | App: Gerüst, Koppeln per QR/Link/von Hand, Einkaufsliste (online), Einstellungen, Unit-Tests | erste nutzbare App |
| 4 ✅ | App: Unterhaltung mit Streaming, Spracheingabe (Android/Remote), Vorlesen, „Neue Unterhaltung“; Aussehen ans Mockup angeglichen | |
| 5 ✅ | App: Befehle-Bildschirm mit Statuskarte (Zustand, letzte Antwort, Ausgabe, Lautstärke, Stromverbrauch, Timer) und Schnellbefehl-Kacheln, eigene Befehle auf dem Handy | |
| 6 ✅ | App: Offline-Modus (roter Balken, Tippen = neu verbinden), Liste und Befehle zwischengespeichert, Warteschlange mit Abgleich, WireGuard-Tunnel automatisch ein/aus, Abgleich und Tunnel aus im Hintergrund | Einkaufsliste im Laden |
| 7 ✅ | Feinschliff: Widget, Teilen-Ziel, Release-APK; danach Licht-Kacheln, keine Rückfragen bei Kacheln, Sprachausgabe lokal/Remote | |

## Stand der App (Schritt 3)

Projekt in `android/` (Gradle, Kotlin, Compose). Versionen: AGP 9.5.3, Gradle 9.9.4, Kotlin 2.5.0, Compose BOM
2026.12.00, `compileSdk` 37.1 (Compose 1.13 verlangt die Minor-Version), `minSdk` 26.

| Datei | Inhalt |
|---|---|
| `daten/Api.kt` | OkHttp-Client für `/api/app/…`; Fehler unterschieden in *nicht erreichbar*, *nicht gekoppelt*, *Meldung vom Pi* |
| `daten/Kopplungslink.kt` | liest `wohnzimmer://koppeln?u=…&c=…`, prüft Adresse und Code von Hand |
| `daten/Speicher.kt` | DataStore; Zugangsschlüssel AES-GCM-verschlüsselt mit Schlüssel im Android-Keystore |
| `daten/EinkaufLogik.kt` | Abhaken sofort anzeigen; ältere Antworten holen schnell Abgehaktes nicht zurück |
| `AppModell.kt` | ViewModel: Koppeln, Liste, Verbindungstest; widerrufenes Handy → zurück zum Koppeln |
| `ui/…` | Koppeln, Einkaufsliste, Einstellungen; Unterhaltung und Befehle noch Platzhalter |

Koppeln geht auf drei Wegen: **QR-Code in der App scannen** (Scanner der Google-Play-Dienste, keine
Kamera-Berechtigung nötig), **QR-Code mit der Kamera-App** (öffnet `wohnzimmer://koppeln…` direkt in der App) oder
Adresse und Code eintippen.

**Bauen und installieren:** `android/` in Android Studio öffnen, Handy per USB (Entwickleroptionen → USB-Debugging)
anschließen, ▶ drücken. Ohne Android Studio: `./gradlew assembleDebug` → `app/build/outputs/apk/debug/app-debug.apk`.
Tests: `./gradlew testDebugUnitTest` (121 Tests, auch Offline-Logik und Verbindungswächter: API samt Streaming gegen einen nachgebauten Server, Kopplungslink, Listen- und Unterhaltungslogik, WAV, Sprachende, Vorlesen).

Im Emulator geprüft (Android 17, gegen das echte Webinterface mit nachgebautem Assistenten auf dem PC, Adresse
`http://10.0.2.2:…`): Erlaubnis-Abfrage, Koppeln per Link, Liste laden, schnelles Abhaken, Hinzufügen mit Komma,
Verbindungstest, Entfernen im Webinterface → App fällt zurück aufs Koppeln.

## Stand der App (Schritt 4)

| Datei | Inhalt |
|---|---|
| `daten/Sse.kt` | liest die Server-Sent Events von `/api/app/fragen` (`text` … `fertig` / `fehler`) |
| `daten/Api.kt` | `fragen()` als Flow: Abbrechen trennt die Verbindung, der Pi bricht dann ab wie bei „Stopp“; `hoeren()`, `vergessen()` |
| `daten/UnterhaltungLogik.kt` | Verlauf auf dem Bildschirm: Antwort wächst Stück für Stück, Fehler und Abbruch; Verlauf bleibt gespeichert (`Speicher.unterhaltung`, letzte 100 Nachrichten, bis „Neue Unterhaltung“); Gedächtnisbalken (`gedaechtnisAb`: ab welcher Nachricht der Pi noch alles weiß) |
| `sprache/AndroidErkennung.kt` | Spracherkennung des Handys (Deutsch, Zwischenergebnisse); nach 30 s Schluss |
| `sprache/Aufnahme.kt`, `SprachEnde.kt`, `Wav.kt` | „Remote“: 16 kHz mono aufnehmen, Ende nach 1,2 s Stille (Schwelle 10 dB über dem Grundrauschen), höchstens 30 s, WAV an den Pi |
| `sprache/Vorleser.kt` | Vorlesen mit der Sprachausgabe des Handys: nie / wenn gesprochen / immer – nie doppelt, wenn das Wohnzimmer schon spricht |
| `ui/UnterhaltungBildschirm.kt` | dünner Balken links über allen Nachrichten, die der Pi noch im Gedächtnis hat (verschwindet nach `verlauf_minuten`), Sprechblasen, „...“ beim Warten (Punkte bauen sich von links nach rechts auf, die Blase behält ihre Größe bis zum ersten Zeichen), rollt bei jeder Antwort ganz ans Ende – auch wenn das Eingabefeld beim Sprechen höher wird, Bernstein-Knopf: Mikrofon / Senden / Stopp (der Schalter „Antwort auch auf dem Gerät im Raum ausgeben“ ist inzwischen in den Einstellungen) |

Das Mikrofon der Einkaufsliste diktiert ins Eingabefeld (nicht gleich auf die Liste) – so lassen sich Kommas noch setzen.
Berechtigungen: Mikrofon wird beim ersten Antippen abgefragt. `<queries>` im Manifest sorgt dafür, dass Android 11+
Spracherkennung und Sprachausgabe für die App überhaupt sichtbar macht.

Im Emulator geprüft (gegen das Webinterface mit nachgebautem, langsam streamendem Gehirn): Antwort erscheint Wort für
Wort, Stopp-Knopf während der Antwort, Tastatur schiebt die Eingabe hoch, „Remote“ von Aufnahme über Erkennung auf dem
Pi bis zur Antwort, Android-Erkennung startet (de-DE) und endet per Tippen bzw. nach 30 s.
**Nicht geprüft:** echte Erkennung mit Sprache (der Emulator hat kein echtes Mikrofon) und hörbares Vorlesen.

Noch Unterschiede zum Mockup: Quellen-Hinweise unter Antworten („Wetter“, „Photovoltaik“) und die Timer-Karte bräuchten
vom Pi zusätzlich, welches Werkzeug benutzt wurde; Mengen („2×“, „500 g“) und Wischen zum Löschen in der Einkaufsliste
fehlen; der rote Offline-Balken kommt mit Schritt 6.

## Stand der App (Schritt 5)

**Befehle-Bildschirm** (`ui/BefehleBildschirm.kt`, Logik in `daten/BefehleLogik.kt`):

- **Statuskarte** wie im Mockup, alle 5 s neu geladen, solange der Bildschirm offen ist: Zustand im Wohnzimmer, die
  letzte Antwort dort (wenn jünger als 10 Minuten), **Ausgabe**, **Lautstärke**, **Stromverbrauch** (Netzzähler in kW, Bezug positiv,
  Einspeisung mit „−“) und laufende Timer mit Restzeit. Läuft der Assistent nicht, wird die Karte grau.
- **Kacheln**: zuerst die Schnellbefehle vom Pi (`app.befehle`), dann eigene. Antippen schickt den Satz wie eine
  getippte Frage (mit „Antwort auch im Wohnzimmer“, wenn eingeschaltet); die Kachel wird orange mit Ladekreis, die
  Antwort steht danach gestrichelt unter „Zuletzt“.
- **Eigene Befehle** (+ oben rechts): Titel, Satz, Symbol – nur auf diesem Handy gespeichert. Gleicher Titel wie ein
  Befehl vom Pi ersetzt diesen auf dem Handy. Lange drücken: eigene ändern/löschen, bei denen vom Pi ein Hinweis, dass
  sie in `config.yaml` stehen.
- Pi-Seite: neuer Endpunkt `GET /appstatus` in der Steuer-Schnittstelle (siehe [API.md](API.md));
  der Stromwert wird höchstens einmal pro Minute aus Home Assistant geholt und blockiert nie.

Im Emulator geprüft (gegen das Webinterface mit nachgebautem Assistenten): Statuskarte mit allen Werten und
herunterzählendem Timer, Kachel ausführen → „Zuletzt“, eigenen Befehl anlegen (bleibt nach Neuinstallation per
`install -r` erhalten), lange drücken auf beide Arten von Kacheln.

## Stand der App (Schritt 6 und Stromverbrauch)

**Stromverbrauch:** Der Sensor wird nicht in der App eingestellt, sondern im Webinterface unter Einstellungen →
„Leuchten, Home Assistant, Bluetooth“ → „Stromverbrauch“ (`strom.zaehler_sensor`). `strom.vorzeichen` sagt, wie der
Zähler zählt; angezeigt wird immer Bezug positiv, Einspeisung negativ.

**Offline-Modus** (`daten/Verbindungswaechter.kt`, `AppModell.kt`):

- Erreichbarkeit: beim Start, beim Zurückkehren in die App und alle 30 s solange offline – **oder sofort beim Tippen auf
  den roten Balken** („VERBINDE …“). Test mit 3 s Zeitlimit; scheitert eine Anfrage am Netz, wird neu geprüft und erst
  dann offline geschaltet. Nach dem Koppeln wird sofort geprüft und alles geladen, damit offline eine Liste da ist.
- **Nach längerer Pause** wacht das WLAN erst auf: Ohne jedes Netz wartet die Prüfung bis 10 s darauf, danach fragt sie
  noch einmal (mit „VPN automatisch“) bzw. dreimal (ohne) nach, bevor Tunnel oder Offline-Modus drankommen. Eine
  gesprochene Frage wartet das Ergebnis ab, statt mit „nicht erreichbar“ zu enden. Kam eine Anfrage nachweislich nicht
  auf die Leitung, wird sie einmal wiederholt (`mitWiederholung` in `daten/Api.kt`); war sie schon unterwegs, nicht –
  sonst würde womöglich doppelt geschaltet. Sätze der Pi-Stimme werden auch nach einem Abriss noch einmal geholt.
- Balken „OFFLINE MODUS“ (`#B85C55`) über allen Bildschirmen. Unterhaltung: Verlauf gedimmt, Eingabe gesperrt, Karte
  „Keine Verbindung zum Pi“ mit „Erneut versuchen · automatisch in N s“. Befehle: Statuskarte grau mit „Letzter Stand
  von HH:MM“, Kacheln gedimmt, Knopf „VPN ‚Zuhause‘ starten“ (ohne WireGuard „Erneut versuchen“).
- Einkaufsliste und Schnellbefehle werden zwischengespeichert. Offline abhaken/hinzufügen wirkt sofort und landet in
  einer Warteschlange („2 Änderungen warten“), die einen Neustart der App übersteht. Beim Abgleich zählt je Artikel nur
  die letzte Änderung (der Pi fügt erst hinzu und entfernt dann – ein Artikel in beiden Listen wäre sonst weg).
- **WireGuard** (`netz/WireGuard.kt`): im Quelltext der WireGuard-App geprüft – Broadcast `SET_TUNNEL_UP/DOWN` an
  `com.wireguard.android` mit Extra `tunnel`, Erlaubnis `com.wireguard.android.permission.CONTROL_TUNNELS` (die App
  fragt beim Start), in WireGuard muss die Fernsteuerung durch Apps erlaubt sein. Einstellungen: „Tunnel automatisch
  einschalten“, Tunnelname (Standard „Zuhause“).
- **Hintergrund** (`netz/Aufraeumen.kt`, WorkManager): 2 Minuten nach Verlassen der App wartende Änderungen abgleichen und
  den Tunnel ausschalten – nur, wenn die App ihn eingeschaltet hat (Merker im DataStore). Kommt man vorher zurück, wird
  der Auftrag gestrichen.

Im Emulator geprüft (gegen das Webinterface mit nachgebautem Assistenten, Pi zwischendurch gestoppt): Balken erscheint,
Liste aus dem Zwischenspeicher, offline abhaken/hinzufügen mit „2 Änderungen warten“, Unterhaltung und Befehle gesperrt
wie im Offline-Mockup, Tippen auf den Balken („VERBINDE …“), Abgleich nach dem Wiederverbinden (Pi-Liste stimmt), und
**Abgleich im Hintergrund** bei geschlossener App nach gut 2 Minuten.
**Nicht geprüft:** das Schalten des WireGuard-Tunnels – im Emulator gibt es keine WireGuard-App; das geht nur auf dem Handy.

## Stand der App (Schritt 7 und Nachträge)

**Widget „Einkaufsliste“** (`widget/EinkaufWidget.kt`, Glance): zeigt die zuletzt bekannte Liste samt offline
Abgehaktem („5 offen · 1 warten“). Antippen eines Eintrags hakt ab – über dieselbe Warteschlange wie in der App, der
Abgleich läuft im Hintergrund (`netz/Abgleichen.kt`). Antippen der Überschrift öffnet die Einkaufsliste in der App.
Die Daten liest das Widget als Flow (`Speicher.widgetDaten`), sonst bliebe die Anzeige bis zum Ende der
Glance-Sitzung stehen.

**Teilen-Ziel:** Text aus einer anderen App (z. B. Zutaten eines Rezepts) an „Wohnzimmer“ teilen → jede Zeile wird
ein Artikel (Aufzählungszeichen, Nummern und Mengen wie „200 g“ bleiben stehen, leere Zeilen fallen weg), die App
zeigt die Einkaufsliste mit den neuen Einträgen. Offline landen sie in der Warteschlange.

**Kacheln:**

- Mit `entity` (`light.…` oder `switch.…`) schaltet eine Kachel direkt über Home Assistant um, ohne KI:
  ist das Gerät an → aus; ist es aus → `turn_on` **ohne** Helligkeit, Hue/HA nimmt die zuletzt eingestellte.
  Die Kachel zeigt den Zustand („an · 60 %“, hervorgehoben) bzw. „aus“. Im Dialog zum Bearbeiten listet „Wählen“
  die Lichter und Schalter aus Home Assistant.
- Kacheln mit Satz gehen an die KI mit dem Zusatz, dass niemand antworten kann: **keine Rückfragen**, naheliegende
  Annahme treffen; fehlt etwas Wesentliches, sagt sie kurz, was fehlt (`KACHEL_HINWEIS` in `assistent/steuerung.py`).

**Sprachausgabe lokal oder Remote** (Einstellungen → „Sprachausgabe“): *Lokal* = Sprachausgabe des Handys (sofort,
auch offline). *Remote* = der Pi erzeugt die Antwort mit seiner eingestellten Stimme (`/api/app/sprechen`), das
Handy spielt sie ab – Satz für Satz, damit es früh losgeht. Ist der Pi nicht erreichbar, liest das Handy selbst vor.
Der Ton läuft als Strom vom Sprachserver über den Pi zum Handy (`Api.sprechen`, `sprache/HandyLautsprecher.kt`): Der
Anfang spielt, während der Rest des Satzes noch gerechnet wird. Bis 22.12.2026 wartete die App auf das fertige WAV; bei
einem langen ersten Satz (163 Zeichen) waren das 3,4 s statt jetzt 0,13 s, der ganze Text stand dann längst da. Der
erste Satz darf außerdem schon an einem Komma enden (ab 25 Zeichen, `SatzStrom.teilsatzMin`). Der Strom braucht App
**und** Pi in der neuen Fassung; mit einem älteren Pi kommt weiter der ganze Satz auf einmal. Stimmen ohne Strom (Piper,
Phonon auf dem Pi, Cloud) rechnen jeden Satz weiterhin zuerst fertig.
Die Spracheingabe heißt entsprechend „Lokal“ (Android-Erkennung) oder „Remote“.

**Einkaufsliste – erledigt statt gelöscht:** Jeder Eintrag ist eine Zeile; lange Texte lassen sich mit dem Finger
seitlich schieben, ein weicher Rand zeigt, wo noch mehr steht (Antippen hakt weiter ab). Abgehakt wird auf dem Pi
nicht mehr gelöscht, sondern auf *erledigt* gesetzt (in Home Assistant `completed`). Unter der Liste klappt
**„Erledigte anzeigen (N)“** auf: Antippen eines Eintrags (Haken weg) legt ihn zurück auf die Liste, **✕** löscht ihn
ganz, **„Alle löschen“** (mit Rückfrage) räumt alle erledigten weg. Offline landet alles in der Warteschlange
(`Aenderung.loeschen`); abgehakt und gleich gelöscht wird beim Abgleich als Löschen geschickt, der Pi findet den
Eintrag dann unter den offenen. Erledigte werden mit der Liste zwischengespeichert.

**Bilder im Chat** (`ui/Bilder.kt`, Mockup: [android/mockup_bilder.png](android/mockup_bilder.png)):
„Zeig mir ein Bild von …“ – der Agent sucht mit `bild_suchen` (nur das App-Gehirn hat das Werkzeug, siehe
`GEHIRN_UND_WEBSUCHE.md`), der Pi schickt das Ereignis `bilder`. In der Antwort: ein großes Bild, darunter drei
kleine, ab 5 Bildern „+N“ (`BildAnordnung`); bei 1–3 Bildern eine Reihe. Antippen öffnet das Vollbild: wischen,
zwei Finger oder Doppeltippen zum Zoomen (gezoomt verschiebt Wischen das Bild), unten Titel, Seite, „Quelle öffnen“
(Browser) und eine Leiste mit allen Bildern, oben Teilen. Geladen wird mit Coil direkt aus dem Netz (die Bildseiten
sehen dabei die Adresse des Handys, wie beim Surfen). Die Bilder bleiben im Verlauf, bis „Neue Unterhaltung“.

**Videos im Chat** (`ui/Videos.kt`): Ereignis `videos` (siehe `API.md`) → Karten unter der Antwort mit Vorschaubild,
Abspiel-Knopf, Länge, Titel und Quelle. YouTube, Vimeo und Dailymotion öffnen ein Player-Fenster (WebView mit dem
Einbett-Player; YouTube über `youtube-nocookie.com`, als Herkunft gilt `https://<Paketname>/`, sonst verweigert YouTube
das Abspielen mit Fehler 153). Oben „Schließen“ und „Im Browser öffnen“; Klicks aus dem Player hinaus öffnen Browser
bzw. YouTube-App. Mediatheken (ARD, ZDF …) haben keinen Player: Antippen öffnet die Seite bzw. die Mediathek-App.
Nur Player von den drei bekannten Adressen und nur über https (`Video.player`). Videos bleiben im Verlauf wie Bilder.

**Anhänge** (`ui/Anhaenge.kt`, `daten/AnhangLogik.kt`, `daten/AnhangSpeicher.kt`, Mockup:
[android/mockup_anhaenge.png](android/mockup_anhaenge.png)): Das **Plus** im Eingabefeld öffnet die Dateiauswahl des
Handys (mehrere Dateien). Das Feld lässt rechts Platz für das Plus – langer Text bricht davor um, das Plus bleibt neben
der letzten Zeile. Über dem Feld erscheint ein Streifen mit Mini-Vorschauen: Bilder als Foto, alles andere als Kachel mit
der Endung (`.PDF`); **Antippen entfernt** den Anhang. Gesendet wird auch ohne Text (Pfeil statt Mikrofon). Die Dateien
gehen als Base64 mit der Frage an den Pi (`anhaenge`, siehe [API.md](API.md#anhänge)), der sie liest und dem Modell
gibt. Höchstens 8 Dateien, je 50 MB, zusammen 50 MB (`AnhangLogik.pruefen`).
Beim Auswählen kopiert die App jede Datei in `filesDir/anhaenge/` (Bilder auf 1600 px verkleinert, nach EXIF gedreht, als
JPEG): Vorschau, Upload und Verlauf brauchen so das Original nicht mehr, das ein Handy ohnehin nicht dauerhaft
bereithält (`content://`-Adressen verfallen). In meiner Blase stehen die Fotos groß und die Dateien als Kachel;
Antippen öffnet ein Bild im Vollbild (`BildVollbild`, ohne „Quelle öffnen“) und andere Dateien mit der passenden App
(„Öffnen mit …“, `FileProvider`). **Einstellungen → Anhänge** zeigt die Größe des Ordners; **„Speicher freigeben“**
löscht (nach Rückfrage) alle Kopien – im Verlauf bleiben die Kacheln, lassen sich aber nicht mehr öffnen. „Neue
Unterhaltung“ räumt ebenfalls auf; beim Start fliegen Kopien raus, die zu keiner Nachricht gehören.

**Einstellungen:** „Antwort auch auf dem Gerät im Raum ausgeben“ (früher Schalter über dem Eingabefeld) steht jetzt
in der Karte „Spracheingabe“ – gilt für Fragen, Kacheln und Widgets.

**Standard-Assistent** (`StandardAssistent.kt`): `MainActivity` meldet sich für `android.intent.action.ASSIST`. Dann
steht die App unter Einstellungen → Standard-Apps → „Digitaler Assistent“; Ein/Aus-Taste gedrückt halten (bzw. die
Assistent-Geste) öffnet die Unterhaltung und die App hört gleich zu (fehlt das Mikrofon-Recht, fragt sie erst).
Die Rolle lässt sich nicht per Abfrage vergeben – die Karte „Assistent des Handys“ in den Einstellungen zeigt den
Stand und öffnet die richtige Einstellungsseite. Je nach Handy muss zusätzlich unter „System“ → „Gesten“ (bzw.
„Seitentaste“) „Ein/Aus-Taste gedrückt halten“ auf den digitalen Assistenten stehen. Offline mit Spracheingabe
„Remote“ öffnet sie nur die Unterhaltung (der Pi erkennt die Sprache).

**Assistent bei gesperrtem Handy** (`ui/Sperrbildschirm.kt`): Die App legt sich dann über den Sperrbildschirm
(`setShowWhenLocked`) und zeigt nur die neue Frage und ihre Antwort, Mikrofon und „Entsperren“ – Verlauf, Listen und
Einstellungen erst nach dem Entsperren. Das ist nötig, weil die App hinter dem Sperrbildschirm als Hintergrund-App
zählt: Android 17 schaltet ihr dann die Wiedergabe stumm (Log: „AudioHardening background playback muted“) und kann
das Netz sperren – statt der Pi-Stimme war die des Handys zu hören. Solange die App zuhört, antwortet oder mit der
Pi-Stimme spricht, bleibt der Bildschirm an. Wer ihn dabei von Hand ausschaltet, hört die Pi-Stimme womöglich nicht weiter.

**Widgets „Schnellzugriff Liste“ und „Schnellzugriff Kacheln“** (`widget/SchnellzugriffWidget.kt`): die Kacheln aus
„Befehle“ (vom Pi zwischengespeichert und eigene) – als Liste bzw. als Kacheln, ab 230 dp Breite zwei
nebeneinander, sonst eine; beide hoch und runter scrollbar. Antippen führt den Befehl im Hintergrund aus
(WorkManager `KachelArbeit`, gleiche Logik wie in der App: `KachelAusfuehrung`), ohne die App zu öffnen; oben steht
„„Gute Nacht“ läuft …“ und danach das Ergebnis („Licht Couch: aus“); Antippen dieser Zeile öffnet „Befehle“ (eine
Überschrift gibt es nicht mehr). Die Statuszeile ist immer da: Ändert sich der Aufbau des Widgets, baut der Startbildschirm die Liste neu und sie springt
nach oben.

**Nachträge vom 19.12.2026 (Todo-Liste 8, 9, 10, 13, 15, 22):**

- **Sprachausgabe „Remote“ als Standard** nach einer Neuinstallation (`Vorlieben.sprachausgabe`). Offline liest weiter
  das Handy vor.
- **WireGuard** (`daten/Verbindungswaechter.kt`): Der Einschaltbefehl geht jetzt bei jedem Fehlversuch neu raus.
  Vorher wurde er übersprungen, sobald die App den Tunnel einmal eingeschaltet hatte (Merker `tunnel_von_app`) – kam
  der erste Befehl nicht an, oder wurde der Tunnel von Hand ausgeschaltet, blieb die App offline, bis der Merker nach
  2 Minuten im Hintergrund gelöscht wurde. Gewartet wird jetzt bis 10 s (WireGuard braucht kalt gestartet länger).
  Steht nach „VPN starten“ immer noch keine Verbindung, öffnet die App die WireGuard-App. Im Android-Log (`adb logcat
  -s WireGuard`) steht, ob und warum geschaltet wurde.
- **Timer auf dem Handy** (`daten/TimerLogik.kt`, `timer/TimerWecker.kt`): Timer aus der App, aus Kacheln und
  Widgets klingeln auf dem Handy statt auf der Box im Wohnzimmer. Die App schickt ihre laufenden Timer mit jeder
  Frage (`handy_timer`, siehe [API.md](API.md#timer-auf-dem-handy)); die KI auf dem Pi entscheidet, die App führt
  das Ereignis `timer` aus. Wecker über `AlarmManager.setAlarmClock` (exakt, auch im Ruhemodus), solange er läuft
  eine Benachrichtigung mit Countdown und „Löschen“, beim Ablauf eine Benachrichtigung mit Weckton, der sich
  wiederholt, bis „Stopp“ gedrückt wird oder `timer.klingeldauer_s` (Webinterface, Standard 10 Minuten) um ist.
  Nach einem Neustart des Handys werden die Wecker neu gestellt. Mehrere Timer: „Timer auf 10 Minuten“, später
  „Timer auf 20 Minuten“, dann „10-Minuten-Timer löschen“ → nur der über 20 Minuten bleibt.
  Die Uhr-App von Android wird bewusst **nicht** benutzt: Stellen ginge (`AlarmClock.ACTION_SET_TIMER`), aber Android
  bietet keinen Weg, einen laufenden Timer dort wieder zu löschen. Ist „Antwort auch auf dem Gerät im Raum ausgeben“
  an, bleiben Timer wie bisher auf dem Pi. Neue Berechtigungen: Benachrichtigungen (fragt beim Start), exakte Wecker
  (`USE_EXACT_ALARM`), Start nach Neustart.
- **Widget „Schnellzugriff“** ohne die Überschrift „Schnellzugriff“; oben steht nur noch, was läuft bzw. zuletzt
  herauskam (Antippen öffnet „Befehle“).
- **Links in der Einkaufsliste** (`EinkaufLogik.links`): in der App unterstrichen und anklickbar (Browser), der Rest
  der Zeile hakt weiter ab; im Widget öffnet ein eigener Knopf mit Pfeil-Symbol den ersten Link.
- **Links im Chat** (`ui/Links.kt`, `mitLinks`): in Antworten und eigenen Nachrichten unterstrichen und anklickbar
  (Browser) – dieselbe Erkennung wie in der Einkaufsliste.
- **Einstellungen → „Log anzeigen“** (`ui/LogDialog.kt`): die letzten 500 Zeilen aus `GET /api/app/logs`, mit Suche
  (filtert auf dem Pi), „Neu laden“ und „Teilen“; Text lässt sich markieren.

**Nicht auf einem echten Handy geprüft:** WireGuard-Schalten und das Klingeln der Timer (Weckton, Stopp, Neustart) –
nur Unit-Tests und Build.

**Release-APK:** `./gradlew assembleRelease` → `app/build/outputs/apk/release/app-release.apk` (R8 verkleinert, ca.
3 MB). Ohne `android/keystore.properties` ist sie mit dem Debug-Schlüssel signiert – zum Installieren von Hand reicht
das. Für einen eigenen Schlüssel (dann lassen sich spätere Versionen darüber installieren, ohne die App zu löschen):

```
keytool -genkeypair -v -keystore wohnzimmer.jks -alias wohnzimmer -keyalg RSA -keysize 4096 -validity 10000
```

und daneben `keystore.properties` mit `storeFile=wohnzimmer.jks`, `storePassword=…`, `keyAlias=wohnzimmer`,
`keyPassword=…` (beide Dateien sind in `.gitignore`). Achtung: Wechselt der Schlüssel, muss die App einmal
deinstalliert werden (Kopplung neu).

**Fallen im Release (R8):** Fehler, die nur in der Release-APK auftreten, weil R8 per Reflection genutzte Klassen
entfernt. Regeln in `app/proguard-rules.pro`:

- QR-Scanner (ML Kit Code Scanner) stürzte beim Antippen ab (NullPointerException in `mlkit_code_scanner`) → Keep-Regeln
  für `com.google.mlkit.**` und `com.google.android.gms.internal.mlkit_*`.
- Abhaken im Widget tat nichts (`NoSuchMethodException: …Abhaken.<init>`) → Keep-Regel für Glance-`ActionCallback`.

Nach Änderungen an Bibliotheken deshalb immer die **Release**-APK im Emulator durchklicken (QR-Knopf, Widget).

Im Emulator geprüft (Release-APK): Bilder im Chat und Vollbild (wischen, Doppeltippen, gezoomt kein Blättern),
Schalter in den Einstellungen, Standard-Assistent (Rolle per `cmd role add-role-holder`, Taste `KEYCODE_ASSIST` →
Unterhaltung hört zu), beide Widgets (Liste, Kacheln mit 1 und 2 Spalten, Antippen von KI- und Licht-Kacheln).
Vorher (Release-APK gegen das Webinterface mit nachgebautem Assistenten): QR-Scanner öffnet, Licht-Kachel
schaltet aus und wieder an („an · 60 %“), Gute-Nacht-Kachel kommt mit Hinweis ohne Rückfragen beim Gehirn an,
Sprachausgabe Remote (Pi erzeugt Satz für Satz, Handy spielt ab), Widget abhaken (sofort weg, Pi abgehakt), Teilen.

## Entscheidungen (14.12.2026)

- **Verlauf:** getrennt – die App hat ihren eigenen Gesprächsverlauf.
- **Spracheingabe:** „Lokal“ (Android-Erkennung) als Standard, in den Einstellungen umschaltbar auf **Remote** (Audio
  an den Pi, Erkennung mit dem dort eingestellten Dienst; in der App steht nur „Remote“). Die **Sprachausgabe** ist
  genauso umschaltbar: Lokal (Handy) oder Remote (Stimme des Pi).
- **Bauen:** Ben installiert Android Studio; geliefert wird das Gradle-Projekt in `android/`.
- **Unterwegs:** vorhandener WireGuard-Tunnel (WireGuard-App), die App schaltet ihn bei Bedarf ein und wieder aus.
