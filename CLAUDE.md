# CLAUDE.md – Hinweise für Claude Code

Selbstgebauter Sprachassistent (Echo-Dot-Ersatz) auf einem Raspberry Pi CM4 mit 1 GB RAM. Python, läuft als
systemd-Dienst. Überblick: `README.md`, Details: `docs/`. **Sprache im Projekt: Deutsch** (Code-Bezeichner,
Kommentare, Logs, Oberfläche, Doku, Antworten an Ben).

## Befehle

```bash
python -m pytest -q                       # alle Tests, ohne Hardware (~145, ca. 1 min)
python -m pytest -q tests/test_lokal.py   # einzelne Datei
python -m assistent --text                # Gehirn + Werkzeuge im Terminal (braucht config.yaml/.env)
python -m assistent.pruefstand            # feste Testfragen ans echte Modell (schaltet wirklich!)
```

Setup am PC: `pip install -r requirements.txt -r requirements-dev.txt && pip install --no-deps openwakeword==0.6.0`.

Paket für den Pi bauen (aus dem Ordner darüber; Ordner `wohnzimmer-assistent/` muss im ZIP liegen):

```bash
zip -qr wohnzimmer-assistent.zip wohnzimmer-assistent -x '*/__pycache__/*' '*/.pytest_cache/*' '*/.venv/*' \
  '*/.git/*' 'wohnzimmer-assistent/daten/*' 'wohnzimmer-assistent/stimmen/*' 'wohnzimmer-assistent/modelle/*' \
  'wohnzimmer-assistent/systemprompt*.txt' 'wohnzimmer-assistent/config.yaml' 'wohnzimmer-assistent/.env' \
  'wohnzimmer-assistent/android/*'
```

Unter Windows (PowerShell, im selben Ordner darüber; `tar.exe` ist in Windows eingebaut, `-a` macht wegen der
Endung `.zip` ein ZIP mit `/`-Pfaden):

```powershell
tar.exe -a -cf wohnzimmer-assistent.zip --exclude=__pycache__ --exclude=.pytest_cache --exclude=.venv --exclude=.git --exclude=*.bak --exclude=wohnzimmer-assistent/daten --exclude=wohnzimmer-assistent/stimmen --exclude=wohnzimmer-assistent/modelle --exclude=wohnzimmer-assistent/android --exclude=wohnzimmer-assistent/systemprompt.txt --exclude=wohnzimmer-assistent/systemprompt_klein.txt --exclude=wohnzimmer-assistent/config.yaml --exclude=wohnzimmer-assistent/.env wohnzimmer-assistent
```

Ben spielt es über das Webinterface ein (System → Update) oder per `scp` + `unzip -o`.

Android-App (`android/`, gehört nicht ins Pi-Paket): in Android Studio öffnen. Tests und APK ohne Android Studio:
`cd android && ./gradlew testDebugUnitTest assembleDebug` (JDK aus `…/Android Studio/jbr`, SDK in `local.properties`).

## Regeln für Änderungen

- **Jede Änderung mit Tests**; jeder behobene Fehler bekommt einen Regressionstest.
- **Keine Hardware/Systemprogramme direkt** in Logik-Code: über die injizierbaren Funktionen (`run`, `ausfuehren`,
  `oeffnen`, `_bt`) gehen, damit Tests sie nachbauen können (siehe Fakes in `tests/`).
- **RAM ist knapp** (1 GB): schwere Pakete lazy importieren; das Webinterface (`assistent/web/`) nutzt nur die
  Standardbibliothek und importiert weder openWakeWord noch Piper (Probehören läuft als eigener Prozess).
- **Neue Einstellung** = Standard in `assistent/config.py` (`STANDARD`) + kommentiert in `config.example.yaml`
  + `docs/KONFIGURATION.md`. Bens `config.yaml` wird nie ausgeliefert – er muss neue Schlüssel nicht eintragen,
  wenn der Standard passt.
- **Doku mitpflegen**: betroffene Datei in `docs/` und ggf. `README.md` aktualisieren.
- **Vorgelesener Text**: kurz, keine Anglizismen, Zahlen/Uhrzeiten/Daten als Ziffern (`sprechen.fuer_sprache`
  macht daraus Wörter). Systemprompt: `SYSTEM_VORLAGE` in `assistent/gehirn.py`.
- **Neues Werkzeug**: Definition in `Werkzeuge.definitionen()` + Methode `_w_<name>`; ggf. `AKTIONEN`,
  `PLANBARE_WERKZEUGE`, Hinweis im Systemprompt. Siehe `docs/ENTWICKLUNG.md`.
- Shell-Skripte (`oneclickinstall.sh`, `install.sh`, `pipewire_einrichten.sh`, `web_einrichten.sh`, `musik_einrichten.sh`,
  `musik_einhaengen.sh`) müssen **mehrfach ausführbar** sein
  und dürfen bestehende Einstellungen nicht überschreiben (vorher sichern). Mit `bash -n` prüfen.
  Kein `bluetoothctl` direkt nach `systemctl restart bluetooth` (Segfault) – `busctl` nehmen.
- **3D-Modelle** (`hardware/`): nach jeder Änderung `pruefen.py` laufen lassen – jede STL muss im Slicer als
  massiv erkannt werden („ALLE OK“), vor jeder Übergabe.

## Fallen, die schon einmal zugeschlagen haben

- numpy-Typen (`np.float32`) sind nicht JSON-serialisierbar → in Schnittstellen `float()` casten.
- YAML: doppelte Abschnitte löschen still den ersten → `yaml_laden` lehnt sie ab; Tests dafür existieren.
- Wake Word wird verzögert erkannt → 1,2 s Vorlauf in die Aufnahme, Wake Word per `wakeword_entfernen` aus dem Text.
- Halbduplex darf nur bei **Sprache** taub schalten, nicht bei Signaltönen (sonst fehlen die ersten Wörter).
- `pipefail` + `grep` ohne Treffer beendet Skripte still.
- Piper `high`-Stimmen sind auf dem CM4 3–4× langsamer als Echtzeit.
- Kleine lokale Modelle schreiben Zahlen als Wörter falsch → Ziffern schreiben lassen.
- DuckDuckGo (`ddgs`) liefert zeitweise nichts → Fallback-Backends, SearXNG geplant.

## Bens Installation (zur Orientierung, keine Geheimnisse)

- Pi: `claude.fey.local` (192.168.100.20), Nutzer `ben`, Projekt in `~/wohnzimmer-assistent`, Raspberry Pi OS 64-bit.
- Mikro: Tascam DR-05X (ALSA `Series`, ohne AEC → Halbduplex). Ausgabe: Jabra Evolve 65 (USB, `J65`);
  Bluetooth-Box Anker Soundcore Boom 2. Audio über **PipeWire** (`audio.system: pipewire`).
- Gehirn: `gehirn: lokal` → Basalt `http://192.168.100.100:8080/v1`, Modell `Qwen4-35B-NVFP4`,
  `extra.reasoning_effort: none`. STT: Groq.
- Wake Word `alexa`, Schwelle 0.8. Home Assistant `http://192.168.100.51:8123`; Einkaufsliste `todo.einkaufsliste`;
  Stromüberschuss im Modus `schwelle` mit `sensor.zahler_411_kpl_leistung`, `weather.forecast_home_2`,
  `input_number.waesche_schwelle_watt`. Webinterface und Bluetooth-Empfänger sind eingerichtet.
- Musik: NAS-Freigabe `\\192.168.100.250\public\Musik` (SMB, eingehängt nach `/mnt/musik`, `docs/MUSIK.md`).
  `musik_einhaengen.sh` läuft als root-eigene Kopie `/usr/local/sbin/assistent-musik-einhaengen` – nach Änderungen
  daran muss Ben `bash musik_einrichten.sh` erneut ausführen.
- Offene Themen: `docs/OFFENE_PUNKTE.md`.
