# Konfiguration

Zwei Dateien im Projektordner, beide **nicht** im Paket enthalten (bleiben bei Updates erhalten):

- `config.yaml` – alle Einstellungen. Vorlage mit Kommentaren: `config.example.yaml`.
  Was fehlt, kommt aus den Standardwerten in `assistent/config.py` (`STANDARD`).
- `.env` – API-Schlüssel und Token (`chmod 600`). Vorlage: `.env.example`.

Nach Änderungen: `sudo systemctl restart assistent` – oder im Webinterface „Speichern“ in der Leiste unten (startet den Assistenten danach neu)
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
| `systemprompt_klein_datei` | systemprompt_klein.txt | dasselbe für den kurzen Prompt kleiner Modelle (Webinterface → System → Kleiner Prompt); leer = immer der eingebaute |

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
| `stille_ende_ms` | 600 | so lange Pause = Frage zu Ende |
| `vorab_erkennung_ms` | 300 | schon nach so viel Stille die Spracherkennung starten, während noch aufs Ende gewartet wird; spricht man weiter, wird das Ergebnis verworfen. 0 = aus. Nur für Server/Cloud, nicht für Vosk/Whisper auf dem Pi |
| `verstanden_ton` | true | kurzer leiser Ton, sobald die Frage aufgenommen ist |
| `start_timeout_s` | 5 | nach dem Wake Word so lange auf Sprache warten |
| `nachfrage_modus` | aus | `aus`: nach jeder Antwort Mikro aus · `aktion`: weiter zuhören außer nach ausgeführten Befehlen · `frage`: nur nach Rückfragen · `immer` |
| `nachfrage_s` | 5 | so lange wird im Nachfrage-Fenster zugehört |
| `vad_aggressivitaet` | 2 | 0–3, höher filtert Geräusche stärker |

## stt (Spracherkennung)

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `anbieter` | groq | **lokal:** `server` (eigener Rechner im Heimnetz, Parakeet oder Vosk – empfohlen), `vosk` (auf dem Pi), `lokal` (faster-whisper – auf dem CM4 zu langsam). **Cloud (Alternative):** `groq` (schnell, günstig), `openai` |
| `server_url`, `server_modell` | leer | nur `server`, siehe [SPRACHERKENNUNG.md](SPRACHERKENNUNG.md) |
| `modell` | leer | leer = `whisper-large-v3-turbo` (Groq) bzw. `gpt-4o-mini-transcribe` |
| `prompt` | leer | häufige Namen/Wörter, verbessert die Erkennung |

## gehirn, lokal, claude, openai

`gehirn: lokal` (eigener Server im Heimnetz, empfohlen), `gehirn: claude` oder `gehirn: openai` (Cloud-Alternativen) – umstellbar auch im Webinterface (Einstellungen → KI-Agent, dort auch die Modellwahl). Details und Empfehlungen: [GEHIRN_UND_WEBSUCHE.md](GEHIRN_UND_WEBSUCHE.md).

| lokal (eigener Server, empfohlen) | Standard | |
|---|---|---|
| `url` | | z. B. `http://192.168.100.100:8080/v1` |
| `modell` | | Modellname wie beim Server |
| `max_tokens`, `timeout_s` | 800, 90 | |
| `verlauf_minuten`, `max_runden` | 5, 10 | Gesprächsgedächtnis |
| `extra` | {} | wird jeder Anfrage beigefügt – nur für Sonderfälle; die Denkphase steuert `denken` |
| `werkzeuge` | auto | `auto`: beim ersten Mal prüfen, ob der Server die Werkzeugliste als `tools` nutzt, sonst über ein Feld der Modellvorlage (`vorlage_felder`), sonst als Text; `nativ`: immer als `tools`; `vorlage`: über `chat_template_kwargs.<vorlage_felder[0]>`, Aufrufe kommen als Text; `text`: Werkzeuge im Systemprompt, Aufrufe als `<tool_call>` im Text |
| `vorlage_felder` | [xml_tools] | Felder der Modellvorlage, über die Werkzeuge gehen können (z. B. `xml_tools`); nur für `werkzeuge: auto`/`vorlage` |
| `denken` | auto | **Die einzige Einstellung für die Denkphase.** `aus`: schnell, ohne Nachdenken; `an`: immer mit Denkphase (langsamer, gründlicher); `auto`: aus bei kleinen Modellen (Kompaktmodus), sonst wie der Server es vorgibt; `websuche`: sonst aus, aber an bei Fragen nach Aktuellem, Suchaufträgen und Faktenfragen sowie nach jeder Suche (Treffer lesen und zusammenfassen). Der Assistent schickt dafür selbst die passenden Felder: aus = `reasoning_effort: none`, `enable_thinking: false` und `/no_think`; an = `enable_thinking: true` und `/think` (jedes Modell hört auf ein anderes). Ein altes `reasoning_effort` in `extra` wird beim Laden übernommen (`none` → `aus`, sonst `an`, nur wenn `denken` nicht eingetragen ist) und kann aus der `config.yaml` raus |
| `kompakt` | auto | `auto`: kleine Modelle (bis `kompakt_bis_b` Mrd. Parameter laut Modellname) bekommen einen kurzen Systemprompt; `true`/`false` erzwingt es |
| `kompakt_bis_b` | 8 | Grenze für `kompakt: auto` |
| `werkzeug_filter` | false | `true`: im Kompaktmodus nur Werkzeuge anbieten, deren Schlagwort in der Frage steht. Nur für sehr schwache Modelle (SmolLM3) gedacht – fehlt ein Schlagwort, kann das Modell das richtige Werkzeug nicht wählen |

| claude (Cloud-Alternative) | Standard | |
|---|---|---|
| `modell` | claude-haiku-5-5 | klüger: claude-sonnet-5-5 |
| `websuche`, `websuche_max` | true, 3 | Anthropic-Websuche (kostet pro Suche) |

| openai (Cloud-Alternative) | Standard | |
|---|---|---|
| `modell` | gpt-4.1-mini | Auswahl im Webinterface (Liste von OpenAI, braucht `OPENAI_API_KEY`). Besser ein schnelles Modell ohne Denkphase |
| `url` | https://api.openai.com/v1 | nur ändern, wenn ein Zwischenserver davorsitzt |
| `max_tokens`, `timeout_s` | 800, 60 | `max_tokens` geht als `max_completion_tokens` raus; bei Denkmodellen zählt das Nachdenken mit |
| `verlauf_minuten`, `max_runden` | 5, 10 | Gesprächsgedächtnis |
| `extra` | {} | wird jeder Anfrage beigefügt, z. B. `reasoning_effort: minimal` bei Denkmodellen |

Die Websuche läuft wie beim eigenen Server über SearXNG oder DuckDuckGo (Abschnitt `websuche`).

## tts (Sprachausgabe)

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `engine` | piper | **lokal:** `piper` (auf dem Pi), `phonon` (auf dem Pi), `server` (Phonon im Heimnetz). **Cloud (Alternative):** `gradium`, `elevenlabs`. Geht die Wahl nicht, spricht Piper |
| `elevenlabs_stimme`, `elevenlabs_modell`, `elevenlabs_url` | Rachel, eleven_flash_v2_5, api.elevenlabs.io | braucht `ELEVENLABS_API_KEY` in `.env`. Flash kostet 0,5 Credit je Zeichen, `eleven_multilingual_v2` 1 Credit. Im Gratis-Tarif 10.000 Credits im Monat, nur nicht-kommerziell und mit Namensnennung |
| `server_url` | leer | nur `server`, z. B. `http://192.168.100.30:8091/v1`, optional `TTS_API_KEY` in `.env`; siehe [SPRACHSERVER.md](SPRACHSERVER.md) |
| `gradium_stimme`, `gradium_url` | Jule, api.gradium.ai | braucht `GRADIUM_API_KEY` in `.env` |
| `stimme` | de_DE-thorsten-medium | Piper-Stimme in `stimmen/` – auf dem CM4 kein `high` |
| `phonon_stimme` | Henrik | deutsche Stimme, Auswahl im Webinterface |
| `phonon_modell` | hf://gradium/phonon-40m-de | braucht `HF_TOKEN` in `.env`, nur nicht-kommerziell (CC BY-NC 4.0) |
| `phonon_threads` | 2 | Rechenkerne für Phonon |
| `server_strom` | true | nur `engine: server`: Ton stückweise holen und sofort abspielen. Kann der Server das noch nicht (alte Fassung), kommt der Satz am Stück |
| `fuellsatz` | „Moment, ich schau nach.“ | beim Start einmal vorab gerechnet, sofort gespielt, wenn eine Websuche startet und noch nichts gesagt wurde. `""` = aus |
| `tempo` | 1.0 | >1 schneller (nur Piper) |
| `aussprache` | Showbiz → Showgeschäft | Wörter vor dem Vorlesen ersetzen (ganze Wörter, Groß/klein egal) |

Jahreszahlen 1100–1999, Uhrzeiten („18:25 Uhr“) und Daten („am 3. Januar“ → „am dritten Januar“) wandelt der
Pi selbst um. Das Modell soll Zahlen deshalb als **Ziffern** schreiben (steht so im Systemprompt).

## websuche (eigener Server und OpenAI)

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `anbieter` | duckduckgo | `searxng` (eigene Suchmaschine im Heimnetz, empfohlen), `duckduckgo`, `aus` oder Reserve-Kette `"searxng, duckduckgo"` |
| `vorab` | true | Fakten-Fragen (Personen, Daten, Zahlen, Lotto, Öffnungszeiten …) **immer** erst suchen |
| `searxng_url` | | z. B. `http://192.168.100.100:8888` – dort `json` als Format erlauben. Auch im Webinterface unter Einstellungen → Websuche |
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

## musik

Musik vom NAS, siehe [MUSIK.md](MUSIK.md). Freigabe, Benutzer und Passwort am bequemsten im Webinterface unter
Einstellungen → Musik vom NAS eintragen; das Passwort steht dann nur in `/etc/assistent/musik-zugang` (root).

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `aktiv` | true | false = keine Musik-Werkzeuge |
| `freigabe` | leer | z. B. `//192.168.100.250/public/Musik`; leer = keine Freigabe (ein lokaler `ordner` geht trotzdem) |
| `benutzer` | leer | leer = Gastzugang |
| `smb_optionen` | leer | zusätzliche mount-Optionen für alte NAS, z. B. `vers=1.0` |
| `ordner` | /mnt/musik | hier wird die Freigabe eingehängt bzw. liegt die Musik |
| `lautstaerke` | 60 | Start-Lautstärke der Musik in %, mit derselben Kurve wie `audio.lautstaerke` (60 % Musik ist etwas leiser als 70 % Stimme); danach gilt die zuletzt gesagte (`daten/musik.json`) |
| `schritt` | 10 | „lauter“/„leiser“ um so viele Prozentpunkte |
| `beim_sprechen` | pausieren | `pausieren` \| `leiser` \| `aus` – solange der Assistent zuhört oder spricht |
| `leiser_prozent` | 30 | nur `leiser`: so viel der Lautstärke bleibt |
| `einlesen_stunden` | 1 | Sammlung so oft neu einlesen, gelesen werden nur neue oder geänderte Dateien (0 = nur per Knopf) |
| `max_titel` | 500 | höchstens so viele Titel in einer Abspielliste |
| `mpv_optionen` | [] | zusätzliche Optionen für mpv, z. B. `["--replaygain=album"]` |

Die meisten davon gibt es auch als Regler (Einstellungen → Regler → „Musik“).

## timer

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `klingeldauer_s` | 600 | So lange piept ein abgelaufener Timer, wenn ihn niemand stoppt (Sekunden) – im Wohnzimmer und auf dem Handy. Im Wohnzimmer stoppt ihn das Wake Word, auf dem Handy „Stopp“ in der Benachrichtigung. Im Webinterface unter Einstellungen → Regler → „Timer“ |

## app

Android-App, siehe [ANDROID_APP.md](ANDROID_APP.md). Koppeln im Webinterface unter System → Handy-App.

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `adresse` | leer | Adresse, die beim Koppeln an die App geht. Leer = die, über die das Webinterface geöffnet wurde (z. B. `http://192.168.100.20:8080`). Setzen, wenn die App den Pi unter einer anderen Adresse erreicht |
| `anhaenge_bilder` | `true` | Anhänge der App: Bilder gehen als Bild ans Modell – es muss Bilder verstehen (Claude ja; beim lokalen Modell nur mit Bildunterstützung). `false`: das Modell erfährt nur, dass ein Bild dabei war. Textdateien, PDF (braucht `pypdf`), Word (`.docx`) und Excel (`.xlsx`) werden immer als Text gelesen |
| `befehle` | Wetter morgen, Wäsche jetzt?, Timer 10 Minuten, Licht Wohnzimmer, Gute Nacht | Schnellbefehle als Liste `{titel, satz, symbol, entity}`; `satz` wird beim Antippen an den Assistenten geschickt – als Kachel markiert, die KI stellt dann keine Rückfragen. Mit `entity: light.…`/`switch.…` (statt `satz`) schaltet die Kachel direkt um: an → aus, aus → an ohne Helligkeit (Hue/HA nimmt die zuletzt eingestellte), die Kachel zeigt den Zustand („an · 60 %“). Ohne `entity` schickt „Licht Wohnzimmer“ einen Umschalt-Satz an die KI. `symbol`: `licht`, `mond`, `timer`, `wetter`, `sonne`, `musik`, `einkauf`. Eine eigene Liste ersetzt die Standardliste ganz, `befehle: []` = keine. Am bequemsten im Webinterface unter **Schnellzugriff** bearbeiten (ohne Neustart) |

## leds

`aktiv`, `helligkeit` – LED-Ring der XVF3800 (ohne XVF3800 wirkungslos).

## einkaufsliste, strom, homeassistant

Siehe [HOME_ASSISTANT.md](HOME_ASSISTANT.md).

`homeassistant.bestaetigung` (Standard `ton`): nach erfolgreichem Schalten nur ein kurzer Ton, `sprache` = gesprochene
Bestätigung. Siehe [HOME_ASSISTANT.md](HOME_ASSISTANT.md).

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
| `musik.db` | Verzeichnis der Musiksammlung (SQLite) |
| `musik.json` | zuletzt gewählte Musiklautstärke |
| `warteschlange.m3u`, `mpv.sock` | aktuelle Abspielliste und Steuer-Socket von mpv |
