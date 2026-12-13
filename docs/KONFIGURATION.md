# Konfiguration

Zwei Dateien im Projektordner, beide **nicht** im Paket enthalten (bleiben bei Updates erhalten):

- `config.yaml` – alle Einstellungen. Vorlage mit Kommentaren: `config.example.yaml`.
  Was fehlt, kommt aus den Standardwerten in `assistent/config.py` (`STANDARD`).
- `.env` – API-Schlüssel und Token (`chmod 600`). Vorlage: `.env.example`.

Nach Änderungen: `sudo systemctl restart assistent` – oder im Webinterface „Speichern und Assistent neu starten“
(prüft die Datei vorher und legt `config.yaml.vorher` an).

**YAML-Fallen:** Einrückung mit Leerzeichen (2), keine Tabs. Jeder Abschnitt nur **einmal** – Doppelte werden
beim Laden mit Zeilennummer gemeldet. Mehrzeiliger Text: `>` faltet Zeilen zu einem Absatz, `|` behält
Zeilenumbrüche (für Regel-Listen in `zusatz_regeln` besser).

## assistent

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `name` | Jarvis | so stellt er sich vor – unabhängig vom Wake Word |
| `ort`, `region`, `land` | | für Antworten und Websuche („Wetter hier“, lokale Treffer) |
| `breitengrad`, `laengengrad` | Mitte DE | Wetter (Open-Meteo) und Sonnenprognose |
| `zeitzone` | Europe/Berlin | |
| `persoenlichkeit` | freundlich, locker | landet im Systemprompt |
| `zusatz_regeln` | leer | eigene Regeln, werden an den Systemprompt angehängt |
| `systemprompt_datei` | systemprompt.txt | gibt es die Datei, ersetzt sie die eingebaute Vorlage |

## audio

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `system` | alsa | `alsa` oder `pipewire` (setzt `pipewire_einrichten.sh`) |
| `eingang`, `ausgang` | default | Gerätename/-nummer (`--geraete`), meist `default` |
| `eingangskanaele`, `kanal` | 2, 0 | XVF3800: Kanal 0 = aufbereitetes Signal. Tascam: 0 = links |
| `mikro_verstaerkung` | 1.0 | Software-Verstärkung, wenn `--test-mikro` zu leise zeigt |
| `ausgangskanaele` | 1 | |
| `lautstaerke` | 70 | 0–100, per Sprache änderbar |
| `halbduplex` | false | **true bei Mikros ohne Echounterdrückung**: Mikro ist taub, solange Sprache läuft (Signaltöne nicht) |
| `halbduplex_nachlauf_s` | 0.2 | so lange bleibt es nach dem letzten Ton noch taub |
| `halbduplex_nachlauf_bt_s` | 0.6 | dito, wenn der Ton gerade an eine Bluetooth-Box geht (Funkverzögerung) |
| `wachhalten` | false | spielt im Leerlauf Stille, damit eine BT-Box nicht einschläft und kein Satzanfang verloren geht |

## wakeword

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `modell` | hey_jarvis | `alexa`, `hey_jarvis`, `hey_mycroft`, `hey_rhasspy` oder Pfad zu eigenem `.onnx` |
| `schwelle` | 0.5 | höher = weniger Fehlauslösungen; mit Tascam und `alexa` hat sich 0.8 bewährt |
| `vad_schwelle` | 0.0 | z. B. 0.5: nur auslösen, wenn auch Sprache erkannt wird (gegen Fernseher) |
| `unterbrechen` | true | Wake Word während einer Antwort bricht sie ab (geht nur ohne Halbduplex) |

Das Wake Word wird aus dem erkannten Text entfernt („Alexa, wie spät …“ → „Wie spät …“).
Umstellen geht bequem im Webinterface (lädt fehlende Modelle mit Fortschrittsbalken).

## aufnahme

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `max_sekunden` | 15 | längste Frage |
| `stille_ende_ms` | 800 | so lange Pause = Frage zu Ende |
| `start_timeout_s` | 5 | nach dem Wake Word so lange auf Sprache warten |
| `nachfrage_modus` | aus | `aus`: nach jeder Antwort Mikro aus · `aktion`: weiter zuhören außer nach ausgeführten Befehlen · `frage`: nur nach Rückfragen · `immer` |
| `nachfrage_s` | 5 | so lange wird im Nachfrage-Fenster zugehört |
| `vad_aggressivitaet` | 2 | 0–3, höher filtert Geräusche stärker |

## stt (Spracherkennung)

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `anbieter` | groq | `groq` (schnell, günstig), `openai`, `lokal` (faster-whisper – auf dem CM4 zu langsam) |
| `modell` | leer | leer = `whisper-large-v3-turbo` (Groq) bzw. `gpt-4o-mini-transcribe` |
| `prompt` | leer | häufige Namen/Wörter, verbessert die Erkennung |

## gehirn, lokal, claude

`gehirn: claude` oder `gehirn: lokal`. Details und Empfehlungen: [GEHIRN_UND_WEBSUCHE.md](GEHIRN_UND_WEBSUCHE.md).

| lokal | Standard | |
|---|---|---|
| `url` | | z. B. `http://192.168.100.100:8080/v1` |
| `modell` | | Modellname wie beim Server |
| `max_tokens`, `timeout_s` | 800, 90 | |
| `verlauf_minuten`, `max_runden` | 5, 10 | Gesprächsgedächtnis |
| `extra` | {} | wird jeder Anfrage beigefügt, z. B. `reasoning_effort: none` |

| claude | Standard | |
|---|---|---|
| `modell` | claude-haiku-5-5 | klüger: claude-sonnet-5-5 |
| `websuche`, `websuche_max` | true, 3 | Anthropic-Websuche (kostet pro Suche) |

## tts (Sprachausgabe)

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `stimme` | de_DE-thorsten-medium | Piper-Stimme in `stimmen/` – auf dem CM4 kein `high` |
| `tempo` | 1.0 | >1 schneller |
| `aussprache` | Showbiz → Showgeschäft | Wörter vor dem Vorlesen ersetzen (ganze Wörter, Groß/klein egal) |

Jahreszahlen 1100–1999, Uhrzeiten („18:25 Uhr“) und Daten („am 3. Januar“ → „am dritten Januar“) wandelt der
Pi selbst um. Das Modell soll Zahlen deshalb als **Ziffern** schreiben (steht so im Systemprompt).

## websuche (nur lokales Gehirn)

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `anbieter` | duckduckgo | `duckduckgo`, `searxng`, `aus` oder Reserve-Kette `"searxng, duckduckgo"` |
| `vorab` | true | Fakten-Fragen (Personen, Daten, Zahlen, Lotto, Öffnungszeiten …) **immer** erst suchen |
| `searxng_url` | | z. B. `http://192.168.100.100:8888` – dort `json` als Format erlauben |
| `max_ergebnisse`, `region`, `seite_max_zeichen` | 5, de-de, 6000 | |

## bluetooth, web, steuerung

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `bluetooth.empfaenger` | false | Gerät als BT-Lautsprecher fürs Handy (setzt `pipewire_einrichten.sh`) |
| `bluetooth.name` | Wohnzimmer-Assistent | so erscheint es am Handy |
| `bluetooth.kopplung_s` | 120 | so lange sichtbar nach „Bluetooth koppeln“ |
| `bluetooth.musik_pausieren` | true | Handy-Musik pausiert, solange er zuhört/spricht |
| `web.port` | 8080 | Webinterface |
| `web.hotspot`, `hotspot_nach_s` | true, 180 | ohne WLAN eigenes WLAN zum Einrichten öffnen |
| `web.hotspot_ssid`, `hotspot_passwort` | Assistent-Einrichtung / … | **Passwort ändern** (mind. 8 Zeichen, WPA) |
| `steuerung.port` | 8766 | interne Schnittstelle Assistent ↔ Webinterface, nur 127.0.0.1 |

## leds

`aktiv`, `helligkeit` – LED-Ring der XVF3800 (ohne XVF3800 wirkungslos).

## einkaufsliste, pv, homeassistant

Siehe [HOME_ASSISTANT.md](HOME_ASSISTANT.md).

## .env

`ANTHROPIC_API_KEY`, `LOKAL_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`, `HA_TOKEN`. Im Webinterface unter
Einstellungen setzbar (werden dort nur maskiert angezeigt).

## Dateien unter daten/ (vom Programm angelegt)

| Datei | Inhalt |
|---|---|
| `web_passwort` | scrypt-Hash des Webinterface-Passworts |
| `notizen.json` | dauerhafte Notizen („merk dir …“) |
| `einkaufsliste.json` | nur bei lokaler Liste |
| `ausgabe.json` | gewählte Audioausgabe (PipeWire) |
| `piper_voices.json` | zwischengespeicherter Stimmenkatalog |
