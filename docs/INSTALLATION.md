# Installation

Vom leeren Pi bis zum laufenden Assistenten. Alle Befehle als normaler Nutzer (nicht root) im Projektordner.

## 1. Betriebssystem

1. **Raspberry Pi OS Lite (64-bit)** mit dem Raspberry Pi Imager schreiben. In den Imager-Einstellungen
   Hostname (z. B. `claude`), Benutzer, WLAN und **SSH** setzen.
   CM4 mit eMMC: Boot-Schalter des CM4-NANO auf „Flash“, per USB mit `rpiboot` als Laufwerk einbinden.
2. Starten, per SSH anmelden, aktualisieren:
   ```bash
   sudo apt update && sudo apt full-upgrade -y && sudo reboot
   ```

## 2. Projekt auf den Pi

```bash
# vom PC aus
scp wohnzimmer-assistent.zip ben@claude.local:~
# auf dem Pi
unzip -o wohnzimmer-assistent.zip && cd ~/wohnzimmer-assistent
```

`unzip -o` über einen bestehenden Ordner ist ungefährlich: Das Paket enthält **keine** `config.yaml`, `.env`,
`systemprompt.txt`, `systemprompt_klein.txt`, `daten/`, `stimmen/` oder `modelle/` – deine Einstellungen bleiben. Später geht ein Update
bequemer über das Webinterface (System → Update einspielen).

## 3. install.sh

```bash
cat /proc/asound/cards                    # Kartennamen in [eckigen Klammern] notieren
EINGANG_KARTE=Series AUSGANG_KARTE=J65 ./install.sh
```

| Variable | Standard | Bedeutung |
|---|---|---|
| `EINGANG_KARTE` / `AUSGANG_KARTE` | reSpeaker XVF3800, falls gefunden | ALSA-Kartenname für Mikro und Lautsprecher |
| `WAKEWORD` | `hey_jarvis` | wird gleich heruntergeladen (`alexa`, `hey_mycroft`, `hey_rhasspy` …) |
| `STIMME` | `de_DE-thorsten-medium` | Piper-Stimme, wird nach `stimmen/` geladen |

Das Skript

1. installiert Systempakete (PortAudio, ALSA-Plugins für sauberes Resampling …),
2. legt die Python-Umgebung `.venv` an, installiert `requirements.txt` und openWakeWord 0.6.0 (`--no-deps`, ONNX),
3. lädt Wake-Word-Modell und Stimme,
4. kopiert `config.example.yaml` → `config.yaml` und `.env.example` → `.env` (nur wenn noch nicht vorhanden, `chmod 600`),
5. schreibt `~/.asoundrc` (Standard-Ein-/Ausgabe, Resampler `speexrate_medium`) und schaltet **Halbduplex** ein,
   wenn das Mikro keine XVF3800 ist – **außer** `audio.system` steht schon auf `pipewire`, dann bleibt `~/.asoundrc` unberührt,
6. setzt USB-Rechte für den LED-Ring der XVF3800,
7. richtet den systemd-Dienst `assistent` ein und aktiviert ihn (startet nach jedem Neustart).

Das Skript kann jederzeit erneut laufen.

## 4. Schlüssel eintragen (`.env`)

```bash
nano .env
```

| Schlüssel | Wofür | Woher |
|---|---|---|
| `GROQ_API_KEY` | Spracherkennung (Standard) | console.groq.com/keys |
| `ANTHROPIC_API_KEY` | nur bei `gehirn: claude` | console.anthropic.com |
| `LOKAL_API_KEY` | nur bei `gehirn: lokal`, falls der Server einen verlangt | eigener Server |
| `OPENAI_API_KEY` | nur bei `gehirn: openai` und/oder `stt.anbieter: openai` | platform.openai.com |
| `ELEVENLABS_API_KEY` | nur bei `tts.engine: elevenlabs` | elevenlabs.io → API-Keys |
| `HA_TOKEN` | Home Assistant | HA → Profil → Sicherheit → Langlebiges Zugriffstoken |

## 5. config.yaml anpassen

Mindestens: `assistent.name`, `ort`, `breitengrad`/`laengengrad` (Wetter), `wakeword.modell`, `gehirn`.
Mit Tascam: `audio.eingangskanaele: 2`, `audio.kanal: 0` (links) und `audio.halbduplex: true`.
Mit eigenem KI-Server: Abschnitt `lokal` (siehe [GEHIRN_UND_WEBSUCHE.md](GEHIRN_UND_WEBSUCHE.md)).
Alle Einstellungen: [KONFIGURATION.md](KONFIGURATION.md).

## 6. Testen

```bash
.venv/bin/python -m assistent --test-sprache "Hallo, ich bin dein neuer Assistent."
.venv/bin/python -m assistent --test-mikro      # Pegel + Wake-Word-Score, Wake Word sagen → Score nahe 1
.venv/bin/python -m assistent --text            # Gehirn ohne Mikrofon testen
.venv/bin/python -m assistent --test-ha         # nur mit Home Assistant
```

## 0. Alles in einem Schritt

```bash
bash oneclickinstall.sh
```

Führt nacheinander `install.sh`, `web_einrichten.sh`, `pipewire_einrichten.sh` und `musik_einrichten.sh` aus
(Pipewire und Musik: bei Fehlschlag nur Warnung). Das Web-Passwort wird zufällig erzeugt und am Ende zusammen mit
der Adresse (`http://<hostname>.local:8080`) angezeigt; eigenes Passwort: `WEB_PASSWORT='…' bash oneclickinstall.sh`.
Ein vorhandenes Passwort, `config.yaml` und `.env` bleiben unangetastet, das Skript ist mehrfach ausführbar.
Die Umgebungsvariablen von `install.sh` (`EINGANG_KARTE`, `AUSGANG_KARTE`, `WAKEWORD`, `STIMME`) gelten auch hier.
API-Schlüssel und alles Weitere trägst du danach im Webinterface ein; die Abschnitte unten beschreiben die Einzelschritte.

## 7. Starten

```bash
sudo systemctl start assistent
journalctl -u assistent -f
```

Prüfen, ob er nach einem Neustart von selbst startet: `systemctl is-enabled assistent` → `enabled`.

## 8. Webinterface (empfohlen)

```bash
./web_einrichten.sh
```

Installiert NetworkManager-Werkzeuge, legt eine eng begrenzte sudo-Regel an (nur Dienst starten/stoppen,
Neustart, nmcli, Logs), fragt das Passwort ab (mind. 7 Zeichen) und startet den Dienst `assistent-web`.
Danach: `http://<hostname>.local:8080`. Details: [WEBINTERFACE.md](WEBINTERFACE.md).

## 9. PipeWire und Bluetooth (optional)

Für Bluetooth-Boxen als Ausgabe und das Handy als Musikquelle:

```bash
./pipewire_einrichten.sh
```

Sieben Schritte: Pakete → bluez-alsa abschalten → BlueZ als Lautsprecher + Agent ohne PIN → PipeWire mit
`linger` ohne Anmeldung → `~/.asoundrc` wird zu `~/.asoundrc.vor-pipewire`, Mikro als Standardquelle →
Dienste bekommen `XDG_RUNTIME_DIR` → `config.yaml` wird gesichert (`config.yaml.vor-pipewire`) und auf
`audio.system: pipewire`, `bluetooth.empfaenger: true` gestellt, USB-Lautsprecher als Ausgabe gewählt.
Schritt 6 kann eine Weile dauern. Details: [AUDIO_UND_BLUETOOTH.md](AUDIO_UND_BLUETOOTH.md).

`bt_empfaenger.sh` und `bluetooth.sh` sind **überholt** (bluez-alsa) und nur noch für Sonderfälle da.

## 9b. Musik vom NAS (optional)

```bash
bash musik_einrichten.sh
```

Installiert `mpv` und `cifs-utils`, den Einhäng-Helfer und dessen sudo-Regel. Danach im Webinterface unter
Einstellungen → Musik vom NAS die Freigabe eintragen. Details: [MUSIK.md](MUSIK.md).

## 10. Updates

- **Webinterface → System → Update einspielen**: die neue `wohnzimmer-assistent.zip` hochladen. Geschützt bleiben
  `config.yaml`, `.env`, `systemprompt.txt`, `systemprompt_klein.txt`, `daten/`, `stimmen/`, `modelle/`, `.venv/`, `.git/`. Ändert sich
  `requirements.txt`, wird `pip install` ausgeführt. Danach starten beide Dienste neu.
- Oder per `scp` + `unzip -o` wie oben, dann `sudo systemctl restart assistent assistent-web`.

## Worauf achten

- **Doppelte Abschnitte in config.yaml** (z. B. zweimal `assistent:`) werden erkannt und abgelehnt – YAML würde
  sonst stillschweigend den ersten Block löschen.
- **Stimme nicht in `high`** auf dem CM4 (zu langsam). `medium` oder `low`.
- **Kühlkörper** aufs CM4.
- **Hotspot-Passwort** in `web.hotspot_passwort` ändern.
- **Mikro ohne AEC** (Tascam): Halbduplex an lassen, sonst hört er sich selbst.
- Nach `pipewire_einrichten.sh` **keine** eigene `~/.asoundrc` mehr anlegen.
