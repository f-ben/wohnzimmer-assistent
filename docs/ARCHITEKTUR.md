# Architektur

## Module

| Datei | Inhalt |
|---|---|
| `assistent/__main__.py` | Klasse `Assistent`: Hauptschleife, Zustände, Halbduplex, Unterbrechen; Testmodi und CLI; `wakeword_entfernen`, `nachfrage_noetig` |
| `assistent/config.py` | `STANDARD`-Werte, `laden()` (config.yaml + .env), `yaml_laden()` mit Erkennung doppelter Schlüssel |
| `assistent/audio.py` | `Mikrofon` (sounddevice, Kanalwahl, Verstärkung, 16 kHz-Frames à 80 ms), `Lautsprecher` (eigener Thread, Warteschlange, Wiederverbinden, Wachhalten, Sprache vs. Signalton), Signaltöne |
| `assistent/hoeren.py` | `WakeWord` (openWakeWord ONNX), `Aufnahme` (WebRTC-VAD, Vorlauf, Ende nach Stille), STT (Groq/OpenAI/faster-whisper) |
| `assistent/gehirn.py` | `Gehirn` (Claude-SDK, Streaming, Anthropic-Websuche) und `GehirnLokal` (OpenAI-kompatibel, Streaming, Tool-Calls, `DenkFilter`), Systemprompt-Vorlage, `faktenfrage()`, Vorab-Suche |
| `assistent/werkzeuge.py` | Alle Werkzeuge: `definitionen()` + je eine Methode `_w_<name>`; Timer/geplante Aktionen, Wetter, Notizen, HA, Websuche, Bluetooth, Ausgabe; `kontext()` |
| `assistent/videos.py` | Video-Adressen erkennen (YouTube, Vimeo, Dailymotion, Mediatheken), Karte `{url, titel, vorschau, quelle, art, einbetten, dauer}`, `og:`-Angaben lesen – nur Standardbibliothek (auch fürs Webinterface) |
| `assistent/rezept.py` | Rezeptseiten: Zutatenliste (schema.org) und Text ab „Zutaten“ – nur Standardbibliothek |
| `assistent/sprechen.py` | `Piper` (TTS), `Stimme` (eigener Thread, Satz → Audio → Lautsprecher, Zeitmessung), `SatzSplitter`, `fuer_sprache()` (Einheiten, Jahreszahlen, Uhrzeiten, Daten, Wörterbuch) |
| `assistent/einkauf.py` | Einkaufsliste: `HaListe` (todo-Dienste) / `LokaleListe` (JSON), unscharfe Suche |
| `assistent/strom.py` | Stromüberschuss: `schwellen_check` (Alexa-Port) und Prognose mit Open-Meteo |
| `assistent/bt.py` | `Bluetooth`: Handy-Kopplung (sichtbar machen, Agent, vertrauen), Geräte, AVRCP Pause/Weiter |
| `assistent/audioweg.py` | `Audioweg` (PipeWire): Ausgaben aus `pw-dump`, Boxen suchen/koppeln/verbinden, `wpctl set-default`, Diagnose, Wachhund |
| `assistent/steuerung.py` | interne HTTP-Schnittstelle auf 127.0.0.1 für das Webinterface: `/zustand`, `/sagen`; für die Handy-App `/fragen` (Streaming, eigenes App-Gehirn mit eigenem Verlauf), `/einkauf`, `/hoeren`, `/vergessen`, `/appstatus` |
| `assistent/musik.py` | `Musik`: Abspielliste, Steuern (weiter, zurück, lauter …), Pause während des Gesprächs, Wachhund; `Mpv`: mpv-Prozess über JSON-IPC |
| `assistent/bibliothek.py` | `Bibliothek`: Musiksammlung einlesen (tinytag → SQLite `daten/musik.db`), Suche nach Künstler, Album, Titel, Playlist |
| `assistent/leds.py` | LED-Ring der XVF3800 per USB (pyusb) |
| `assistent/web/` | Webinterface: `server.py` (HTTP, Anmeldung, API), `system.py` (Status, Dienste, Logs), `netz.py` (nmcli, Hotspot), `modelle.py` (Wake Word/Stimme, Downloads), `probe.py`, `aktualisieren.py` (ZIP-Update), `musikquelle.py` (Musik-Freigabe über den sudo-Helfer einhängen), `seite.html` (eine Datei, kein Build) |

Systemprogramme werden immer über eine **austauschbare `run`/`ausfuehren`-Funktion** aufgerufen
(`systemctl`, `nmcli`, `bluetoothctl`, `pw-dump`, `wpctl` …) – so lassen sie sich in Tests nachbauen.

## Ablauf einer Frage

```
Mikrofon-Thread ─► Hauptschleife (80-ms-Frames)
   bereit:     Pegel messen, WakeWord.erkannt()  ── Score ≥ Schwelle ──►
   zuhoeren:   Aufnahme.feed()  (Vorlauf: letzte 15 Frames = 1,2 s vor der Erkennung)
               ├─ "fertig"  → Arbeiter-Thread _durchgang()
               └─ "timeout"/"leer" → Ton, zurück zu bereit
   arbeiten:   _durchgang: STT → wakeword_entfernen → Stoppwort? → gehirn.fragen(text, splitter.feed)
               Gehirn streamt Text → SatzSplitter → Stimme.sagen → (Thread) Piper → Lautsprecher-Thread
               Werkzeugaufrufe dazwischen: Text bis dahin wird sofort gesprochen
   fertig:     Nachfrage-Fenster (je nach nachfrage_modus) oder zurück zu bereit
```

- **Halbduplex**: In der Hauptschleife werden Frames verworfen, solange `Stimme.spricht()` (nur Sprache,
  nicht Signaltöne) plus Nachlauf.
- **Unterbrechen**: Wake Word während `arbeiten`/Sprechen → `abbruch` setzen, `Stimme.abbrechen()` (Generation
  hochzählen, Warteschlange leeren), neue Aufnahme.
- **Wake Word im selben Atemzug**: Enthält der Vorlauf schon ≥ 1,1 s Sprache (`WAKE_MIT_BEFEHL_MS`), gilt der
  Befehl als begonnen; endet er dann mit Stille, ist die Aufnahme fertig. Sprache < 400 ms (`MIN_SPRACHE_MS`) wird
  als Geräusch verworfen.
- **SatzSplitter**: gibt fertige Sätze so früh wie möglich aus; der **erste** Teil darf schon am Komma/Gedankenstrich
  enden (ab 25 Zeichen), damit die Sprachausgabe schnell beginnt; spätere Sätze ab 90 Zeichen ebenfalls am Komma,
  damit auf dem CM4 keine Pausen zwischen Sätzen entstehen. Abkürzungen und „am 5. Dezember“ trennen nicht.
- **Musik**: Bei Wake Word pausiert Handy-Musik (AVRCP), bei `_bereit` geht sie weiter.

## Gehirn-Schleife (lokal)

`fragen()` → bis zu 8 Runden: Anfrage mit Verlauf + `tools` → gestreamter Text an `bei_text`, Tool-Calls sammeln
→ Werkzeuge ausführen → Ergebnis als `role: tool` zurück → nächste Runde, bis keine Tool-Calls mehr.
Verlauf bleibt `verlauf_minuten` lang. Vorab-Suchtreffer werden an die erste Nutzernachricht gehängt, aber
nicht im Verlauf gespeichert. Claude-Variante analog mit dem Anthropic-SDK und serverseitiger Websuche.

## Threads

| Thread | Aufgabe |
|---|---|
| Haupt | Mikro-Frames, Zustandsmaschine |
| Mikrofon (sounddevice-Callback) | Frames in Queue |
| Arbeiter (pro Frage) | STT, Gehirn, Werkzeuge |
| `stimme` | Piper-Synthese |
| `lautsprecher` | Ausgabe, Wiederverbinden, Wachhalten |
| Timer (`threading.Timer`) | Timer, geplante Aktionen |
| Steuerung (HTTP) | Zustand fürs Webinterface |
| Audioweg-Wachhund | gewählte BT-Box wiederherstellen (30 s) |
| Hintergrund | AVRCP pausieren/fortsetzen, Box-Kopplung |

## Dienste und Prozesse

- `assistent.service` – der Assistent (`Nice=-5`).
- `assistent-web.service` – Webinterface, eigener Prozess, spricht mit dem Assistenten über 127.0.0.1:8766.
- `mpv` – nur solange Musik läuft, Kindprozess des Assistenten (Socket `daten/mpv.sock`).
- `mnt-musik.automount` – hängt die Musik-Freigabe bei Bedarf nach `/mnt/musik` ein (nur lesend).
- Mit PipeWire: Nutzer-Dienste `pipewire`, `wireplumber` (linger), System-Dienste `bluetooth`, `bt-agent`;
  Drop-ins setzen `XDG_RUNTIME_DIR`.

## Externe Dienste

| Dienst | Wofür | Schlüssel |
|---|---|---|
| Groq / OpenAI | Spracherkennung | `GROQ_API_KEY` / `OPENAI_API_KEY` |
| OpenAI | Gehirn (openai) | `OPENAI_API_KEY` |
| Anthropic | Gehirn (claude) | `ANTHROPIC_API_KEY` |
| eigener Server | Gehirn (lokal) | optional `LOKAL_API_KEY` |
| Open-Meteo | Wetter, Einstrahlung | – |
| DuckDuckGo (ddgs) / SearXNG | Websuche (lokal) | – |
| Home Assistant | Smart Home, Einkaufsliste, Stromüberschuss | `HA_TOKEN` |
| NAS (SMB) | Musik | Benutzer/Passwort im Webinterface (liegt in `/etc/assistent`) |
| Hugging Face / GitHub | Stimmen / Wake Words herunterladen | – |
