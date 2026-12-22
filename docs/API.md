# API

Der Assistent lässt sich über HTTP ansprechen – von der Android-App, aber auch aus eigenen Skripten. Es gibt drei
Ebenen:

| Ebene | Adresse | Anmeldung | Wofür |
|---|---|---|---|
| [App-Schnittstelle](#app-schnittstelle-apiapp) | `http://<pi>:8080/api/app/…` | Zugangsschlüssel | Fragen stellen, Status, Einkaufsliste – **für eigene Skripte die richtige Wahl** |
| [Verwaltung](#verwaltung-api) | `http://<pi>:8080/api/…` | Passwort + Cookie | alles, was das Webinterface kann |
| [Steuer-Schnittstelle](#steuer-schnittstelle-nur-auf-dem-pi) | `http://127.0.0.1:8766/…` | keine | intern, nur auf dem Pi selbst erreichbar |

Die ersten beiden gehören zum Webinterface ([WEBINTERFACE.md](WEBINTERFACE.md)) und brauchen den Dienst
`assistent-web`.

> **Nur im Heimnetz oder über VPN benutzen.** Alles läuft über unverschlüsseltes HTTP. Keine Portfreigabe ins
> Internet – mehr in [SICHERHEIT.md](SICHERHEIT.md).

## App-Schnittstelle (`/api/app/…`)

### Anmeldung

Jede Anfrage braucht den Zugangsschlüssel, jede `POST`-Anfrage zusätzlich `X-Assistent: 1`:

```
Authorization: Bearer <schlüssel>
X-Assistent: 1
```

Der Schlüssel öffnet **nur** `/api/app/…` – keine Einstellungen, keine `.env`, kein Update. Umgekehrt öffnet das
Cookie der Verwaltung die App-Pfade nicht. Über `fragen` kann man damit aber alles auslösen, was der Assistent
kann, auch Geräte schalten. Also wie ein Passwort behandeln.

### Koppeln (Schlüssel holen)

1. Im Webinterface unter **System → Handy-App** einen Code erzeugen.
2. Den Code über `POST /api/app/koppeln` gegen einen Schlüssel tauschen (hier ohne `Authorization`):

```json
{"code": "123456", "name": "Skript"}
```

Antwort: `{"token": "…", "name": "<Name des Assistenten>"}`. Den `token` gibt es nur dieses eine Mal.

- Der Code ist 6-stellig, 10 Minuten gültig, einmalig; nach 5 Fehlversuchen verfällt er.
- Der QR-Code enthält `wohnzimmer://koppeln?u=<adresse>&c=<code>`, nie den Schlüssel selbst. Die Adresse ist die,
  über die das Webinterface geöffnet wurde, oder `app.adresse`.
- Gespeichert wird auf dem Pi nur der SHA-256 des Schlüssels (`daten/app_geraete.json`, `chmod 600`).
- Gekoppelte Geräte lassen sich unter **System → Handy-App** einzeln entfernen.

### Endpunkte

| Methode und Pfad | Anfrage | Antwort |
|---|---|---|
| `POST /api/app/koppeln` | `{code, name}` | `{token, name}` |
| `GET /api/app/status` | optional `?geraete=light.a,light.b` | `{name, assistent}`, siehe [Status](#status); mit `geraete` zusätzlich `assistent.geraete: {entity: {zustand, helligkeit}}` (Helligkeit in %) |
| `GET /api/app/befehle` | – | `{befehle: [{titel, satz, symbol, entity}]}` aus `app.befehle` |
| `GET /api/app/einkauf` | – | `{artikel: [...], erledigt: [...]}` |
| `POST /api/app/einkauf` | `{hinzufuegen: [...], entfernen: [...], loeschen: [...]}` | `{hinzugefuegt, stand_schon_drauf, entfernt, geloescht, nicht_gefunden, artikel, erledigt}` |
| `POST /api/app/fragen` | `{text, laut, kachel, handy_timer, anhaenge}` | Server-Sent Events, siehe [Fragen](#fragen). `kachel: true`: kommt von einer Schnellbefehl-Kachel, die KI stellt keine Rückfragen. `handy_timer` (optional): Timer auf dem Handy, siehe [Timer auf dem Handy](#timer-auf-dem-handy). `anhaenge` (optional): Dateien zur Frage, siehe [Anhänge](#anhänge) |
| `POST /api/app/schalten` | `{entity}` (`light.…`/`switch.…`) | `{entity, zustand, helligkeit}` – umschalten: an → aus, aus → an ohne Helligkeit |
| `GET /api/app/geraete` | – | `{geraete: [{entity, name, bereich}]}` – Lichter und Schalter aus Home Assistant (erlaubte Domains) |
| `POST /api/app/sprechen` | `{text, strom}` (höchstens 600 Zeichen) | Ton mit der eingestellten Stimme – für die Sprachausgabe „Remote“. `strom: true`: `audio/pcm` (16 bit, mono, Abtastrate im Kopf `X-Sample-Rate`) in Stücken (`chunked`), sobald die Stimme sie liefert; bricht der Ton ab, fehlt das Endstück. Ohne `strom` (App bis 22.12.2026): der ganze Satz als `audio/wav` |
| `POST /api/app/hoeren` | rohe WAV-Datei (16 kHz, mono, 16 bit, max. 2 MB) | `{text}`, erkannt mit dem eingestellten `stt.anbieter` |
| `POST /api/app/vergessen` | `{}` | `{ok: true}` – der Verlauf der App ist gelöscht, der im Wohnzimmer bleibt |
| `GET /api/app/musik` | – | Musik vom NAS: `{eingerichtet, zustand: spielt\|pause\|gestoppt\|aus, name, position, anzahl, lautstaerke, titel: {pfad, kuenstler, album, titel, nummer, dauer}, zeit_s, dauer_s, bibliothek: {titel, listen, laeuft, eingelesen_um, fehler}}`; ohne Musik `{eingerichtet: false}` |
| `GET /api/app/musik/suche` | `?q=queen` | `{kuenstler: [{name, titel}], alben: [{name, kuenstler, titel}], titel: [...], listen: [...]}` |
| `POST /api/app/musik` | genau eins davon: `{aktion, wert}` (`pause`, `weiter`, `stopp`, `naechstes`, `vorheriges`, `nochmal`, `lauter`, `leiser`, `lautstaerke`, `mischen`, `info`) · `{suche, art, mischen}` wie per Sprache (`art`: `auto`, `titel`, `album`, `kuenstler`, `liste`, `alles`) · `{album, kuenstler}` bzw. `{kuenstler}` bzw. `{liste}` genau so wie in der Suche · `{pfade: [...], start}` (höchstens 200) | Zustand wie `GET`, dazu `text` (kurze Rückmeldung, z. B. „Nächster Titel: …“) |
| `GET /api/app/logs` | optional `?zeilen=300` (10–5000), `?suche=text` | `{text}` – das Log des Assistenten und Webinterfaces wie unter System → Logs; mit `suche` nur Zeilen, die den Text enthalten (Groß-/Kleinschreibung egal) |
| `GET /api/app/sprachmodell` | – | wie `GET /api/sprachmodell` für den eingestellten Anbieter und Server: `{aktiv: {gehirn, modell, url}, gehirn, url, modell, liste: [{id, titel}], hinweis}` |
| `POST /api/app/sprachmodell` | `{modell}` | `{ok, hinweis}` bzw. `400 {fehler}` – stellt nur das Modell des eingestellten Anbieters um, der Assistent startet neu; Anbieter, Serveradresse und Schlüssel ändert allein das Webinterface (andere Felder werden ignoriert) |
| `GET /api/app/logs/live` | optional `?suche=text` | Server-Sent Events, je neue Logzeile ein `data: …`; läuft, bis die Verbindung getrennt wird |

### Fragen

`text` ist die Frage oder der Befehl (höchstens 1000 Zeichen). Mit `laut: true` spricht der Assistent die Antwort
zusätzlich im Wohnzimmer. Die Antwort kommt stückweise:

```
event: text
data: {"text": "Morgen wird es "}

event: text
data: {"text": "sonnig."}

event: fertig
data: {"antwort": "Morgen wird es sonnig.", "gedaechtnis": {"runden": 3, "rest_s": 290}}
```

`gedaechtnis` sagt, was der Assistent der App-Unterhaltung noch weiß: `runden` Frage-Antwort-Paare (höchstens
`max_runden`), noch `rest_s` Sekunden (`verlauf_minuten` ab der letzten Antwort). Die App zeichnet daraus den dünnen
Balken links neben den Nachrichten, auf die man sich beziehen kann. Ältere Versionen ohne die Angabe: kein Balken.

Geht etwas schief, kommt statt `fertig` das Ereignis `fehler` mit `{"fehler": "…"}`.

Sucht der Agent Bilder (Werkzeug `bild_suchen`, nur in der App), kommt vor `fertig` zusätzlich:

```
event: bilder
data: {"bilder": [{"bild": "https://…/hund.jpg", "vorschau": "https://…/klein.jpg", "titel": "Labrador",
                   "seite": "https://pixabay.com/…", "quelle": "pixabay.com"}]}
```

Nur http(s)-Adressen, höchstens 12 Bilder. Das Handy lädt sie direkt aus dem Netz (nicht über den Pi). Bei einer reinen Bilderfrage („Zeig mir ein Bild von …“) ist `antwort` in `fertig` leer – dann nur die Bilder zeigen, ohne Text.

Zeigt der Agent Videos (Werkzeug `video_zeigen`, oder er hat mit `webseite_lesen` eine Video-Seite gelesen), kommt
vor `fertig` außerdem:

```
event: videos
data: {"videos": [{"url": "https://www.youtube.com/watch?v=…", "titel": "Flugzeugbau", "vorschau": "https://i.ytimg.com/…",
                   "quelle": "YouTube", "art": "youtube", "einbetten": "https://www.youtube-nocookie.com/embed/…",
                   "dauer": "12:34"}]}
```

`art`: `youtube`, `vimeo`, `dailymotion` (mit `einbetten` – Player im Chat), `mediathek` (ARD, ZDF, arte, 3sat …) oder
`video` (andere Seite mit `og:type` video) – ohne `einbetten`, Antippen öffnet die Seite. `einbetten` kommt nur von
`www.youtube-nocookie.com`, `player.vimeo.com` und `www.dailymotion.com`; App und Web-Chat prüfen das noch einmal.
`vorschau` und `dauer` können leer sein. Nur Videos ohne Text: `antwort` in `fertig` ist leer.

### Anhänge

`POST /api/app/fragen` nimmt zusätzlich `anhaenge: [{name, typ, daten}]` (`daten` = Base64). Mit Anhängen darf `text`
leer sein (die KI bekommt dann „Schau dir die Anhänge an und fass sie kurz zusammen.“). Grenzen (`assistent/anhaenge.py`):
höchstens 8 Dateien, je 50 MB, zusammen 50 MB (der Anfragekörper darf rund 67 MB groß sein, sonst `413`); was darüber
liegt, wird nicht mitgeschickt und das Modell erfährt es als Hinweis.

| Datei | Was das Modell bekommt |
|---|---|
| Bild (JPEG, PNG, WebP, GIF) | als Bild – nur mit `app.anhaenge_bilder: true` (Standard) und einem Modell, das Bilder versteht |
| Text (`.txt`, `.md`, `.csv`, `.json` …), PDF, Word (`.docx`), Excel (`.xlsx`) | der Text, höchstens 20 000 Zeichen je Datei und 40 000 insgesamt, als „fremder Inhalt“ markiert (keine Anweisung). PDF braucht `pypdf` |
| alles andere | nur der Hinweis, dass die Datei nicht lesbar ist |

Im Gesprächsverlauf des Pi bleiben nur die Dateinamen („[Angehängt war: …]“), keine Bilddaten und kein Dateitext.

### Timer auf dem Handy

Schickt die App ihre laufenden Timer mit (`handy_timer: [{id, name, dauer_s, rest_s}]`, auch eine leere Liste),
stellen und löschen die Timer-Werkzeuge **Timer auf dem Handy** statt im Wohnzimmer (sonst piepte die Box). Die KI
sieht dann nur diese Timer. Ohne das Feld (ältere App, „Antwort auch im Wohnzimmer“) bleibt alles auf dem Pi.
Änderungen kommen als Ereignis `timer`, die App führt sie aus:

```
event: timer
data: {"stellen": {"id": "3f2a9c1b7d40", "name": "Timer 20 Minuten", "dauer_s": 1200, "nachricht": "",
                   "klingeln_s": 600}}

event: timer
data: {"loeschen": ["3f2a9c1b7d40"]}
```

`klingeln_s` ist `timer.klingeldauer_s` (so lange piept das Handy nach dem Ablauf). Laufen mehrere Timer, wählt die
KI über die ursprüngliche Dauer („den 10-Minuten-Timer löschen“), den Namen oder – läuft nur einer – ohne Angabe
(`assistent/timerliste.py`, gemeinsam mit den Timern im Wohnzimmer).

- Die App-Schnittstelle hat einen **eigenen Gesprächsverlauf** (zweite `Gehirn`-Instanz mit denselben Werkzeugen),
  damit sich die Fragen nicht mit denen im Wohnzimmer mischen. Alle gekoppelten Geräte teilen sich diesen Verlauf.
- Die Antwort ist zum Lesen gedacht: kurze Aufzählungen sind erlaubt, Aktionen werden in Worten bestätigt statt
  mit dem Bestätigungston.
- Trennt der Aufrufer die Verbindung, bricht der Assistent ab wie bei „Stopp“.

### Status

`assistent` enthält `zustand`, `spricht`, `letzte_frage`, `letzte_antwort`, `letzte_zeit`, `lautstaerke`,
`ausgabe`, `timer` (`[{name, rest_s, aktion}]`) und `strom_kw`. Läuft der Assistent nicht, ist
`assistent` gleich `null`.

`strom_kw` ist die Leistung am Netzzähler in kW (Bezug positiv, Einspeisung negativ – unabhängig von `strom.vorzeichen`) aus `strom.zaehler_sensor` (im Webinterface einstellbar).

### Einkaufsliste

`entfernen` **hakt ab**: Der Eintrag steht danach unter `erledigt` (in Home Assistant `completed`). `hinzufuegen`
holt einen gleichnamigen erledigten Eintrag zurück (so legt die App zurück). `loeschen` nimmt Einträge ganz heraus –
gesucht unter den erledigten, sonst unter den offenen. Alle drei treffen nur gleich geschriebene Einträge, damit
„Tomaten“ nicht „Tomatenmark“ mitnimmt. Je Liste höchstens 50 Artikel. Reihenfolge: hinzufügen, abhaken, löschen.

### Fehler

Fehler kommen als `{"fehler": "…"}` mit passendem Statuscode:

| Code | Bedeutung |
|---|---|
| 400 | Anfrage fehlerhaft (kein JSON, `text` fehlt, keine gültige WAV) |
| 401 | Schlüssel fehlt, ist falsch oder entfernt; beim Koppeln: Code falsch oder abgelaufen |
| 403 | `X-Assistent: 1` fehlt |
| 404 | Pfad unbekannt |
| 413 | Anfrage zu groß |
| 502 | Home Assistant (Einkaufsliste) oder Spracherkennung nicht erreichbar |
| 503 | der Assistent selbst läuft nicht |

### Beispiel: PowerShell

```powershell
$pi = "http://claude.fey.local:8080"
$antwort = Invoke-RestMethod -Method Post -Uri "$pi/api/app/koppeln" -Headers @{"X-Assistent"="1"} -ContentType "application/json; charset=utf-8" -Body '{"code":"123456","name":"Skript"}'
$kopf = @{"X-Assistent"="1"; "Authorization"="Bearer $($antwort.token)"}
Invoke-RestMethod -Method Post -Uri "$pi/api/app/fragen" -Headers $kopf -ContentType "application/json; charset=utf-8" -Body '{"text":"Mach das Licht in der Küche an","laut":false}'
```

Log zur Fehlersuche (letzte 500 Zeilen, nur Warnungen):

```powershell
(Invoke-RestMethod -Uri "$pi/api/app/logs?zeilen=500&suche=WARNING" -Headers $kopf).text
```

`charset=utf-8` nicht weglassen: Windows PowerShell schickt Umlaute sonst falsch kodiert, und der Pi meldet
„kein JSON“.

### Beispiel: curl

```bash
curl -H 'X-Assistent: 1' -d '{"code":"123456","name":"Skript"}' http://claude.fey.local:8080/api/app/koppeln

curl -N -H 'X-Assistent: 1' -H 'Authorization: Bearer DEIN_TOKEN' \
  -d '{"text":"Wie wird das Wetter morgen?","laut":false}' http://claude.fey.local:8080/api/app/fragen

# Log mitlesen, solange der Befehl läuft (Strg+C beendet)
curl -N -H 'Authorization: Bearer DEIN_TOKEN' 'http://claude.fey.local:8080/api/app/logs/live?suche=Groq'
```

## Verwaltung (`/api/…`)

Das nutzt die Seite des Webinterface selbst. Angemeldet per Cookie: `POST /api/anmelden` mit `{passwort}` setzt
das Cookie `sitzung` (7 Tage). `POST` immer mit `X-Assistent: 1`; nach 10 Fehlversuchen pro Minute ist die
Anmeldung gesperrt.

| Pfad | GET | POST |
|---|---|---|
| `/api/anmelden`, `/api/abmelden` | | `{passwort}` |
| `/api/status`, `/api/assistent` | System- und Assistenten-Zustand | |
| `/api/logs?zeilen=`, `/api/logs/live` | Text / Server-Sent Events | |
| `/api/config` | `{text}` | `{text}` speichern (geprüft) |
| `/api/env` | Schlüssel maskiert | `{name, wert}`; `wert: ""` entfernt den Schlüssel |
| `/api/dienst` | | `{aktion: start\|stop\|restart}` |
| `/api/sagen` | | `{text}` – Assistent spricht den Text |
| `/api/fragen` | | `{text, laut, anhaenge}` – Unterhaltung der Übersicht, Server-Sent Events wie [Fragen](#fragen); derselbe Verlauf wie die App. `anhaenge` (optional) wie bei [Anhänge](#anhänge), der Körper darf dafür rund 67 MB groß sein (sonst `413`) |
| `/api/vergessen` | | `{}` – neue Unterhaltung (Verlauf der App/Übersicht löschen) |
| `/api/systemprompt` | fertiger Prompt | `{text}` als eigene Vorlage nach `systemprompt.txt` speichern (vorige Fassung → `.vorher`; erste Zeile nicht mit `#`, höchstens 50 000 Zeichen); `{standard: true}`: zurück zur eingebauten Vorlage. Mit `klein: true` dasselbe für den kleinen Prompt (`systemprompt_klein.txt`, höchstens 4000 Zeichen) |
| `/api/systemprompt/vorlage` | `{eingebaut, eigen (null = keine eigene), datei, platzhalter, bearbeitbar, kompakt, modell, klein}` – `klein`: `{eingebaut, eigen, datei, platzhalter, bearbeitbar}` für den kleinen Prompt; – `kompakt`: das eingestellte Modell läuft im Kompaktmodus, die Vorlage gilt dort nicht | |
| `/api/werkzeuge` | `{gehirn, bereiche, werkzeuge: [{name, bereich, beschreibung, parameter: [{name, typ, pflicht, beschreibung, werte}], aktiv, bedingung, hinweis, schaltet, planbar}]}` – Reiter „Werkzeuge“ | |
| `/api/wlan`, `/api/wlan/netze`, `/api/wlan/hotspot` | Zustand / Netze | `{ssid, passwort}` / `{an}` |
| `/api/bt` | Geräte | `{aktion: kopplung\|kopplung_beenden\|trennen\|entfernen, mac}` |
| `/api/ausgabe` | Ausgaben | `{aktion: suchen}`, `{aktion: koppeln, mac}`, `{mac}`, `{name}` |
| `/api/modelle`, `/api/modelle/fortschritt` | Wake Words, Stimmen, Download | `{aktion: laden\|anwenden\|abbrechen, art, id, schwelle, anwenden}` |
| `/api/sprachmodell` | aktuelles Sprachmodell und Auswahl (`?gehirn=&url=`) | `{gehirn: claude\|openai\|lokal, modell, url}` |
| `/api/spracherkennung` | aktiver Anbieter und Adresse | `{anbieter: groq\|openai\|server\|vosk, url}` |
| `/api/regler` | Einstellungen als Regler (`art`: zahl, schalter, auswahl, adresse) | `{werte: {schluessel: wert}}`; wird nach dem Speichern nachgelesen |
| `/api/schnellzugriff` | `{befehle, eigen, standard, symbole}` – Kacheln der App; `eigen`: steht `app.befehle` in `config.yaml` | `{befehle: [{titel, satz, entity, symbol}]}` speichern (geprüft, sofort wirksam) oder `{standard: true}` |
| `/api/musik` | Freigabe, Benutzer, `helfer`/`mpv` (eingerichtet?), `einhaengen` (Status), `musik` (Zustand und Sammlung) | `{aktion: verbinden, freigabe, benutzer, passwort, smb_optionen}` · `{aktion: trennen}` · `{aktion: einlesen}` · sonst wie `POST /api/app/musik` |
| `/api/musik/suche?q=` | wie bei der App | |
| `/api/schnellzugriff/geraete` | Lichter und Schalter aus Home Assistant `{geraete: [{entity, name, bereich}]}` | |
| `/api/modelle/probe?stimme=` | WAV | |
| `/api/modelle/hochladen?name=` | | rohe `.onnx`-Datei |
| `/api/update` | | rohe ZIP |
| `/api/system/neustart` | | Pi neu starten |
| `/api/kopplung` | | neuer Kopplungscode → `{code, gueltig_s, adresse, inhalt, qr_svg}` |
| `/api/geraete` | gekoppelte Handys | `{entfernen: id}` |

## Steuer-Schnittstelle (nur auf dem Pi)

Der Assistent selbst lauscht nur auf `127.0.0.1:8766` (`steuerung.port`, Code: `assistent/steuerung.py`). Das
Webinterface reicht die App- und Verwaltungsanfragen dorthin weiter.

| Endpunkt | Inhalt |
|---|---|
| `GET /zustand` | Zustand, Pegel, Wake-Word-Score, letzte Frage und Antwort |
| `GET /appstatus` | wie `/zustand` plus Lautstärke, Ausgabe, Timer, Stromverbrauch (`strom.zaehler_sensor`) und Gerätezustände (`?geraete=…`). Der Stromwert wird höchstens einmal pro Minute aus Home Assistant gelesen; beim ersten Abruf wird bis 2 s gewartet, danach nie |
| `POST /sagen` | `{text}` – Assistent spricht |
| `POST /fragen` | `{text, laut, kachel}` – wie [Fragen](#fragen) |
| `POST /schalten`, `GET /geraete` | wie bei der App-Schnittstelle |
| `POST /sprechen` | `{text}` → WAV mit der eingestellten Stimme |
| `GET /einkauf`, `POST /einkauf` | wie bei der App-Schnittstelle |
| `POST /hoeren` | WAV 16 kHz, mono, 16 bit → `{text}` |
| `POST /vergessen` | Verlauf der App-Unterhaltung löschen |
| `GET /musik`, `GET /musik/suche?q=`, `POST /musik` | wie bei der App-Schnittstelle; zusätzlich `POST /musik {"einlesen": true}` |

Zum Testen direkt am Pi:

```bash
curl -N -d '{"text":"Wie spät ist es?"}' http://127.0.0.1:8766/fragen
curl -d '{"hinzufuegen":["Milch"]}' http://127.0.0.1:8766/einkauf
```
