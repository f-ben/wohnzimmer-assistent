# Fehlersuche

Erster Blick immer: `journalctl -u assistent -f` (oder Webinterface → Logs). Mehr Details: `--debug`.
Ohne SSH, z. B. vom PC oder per VPN von unterwegs: mit dem Schlüssel eines gekoppelten Handys `GET /api/app/logs` bzw. `/api/app/logs/live` abrufen (siehe [API](API.md#endpunkte)).

## Start und Dienst

| Symptom | Ursache / Lösung |
|---|---|
| `Unit assistent.service not found` | Dienst nie eingerichtet → `./install.sh` erneut (oder Schritt „Autostart“ daraus) |
| Startet nicht nach Neustart | `systemctl is-enabled assistent` muss `enabled` sein: `sudo systemctl enable assistent` |
| `Stimme fehlt: …onnx` | Stimme nicht in `stimmen/` → im Webinterface laden oder `STIMME=… ./install.sh` |
| `config.yaml: 'assistent' steht doppelt` | zwei Blöcke gleichen Namens → zu einem zusammenfassen |
| `pip: command not found` | nicht das System-pip nehmen: `.venv/bin/pip install …` |

## Wake Word und Aufnahme

| Symptom | Ursache / Lösung |
|---|---|
| Niedrige Scores, reagiert schlecht | Resampler: `~/.asoundrc` mit `speexrate_medium` (install.sh) bzw. PipeWire; Pegel in `--test-mikro` prüfen, ggf. `mikro_verstaerkung` |
| Fehlauslösungen (TV) | `wakeword.schwelle` hoch (0.8), `vad_schwelle: 0.5` |
| Erste Wörter nach dem Wake Word fehlen | behoben: Vorlauf 1,2 s, Signaltöne machen im Halbduplex nicht taub. Tritt es wieder auf: Log `STT: '…'` ansehen |
| Er hört sich selbst / antwortet sich | Mikro ohne AEC → `audio.halbduplex: true` |
| „Nur Geräusch, keine Sprache – verworfen“ | unter 400 ms Sprache; lauter/näher sprechen |

## Antworten

| Symptom | Ursache / Lösung |
|---|---|
| Assistent schweigt, im Log `Gehirn … erstes Wort nach –` | ältere Fassung: Fehler des KI-Servers im Datenstrom wurde übergangen. Jetzt steht `KI-Server meldet einen Fehler: …` im Log und er sagt es an |
| `KI-Server meldet einen Fehler: RAM low (… free < 2048 MiB guard)` | Basalt bricht ab, wenn der PC unter 2 GB RAM frei hat → Programme auf dem KI-PC schließen (z. B. Android-Emulator, Gradle: `gradlew --stop`) |
| Wake Word steht noch in der Frage („herr jahres …“) | Nach dem Wake Word werden die ersten 1–3 Wörter entfernt, wenn sie ihm zu mindestens 50 % ähneln (`UNSCHARF_AB`), im Log `Wake Word als '…' erkannt und entfernt`. Feste Schreibweisen: `WAKEWORD_VARIANTEN` in `assistent/__main__.py` |
| Falsche Fakten, keine Suche im Log | Frage passt nicht auf `faktenfrage()` → Regex in `gehirn.py` erweitern |
| `Vorab-Suche …: 0 Treffer` / „konnte nicht nachschauen“ | DuckDuckGo gedrosselt oder kein Internet → SearXNG einrichten |
| Zahlen falsch vorgelesen („achtundzwanzig Uhr“) | Modell soll Ziffern schreiben (Systemprompt); eigene `systemprompt.txt` ist veraltet → anpassen |
| Anglizismen („Showbiz“) | `tts.aussprache` oder `zusatz_regeln` |
| `zusatz_regeln` scheinen ignoriert | mit `--systemprompt` prüfen, ob sie ankommen; YAML: `|` für mehrere Zeilen, kein doppelter `assistent:`-Block |
| HA: 500 bei `todo.get_items` | falsche Entity → `einkaufsliste.entity` (z. B. `todo.einkaufsliste`) |

## Langsam

Zuerst die Zeile `Zeiten: erster Ton …s nach Ende der Aufnahme – …` ansehen: Sie zerlegt die Wartezeit in
Spracherkennung, Gehirn bis zum ersten Wort, bis der erste Satz komplett war, und Sprachausgabe. Davor kommt noch
`aufnahme.stille_ende_ms` (Standard 0,6 s), so lange wird nach dem letzten Wort auf Stille gewartet.

Was schon gegen Wartezeit getan wird (alles abschaltbar, Regler im Webinterface):

- **Spracherkennung in der Sprechpause** (`aufnahme.vorab_erkennung_ms`, 300): Im Log `Ergebnis aus der Sprechpause
  genutzt`, in der `Zeiten:`-Zeile `(vorab in der Sprechpause gestartet)`. Nur mit Server/Cloud.
- **Stimme als Strom** (`tts.server_strom`): Im Log `Sprachausgabe …(Strom): erster Ton nach 0.2s, fertig nach …`.
  Steht dort kein `(Strom)`, läuft auf dem Debian-Server noch die alte Fassung (neu kopieren, Skript laufen lassen).
  Hakt es mitten im Satz, schafft der Server die Stimme nicht schneller als Echtzeit → abschalten.
- **„Verstanden“-Ton** (`aufnahme.verstanden_ton`) und **Füllsatz** bei Websuchen (`tts.fuellsatz`,
  im Log `Füllsatz nach …`).

Die erste Frage nach einem Neustart war früher deutlich langsamer (KI-Server liest Systemprompt und Werkzeuge erst
ein). Deshalb wärmt der Assistent beim Start auf: `Gehirn … aufgewärmt in …s`. Fehlt die Zeile, steht dort warum.

Außerdem stehen im Log diese Messwerte:

- `Aufnahme fertig nach Xs: …s Ton (davon …s vor der Erkennung), …s als Sprache erkannt, Ende durch …` – liegt „als
  Sprache erkannt“ weit über der echten Sprechzeit, halten Geräusche die Aufnahme offen →
  `aufnahme.vad_aggressivitaet: 3`. Endet sie durch die Höchstdauer, erst recht.
- `Gehirn Eigener Server → …: Xs, erstes Wort nach Ys, …` – Y ≈ X heißt: Modell denkt still nach (`reasoning_effort`) oder Server puffert.
- `Sprachausgabe <Engine>: As gerechnet für Bs Ton` – A muss kleiner als B sein. Liegt A knapp darunter (CM4 mit `medium`),
  können bei langen Antworten Pausen zwischen Sätzen entstehen → `low`-Stimme oder kürzere Antworten. Sonst: **keine `high`-Stimme**
  (auf dem CM4 3–4× langsamer als Echtzeit), Temperatur/Drosselung prüfen (`vcgencmd get_throttled`), RAM (`free -m`).

## Audio und Bluetooth

| Symptom | Ursache / Lösung |
|---|---|
| Kein Ton nach PipeWire-Umstieg | `wpctl status` – Standard-Ausgabe (`*`)? Drop-in mit `XDG_RUNTIME_DIR` aktiv? `systemctl --user status pipewire` |
| Webinterface zeigt keine „Ausgabe“-Karte | `audio.system: pipewire` fehlt in `config.yaml` (Schritt 7 von pipewire_einrichten.sh lief nicht) |
| `pipewire_einrichten.sh` bricht still ab | Version prüfen – ältere Fassungen brachen an der Tascam-Erkennung (`pipefail`) oder an einem `bluetoothctl`-Segfault ab; beides behoben |
| „Die Box antwortet nicht“, nach F5 aber da | Verbindung brauchte > 10 s; jetzt 20 s Wartezeit + genauere Meldung |
| Box lässt sich nicht verbinden | ein Handy ist mit der Box verbunden → dort trennen; Box aus/an |
| Aussetzer bei Bluetooth | WLAN auf 5 GHz stellen; Abstand |
| Musik vom Handy pausiert nicht | `bluetooth.musik_pausieren`, Handy muss AVRCP können |

## Webinterface

| Symptom | Ursache / Lösung |
|---|---|
| „Nicht erreichbar“ in der Übersicht | Assistent läuft nicht oder Steuer-Port belegt; Log ansehen |
| `BrokenPipeError` in `steuerung.py` im Journal | Webinterface hat aufgegeben, während der Pi mit Sprache ausgelastet war – harmlos, wird jetzt nicht mehr als Traceback geloggt |
| Neustart-Knopf ohne Wirkung | sudo-Regel fehlt → `./web_einrichten.sh` |
| Passwort vergessen | `.venv/bin/python -m assistent.web --passwort` |
| Update abgelehnt | ZIP muss Ordner `wohnzimmer-assistent/` mit `assistent/__main__.py` enthalten, < 50 MB |

## Nützliche Befehle

```bash
cat /proc/asound/cards; arecord -l; aplay -l
.venv/bin/python -m assistent --geraete
vcgencmd get_throttled; vcgencmd measure_temp; free -m
wpctl status; journalctl --user -u wireplumber -n 50
bluetoothctl devices; bluetoothctl info <MAC>
nmcli dev wifi list; nmcli con show
```
