# Wohnzimmer-Assistent

Ein selbstgebauter Sprachassistent fürs Wohnzimmer – Ersatz für Echo Dot oder Google Home, aber **ohne feste
Befehle**: Man redet normal, ein großes Sprachmodell versteht und antwortet. Er steuert Home Assistant, stellt
Timer, sucht im Netz, führt eine Einkaufsliste, sagt, ob gerade genug Sonnenstrom für die Waschmaschine da ist,
und ist nebenbei Bluetooth-Lautsprecher fürs Handy.

Läuft auf einem Raspberry Pi (getestet: **Compute Module 4 mit 1 GB auf Waveshare CM4-NANO**). Das „Gehirn“ ist
wahlweise **Claude** (Anthropic-API) oder ein **eigener KI-Server** mit OpenAI-kompatibler Schnittstelle
(z. B. Basalt, llama.cpp, Ollama, vLLM).

## Warum es dieses Projekt gibt: Smarthome ohne Cloud

Dieses Projekt ist entstanden, weil Sprachassistenten fürs Smarthome fast immer bedeuten: Jedes Wort wandert
zu Amazon, Google oder Apple, ohne Internet und Konto geht nichts, und was morgen noch funktioniert, entscheidet
ein Konzern. Der Wohnzimmer-Assistent dreht das um: **Das Zuhause wird zu Hause gesteuert – unabhängig von
Cloud-Diensten.**

- **Alles im eigenen Netzwerk:** Wake Word, Spracherkennung, das KI-Gehirn und die Sprachausgabe laufen lokal –
  auf dem Pi selbst oder auf einem Server im Heimnetz (siehe [Sprachserver](docs/SPRACHSERVER.md) und
  [Gehirn](docs/GEHIRN_UND_WEBSUCHE.md)).
- **Keine Drittanbieter nötig:** kein Konto, kein Abo, keine Aufnahmen und Gespräche auf fremden Servern.
  Cloud-Dienste (z. B. Groq, Claude) gibt es nur als *optionale* Alternative, falls man das möchte.
- **Das ist der Kern, nicht ein Extra:** Kein anderer gängiger Sprachassistent bietet das. Genau dafür wurde das
  Projekt gebaut.
- **Offen und anpassbar:** freie Sprache statt fester Befehle, Home Assistant als Zentrale, alles per
  Webinterface oder Handy-App einstellbar.

### Für lokale KI-Modelle gedacht

Das Gehirn des Assistenten ist für **lokale KI** gebaut: ein Sprachmodell, das im eigenen Heimnetz läuft, z. B. auf
einem PC oder kleinen Server. Vorzugsweise sind das **kleine lokale Modelle** wie **NVIDIA Nemotron** oder
**SmolLM** – sie brauchen wenig Hardware und antworten schnell. Damit auch kleine Modelle die Werkzeuge (Licht,
Timer, Einkaufsliste, Musik …) zuverlässig bedienen, gibt es einen Kompaktmodus und einen Ersatzweg „Werkzeuge als
Text“; ab etwa 3 Mrd. Parametern klappt das gut (siehe [Gehirn](docs/GEHIRN_UND_WEBSUCHE.md#andere-und-kleine-modelle)).

Alternativ lässt sich **jedes OpenAI-kompatible Modell** verwenden, auch von Anbietern wie tensorx oder OpenRouter –
eingestellt wird nur die Serveradresse, das Modell und ggf. ein Schlüssel, im Webinterface unter
Einstellungen → KI-Agent.

```
Mikrofon ─► Wake Word (openWakeWord, lokal) ─► Aufnahme bis zur Pause (WebRTC-VAD, lokal)
        ─► Spracherkennung (Groq / OpenAI Whisper, oder lokal faster-whisper)
        ─► Gehirn: Claude oder eigener Server (Streaming, Werkzeuge, Websuche)
        ─► Sätze sofort vorlesen (Piper, lokal) ─► USB-Lautsprecher oder Bluetooth-Box
```

## Was er kann

- **Frei reden** – Fragen, Erklärungen, Rückfragen, kurzes Gesprächsgedächtnis (5 Minuten)
- **Home Assistant** – Licht, Rollos, Heizung, Szenen … über HA Assist (kennt Räume und Aliase) oder direkt
- **Timer, Erinnerungen, zeitversetzte Aktionen** („in 10 Minuten Licht aus“)
- **Währungen umrechnen** (Europäische Zentralbank), **Wetter** (Open-Meteo, ohne Schlüssel), **Websuche** und **Webseiten lesen**
- **Einkaufsliste** als To-do-Liste in Home Assistant (damit auch in der Companion-App am Handy)
- **„Kann ich jetzt Wäsche waschen?“** – PV-Überschuss aus Home Assistant
- **Notizen** über den Haushalt, die er sich dauerhaft merkt
- **Musik vom NAS** – „Spiel Queen“, „nächstes Lied“, „das letzte Lied nochmal“, „lauter“; auch im Reiter „Musik“ der Handy-App
- **Bluetooth**: Handy koppeln und Musik zuspielen; Ton wahlweise über USB-Lautsprecher oder eine Bluetooth-Box
- **Webinterface** – Status, Unterhaltung wie in der App, Logs live, Einstellungen (ein „Speichern“ für alles), Wake Word und Stimme wählen, WLAN, Bluetooth, Updates

## So sieht es aus

Die Android-App (Unterhaltung, Musik, Befehle, Einkaufsliste) spricht direkt mit dem Assistenten im Heimnetz:

<p align="center">
  <img src="screenshots/app1.png" alt="Unterhaltung: Rezept suchen, Zutaten auf die Einkaufsliste, Bildersuche" width="23%">
  <img src="screenshots/app2.png" alt="Musik vom NAS: Suche, Wiedergabe, Lautstärke" width="23%">
  <img src="screenshots/app3.png" alt="Befehle: Schnellzugriffe, Status, Ausgabe, Lautstärke, PV-Leistung" width="23%">
  <img src="screenshots/app4.png" alt="Einkaufsliste aus Home Assistant" width="23%">
</p>

## Das Gehäuse zum Selbstdrucken

Runde 3D-Druck-Gehäuse für Mikrofon-Array (XVF3800) und Lautsprecher, wahlweise **flach mit Compute Module 4**
(links) oder **höher mit Raspberry Pi 5** (rechts). Dateien, Maße und Anleitung: [hardware/README.md](hardware/README.md).

<p align="center">
  <img src="hardware/gehaeuse_cm4/bilder/3_explosion.png" alt="Explosionszeichnung Gehäuse mit CM4: Fuß mit Schallkegel, Körper, Lautsprecher, Trennplatte, CM4 mit CM4-NANO, XVF3800, Deckel mit Lochgitter" width="45%">
  <img src="hardware/gehaeuse_pi5/bilder/3_explosion.png" alt="Explosionszeichnung Gehäuse mit Raspberry Pi 5: Fuß mit Schallkegel, gelochter Körper, Lautsprecher, Trennplatte, Raspberry Pi 5, XVF3800, Deckel mit Lochgitter" width="45%">
</p>

## Schnellstart

**Ein Befehl für alles** (Pi mit Raspberry Pi OS 64-bit, Projekt nach `~/wohnzimmer-assistent` kopiert):

```bash
bash oneclickinstall.sh   # führt alle Installationsskripte aus und zeigt am Ende die Adresse des Webinterfaces
```

Danach im Browser anmelden und API-Schlüssel/Einstellungen eintragen. Oder Schritt für Schritt:

```bash
# auf dem Pi (Raspberry Pi OS 64-bit Lite), Projekt nach ~/wohnzimmer-assistent kopieren
cd ~/wohnzimmer-assistent
EINGANG_KARTE=Series AUSGANG_KARTE=J65 ./install.sh   # Kartennamen aus /proc/asound/cards
nano .env              # GROQ_API_KEY und ANTHROPIC_API_KEY (oder LOKAL_API_KEY) eintragen
nano config.yaml       # Name, Ort, Wake Word, Gehirn
.venv/bin/python -m assistent --test-sprache "Hallo"
.venv/bin/python -m assistent --test-mikro
sudo systemctl start assistent && journalctl -u assistent -f
./web_einrichten.sh    # Webinterface → http://<pi>.local:8080
./pipewire_einrichten.sh   # optional: Bluetooth-Boxen und Handy als Quelle
```

Ausführlich: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Dokumentation

| Datei | Inhalt |
|---|---|
| [docs/HARDWARE.md](docs/HARDWARE.md) | Teile, getestete Kombination, Mikrofon-Varianten, Kühlung, Gehäuse |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Schritt für Schritt vom leeren Pi bis zum laufenden Dienst |
| [docs/KONFIGURATION.md](docs/KONFIGURATION.md) | Alle Abschnitte der `config.yaml` und `.env` erklärt |
| [docs/FUNKTIONEN.md](docs/FUNKTIONEN.md) | Was man sagen kann, alle Werkzeuge des Gehirns |
| [docs/GEHIRN_UND_WEBSUCHE.md](docs/GEHIRN_UND_WEBSUCHE.md) | Claude vs. lokaler Server, Websuche, Systemprompt, Aussprache |
| [docs/HOME_ASSISTANT.md](docs/HOME_ASSISTANT.md) | Anbindung, Assist, erlaubte Domains, Einkaufsliste, Wäsche/PV |
| [docs/MUSIK.md](docs/MUSIK.md) | Musik vom NAS: einrichten, Sprachbefehle, App, Fehlersuche |
| [docs/AUDIO_UND_BLUETOOTH.md](docs/AUDIO_UND_BLUETOOTH.md) | ALSA vs. PipeWire, Halbduplex, Bluetooth-Boxen, Handy als Quelle |
| [docs/SPRACHSERVER.md](docs/SPRACHSERVER.md) | Phonon und Parakeet auf einem Debian-Server im Heimnetz |
| [docs/WEBINTERFACE.md](docs/WEBINTERFACE.md) | Funktionen, Updates per ZIP, Notfall-Hotspot |
| [docs/API.md](docs/API.md) | HTTP-Schnittstellen: Handy-App und eigene Skripte, Verwaltung, intern |
| [docs/ANDROID_APP.md](docs/ANDROID_APP.md) | Android-App: Plan, Stand, Koppeln, bauen und installieren |
| [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md) | Aufbau des Codes, Abläufe, Threads, Schnittstellen |
| [docs/ENTWICKLUNG.md](docs/ENTWICKLUNG.md) | Tests, Konventionen, eigenes Werkzeug, Paket bauen |
| [docs/FEHLERSUCHE.md](docs/FEHLERSUCHE.md) | Bekannte Probleme und ihre Lösung |
| [docs/SICHERHEIT.md](docs/SICHERHEIT.md) | Schlüssel, Passwörter, Netz, Rechte |
| [docs/OFFENE_PUNKTE.md](docs/OFFENE_PUNKTE.md) | Ideen und angefangene Themen |
| [docs/GESCHWINDIGKEIT.md](docs/GESCHWINDIGKEIT.md) | Messwerte, was schon schneller gemacht wurde, weitere Ideen |
| [hardware/README.md](hardware/README.md) | 3D-Druck-Gehäuse (CM4 flach und Pi-5-Version) |
| [CLAUDE.md](CLAUDE.md) | Hinweise für die Weiterentwicklung mit Claude Code |

## Befehle

| Befehl | Zweck |
|---|---|
| `.venv/bin/python -m assistent` | Normalbetrieb (läuft als Dienst `assistent`) |
| `… --text` / `… --text --laut` | Chat im Terminal, ohne Mikrofon (optional mit Sprachausgabe) |
| `… --test-mikro` | Pegel und Wake-Word-Score live |
| `… --test-sprache "Text"` | Sprachausgabe testen |
| `… --geraete` | Audiogeräte auflisten |
| `… --test-ha` | Home-Assistant-Verbindung, Räume und Assist prüfen |
| `… --systemprompt` / `… --systemprompt-anlegen` | fertigen Systemprompt zeigen / als `systemprompt.txt` zum Bearbeiten anlegen |
| `… --debug` | ausführliches Log |
| `.venv/bin/python -m assistent.web --passwort` | Passwort fürs Webinterface setzen |

Tests (ohne Hardware): `.venv/bin/pip install pytest && .venv/bin/python -m pytest -q`
