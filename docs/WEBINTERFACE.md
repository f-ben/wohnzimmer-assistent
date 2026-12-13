# Webinterface

Einrichten: `./web_einrichten.sh` → `http://<hostname>.local:8080` (Port: `web.port`).
Eigener Dienst `assistent-web` – läuft weiter, auch wenn der Assistent gestoppt ist oder abstürzt.
Nur Python-Standardbibliothek (kein Flask), damit es auf dem 1-GB-Pi klein bleibt.

## Reiter

| Reiter | Inhalt |
|---|---|
| **Übersicht** | Zustand (bereit/hört zu/denkt/spricht), Mikro-Pegel und Wake-Word-Score live mit Schwelle, letzte Frage/Antwort, Pi: Last, RAM, Swap, Temperatur, Drosselung, Speicherplatz, IP, Laufzeit |
| **Logs** | `journalctl -u assistent` live (Server-Sent Events), Warnungen/Fehler farbig |
| **Einstellungen** | **Wake Word** (Auswahl, Empfindlichkeit, eigenes `.onnx` hochladen) · **Stimme** (deutsche Piper-Stimmen, Download mit Fortschrittsbalken, Probe hören) · `config.yaml` bearbeiten (wird vor dem Speichern geprüft, `config.yaml.vorher` als Sicherung) · Schlüssel in `.env` (maskiert) · fertigen Systemprompt ansehen · Assistent stoppen/starten |
| **WLAN** | aktuelle Verbindung, Netze suchen, verbinden **mit automatischem Rückfall** aufs alte Netz, Notfall-Hotspot an/aus |
| **Bluetooth** | Ausgabe wählen (USB/HDMI/Boxen), neue Box suchen und koppeln, Handy-Kopplung mit Countdown, Geräteliste (trennen/entfernen) |
| **System** | Dienste neu starten, **Update einspielen** (ZIP), Pi neu starten |

## Wake Word und Stimme

- Wake Words: `alexa`, `hey_jarvis`, `hey_mycroft`, `hey_rhasspy` (openWakeWord, je ~1 MB) und eigene
  Modelle aus `modelle/`. Fehlende werden von GitHub geladen. Danach schreibt das Webinterface nur die eine
  Zeile in `config.yaml` (Kommentare bleiben) und startet den Assistenten neu.
- Stimmen: Katalog `voices.json` von Hugging Face (rhasspy/piper-voices, 1 Tag zwischengespeichert; ohne
  Internet eingebaute Liste). Download in `stimmen/` als `.part`, erst vollständig umbenannt.
  „Probe hören“ erzeugt die Probe auf dem Pi in einem kurzen eigenen Prozess (`assistent/web/probe.py`)
  und spielt sie im Browser – geht also auch offline, braucht aber kurz RAM.
- Auf dem CM4 keine `high`-Stimmen wählen (zu langsam).

## Updates per ZIP

System → Update einspielen → `wohnzimmer-assistent.zip` (Ordner `wohnzimmer-assistent/` im ZIP, max. 50 MB).
Wie `unzip -o`, aber geschützt: `config.yaml`, `.env`, `systemprompt.txt`, `daten/`, `stimmen/`, `modelle/`,
`.venv/`, `.git/`. Pfade außerhalb des Projekts werden verworfen. Hat sich `requirements.txt` geändert, läuft
`pip install`. Danach starten Assistent und Webinterface neu (Seite lädt nach ein paar Sekunden).

## Notfall-Hotspot

Hat der Pi `web.hotspot_nach_s` (180 s) lang kein WLAN, öffnet er das WLAN `web.hotspot_ssid` mit
`web.hotspot_passwort`. Mit dem Handy verbinden → `http://10.42.0.1:8080` → WLAN einrichten. Hängt niemand
am Hotspot, prüft der Pi alle 10 Minuten, ob das normale WLAN wieder da ist, und schaltet den Hotspot dann ab.
**Das Standard-Passwort ändern.**

## Rechte

`web_einrichten.sh` legt `/etc/sudoers.d/assistent-web` an – ohne Passwort erlaubt sind **nur**:
`systemctl start|stop|restart assistent`, `systemctl restart assistent-web`, `systemctl reboot`, `nmcli`,
`iw dev wlan0 station dump`, `journalctl -u assistent *`.

## Sicherheit

Passwort mind. 7 Zeichen (scrypt-Hash in `daten/web_passwort`, ändern: `.venv/bin/python -m assistent.web --passwort`).
Sitzungs-Cookie `HttpOnly; SameSite=Strict`, 7 Tage. Schreibende Anfragen brauchen den Header `X-Assistent: 1`
(Schutz gegen fremde Seiten). Nach 10 Fehlversuchen pro Minute wird gesperrt. Nur HTTP – nicht ins Internet
freigeben. Mehr: [SICHERHEIT.md](SICHERHEIT.md).

## API (für eigene Erweiterungen)

Alle unter `/api/`, angemeldet per Cookie; POST mit JSON und `X-Assistent: 1`.

| Pfad | GET | POST |
|---|---|---|
| `/api/anmelden`, `/api/abmelden` | | `{passwort}` |
| `/api/status`, `/api/assistent` | System + Assistenten-Zustand | |
| `/api/logs?zeilen=`, `/api/logs/live` | Text / SSE | |
| `/api/config` | `{text}` | `{text}` speichern (geprüft) |
| `/api/env` | Schlüssel maskiert | `{name, wert}` |
| `/api/dienst` | | `{aktion: start\|stop\|restart}` |
| `/api/sagen` | | `{text}` – Assistent spricht |
| `/api/systemprompt` | fertiger Prompt | |
| `/api/wlan`, `/api/wlan/netze`, `/api/wlan/hotspot` | Zustand / Netze | verbinden / `{an}` |
| `/api/bt` | Geräte | `{aktion: kopplung\|kopplung_beenden\|trennen\|entfernen, mac}` |
| `/api/ausgabe` | Ausgaben | `{aktion: suchen}`, `{aktion: koppeln, mac}`, `{mac}`, `{name}` |
| `/api/modelle`, `/api/modelle/fortschritt` | Wake Words, Stimmen, Download | `{aktion: laden\|anwenden\|abbrechen, art, id, schwelle, anwenden}` |
| `/api/modelle/probe?stimme=` | WAV | |
| `/api/modelle/hochladen?name=` | | rohe `.onnx`-Datei |
| `/api/update` | | rohe ZIP |
| `/api/system/neustart` | | Pi neu starten |

Der Assistent selbst bietet dem Webinterface intern `http://127.0.0.1:8766` (`/zustand`, `/sagen`) an.
