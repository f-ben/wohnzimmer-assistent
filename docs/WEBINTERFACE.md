# Webinterface

Einrichten: `./web_einrichten.sh` → `http://<hostname>.local:8080` (Port: `web.port`).
Eigener Dienst `assistent-web` – läuft weiter, auch wenn der Assistent gestoppt ist oder abstürzt.
Nur Python-Standardbibliothek (kein Flask), damit es auf dem 1-GB-Pi klein bleibt.

## Reiter

Oben rechts neben „Abmelden“ wechselt der Sonne/Mond-Schalter zwischen Tag- und Nachtmodus. Die Wahl wird im Browser gemerkt (pro Gerät); ohne Wahl richtet sich die Seite nach dem System.

| Reiter | Inhalt |
|---|---|
| **Übersicht** | Drei gleich hohe Kacheln: Zustand (bereit/hört zu/denkt/spricht), Mikro-Pegel und Wake-Word-Score live mit Schwelle · letzte Frage/Antwort, Probesatz · Pi: Last, RAM, Swap, Temperatur, Drosselung, Speicherplatz, IP, Laufzeit. Darunter die **Unterhaltung** wie in der Handy-App (getippt, Antwort erscheint stückweise, anklickbare Links, Bilder der Bildersuche, **Videos** als Karte (YouTube, Vimeo, Dailymotion laufen nach dem Klick direkt im Chat – der Player lädt erst dann; Mediatheken öffnen einen neuen Tab), Gedächtnisbalken links neben allem, was der Assistent noch weiß, „im Wohnzimmer vorlesen“, „Neue Unterhaltung“) – derselbe Verlauf wie in der App. **Anhänge:** Dateien einfach aufs Chatfenster ziehen (gestrichelter Rahmen „Dateien hier ablegen“), oder das Plus im Feld wählt mehrere Dateien (Bilder, Text, PDF, Word, Excel – siehe [API.md](API.md#anhänge)); über dem Feld zeigt ein Streifen Vorschauen (Bild als Foto, sonst Kachel mit der Endung, Antippen entfernt den Anhang), Senden geht auch ohne Text. Grenzen wie in der App: 8 Dateien, je 50 MB, zusammen 50 MB; abgelehnte Dateien nennt ein Hinweis unter dem Verlauf. In der Blase bleiben die Anhänge sichtbar (Bild antippen: öffnet es groß), der Gesprächsverlauf des Assistenten behält nur die Dateinamen. Bilder von fremden Seiten und die Vorschau der Anhänge erlaubt die Content-Security-Policy (`img-src data: blob: https: http:`), als Rahmen nur die Video-Player (`frame-src https://www.youtube-nocookie.com https://player.vimeo.com https://www.dailymotion.com`), Skripte und Abrufe bleiben auf den Pi beschränkt |
| **Werkzeuge** | Alle Werkzeuge, die die KI aufrufen kann, nach Bereichen: Name, Beschreibung (so, wie das Sprachmodell sie sieht), Parameter, Marken **schaltet**/**planbar**. Mit „auch abgeschaltete zeigen“ erscheinen die Werkzeuge, die gerade fehlen, samt dem, was dafür in `config.yaml`/`.env` nötig ist (z. B. Home Assistant). Suchfeld filtert. Kommt aus `python -m assistent --werkzeuge` (eigener Prozess, nur lesen) |
| **Schnellzugriff** | Kacheln der Handy-App (`app.befehle`) bearbeiten: Titel, Symbol, **Satz an die KI** oder **Gerät direkt umschalten** (Licht/Schalter aus Home Assistant zur Auswahl), Reihenfolge, entfernen, hinzufügen; Vorschau wie in der App. Gespeichert wird mit „Speichern“ in der Leiste: nur der Block `app.befehle` in `config.yaml` (Kommentare bleiben, `config.yaml.vorher` als Sicherung), gilt **sofort, ohne Neustart**. „Standard wiederherstellen“ zeigt die Standard-Kacheln, „Speichern“ entfernt dann den Block |
| **Einstellungen** | **Wake Word** (Auswahl, Empfindlichkeit, eigenes `.onnx` hochladen) · **Spracherkennung** · **KI-Agent** (Claude oder eigener Server, Modell wählen) · **Stimme** (Piper, Phonon, eigener Server, Gradium, ElevenLabs; Probe hören) · **Regler** mit Kurzbeschreibung für alle Zahlen, Schalter und Auswahlen aus `config.yaml` ; unter „Websuche“ auch die **SearXNG-Adresse**, unter „Leuchten, Home Assistant, Bluetooth“ der Sensor für den **Stromverbrauch** (Kachel in der App, `strom.zaehler_sensor`) · **Musik vom NAS** (Freigabe, Benutzer, Passwort, Verbinden, Jetzt einlesen, Trennen, Probe abspielen; siehe [MUSIK.md](MUSIK.md)) |
| **WLAN** | aktuelle Verbindung, Netze suchen, verbinden **mit automatischem Rückfall** aufs alte Netz, Notfall-Hotspot an/aus |
| **Bluetooth** | Ausgabe wählen (USB/HDMI/Boxen), neue Box suchen und koppeln, Handy-Kopplung mit Countdown, Geräteliste (trennen/entfernen) |
| **System** | **Handy-App koppeln** (QR-Code und 6-stelliger Code, Liste gekoppelter Handys mit Entfernen), **Kleiner Prompt** (für kleine Modelle bei Aufträgen, `systemprompt_klein.txt`), **Systemprompt** bearbeiten (Vorlage mit Platzhaltern wie `{name}`; mit „Speichern“ unten nach `systemprompt.txt`, gilt ab der nächsten Frage ohne Neustart, Sicherung `systemprompt.txt.vorher`; „Eingebaute Vorlage“ stellt zurück; „Fertigen Systemprompt anzeigen“; läuft ein kleines Modell im Kompaktmodus, warnt die Karte, dass die Vorlage dort nicht gilt), `config.yaml` bearbeiten (wird vor dem Speichern geprüft, `config.yaml.vorher` als Sicherung), Schlüssel in `.env` (maskiert, je Schlüssel „Entfernen“), **Update einspielen** (ZIP), Pi neu starten |
| **Logs** | `journalctl -u assistent -u assistent-web` live (Server-Sent Events), Warnungen/Fehler farbig – also auch, was im Webinterface gedrückt und gespeichert wurde |

## Leiste unten: Speichern, Neustart, Start, Stopp

Unten auf jeder Seite steht eine feste Leiste. **„Speichern“ ist der einzige Speichern-Knopf** der ganzen Seite; daneben
**Neustart**, **Start** und **Stopp** für den Assistenten (Start/Stopp je nach Zustand ausgegraut) und was gerade
ungespeichert ist, z. B. „Ungespeichert: KI-Agent, 2 Regler, Schlüssel HA_TOKEN.“

Nichts wird sofort übernommen. Geänderte Karten werden markiert. „Speichern“ speichert alles nacheinander: zuerst eine
von Hand geänderte `config.yaml` (Reiter System), dann Regler, Wake Word, Spracherkennung, KI-Agent, Stimme,
Schnellzugriff und Schlüssel. Fehlende Wake Words und Stimmen werden dabei geladen, eigene Server und Gradium vorher
getestet. Danach wird **nachgeprüft**: Server und Seite lesen das Gespeicherte neu ein; was danach noch anders ist,
meldet die Leiste („Nach dem Speichern trotzdem noch anders: …“). Zum Schluss startet der Assistent **einmal** neu –
nur Schnellzugriff allein braucht keinen Neustart. Geht ein Teil nicht (Server aus, Download abgebrochen, ungültige
Adresse), steht der Grund auf der Seite; der Rest wird trotzdem gespeichert und das Fehlgeschlagene bleibt zum
Korrigieren stehen. Ungespeichertes geht auch beim Wechsel der Reiter nicht verloren; beim Schließen der Seite fragt
der Browser nach.

Schlüssel: neuen Wert eintippen oder „Entfernen“ drücken (leert das Feld; ein gespeicherter Schlüssel wird beim
Speichern aus `.env` gelöscht, „Behalten“ macht das rückgängig).

Die Regler kommen aus `assistent/web/regler.py` (Bereich, Schrittweite, Kurzbeschreibung). Sie schreiben nur die
eine Zeile in `config.yaml`, Kommentare bleiben stehen. Auswahlfelder zeigen immer den Wert, der in `config.yaml`
steht – auch einen selbst eingetragenen, den die Liste sonst nicht kennt.

## Log

Im Log (Reiter Logs oder `journalctl -u assistent -u assistent-web`) steht:

- beim Start, womit gearbeitet wird: `Einstellung Spracherkennung: Eigener Server → 192.168.100.30:8090, Modell …`,
  ebenso Gehirn, Sprachausgabe, Wake Word, Mikrofon, Aufnahme, Lautsprecher;
- je Frage: `STT …: 0.6s für 3.1s Ton`, `Gehirn …: erstes Wort nach …`, `Sprachausgabe <Engine → Rechner (IP)>, Stimme …`
  (bei Ausfall des Servers `Piper … (Reserve für Sprachserver)`) und eine Zeile
  `Zeiten: erster Ton 3.4s nach Ende der Aufnahme – Spracherkennung …, Gehirn bis zum ersten Wort …, …`;
- im Webinterface: `Web 192.168.100.5: <was gedrückt wurde>`, bei `config.yaml` jede geänderte Einstellung als
  `abschnitt.schluessel: alt → neu`, fehlgeschlagene Aktionen mit Grund. Passwörter und Schlüsselwerte nie.

## Wake Word und Stimme

- Wake Words: `alexa`, `hey_jarvis`, `hey_mycroft`, `hey_rhasspy` (openWakeWord, je ~1 MB) und eigene
  Modelle aus `modelle/`. Fehlende werden von GitHub geladen. Danach schreibt das Webinterface nur die eine
  Zeile in `config.yaml` (Kommentare bleiben) und startet den Assistenten neu.
- Stimmen: Katalog `voices.json` von Hugging Face (rhasspy/piper-voices, 1 Tag zwischengespeichert; ohne
  Internet eingebaute Liste). Download in `stimmen/` als `.part`, erst vollständig umbenannt.
  „Probe hören“ erzeugt die Probe auf dem Pi in einem kurzen eigenen Prozess (`assistent/web/probe.py`)
  und spielt sie im Browser – geht also auch offline, braucht aber kurz RAM.
- Auf dem CM4 keine `high`-Stimmen wählen (zu langsam).

## KI-Agent

- **Eigener Server** oder **Claude**. Die Modelle werden beim Server (`<url>/models`) bzw. bei Anthropic abgefragt;
  nicht gelistete Namen lassen sich über „Anderes Modell …“ eintragen.
- Speichern setzt `gehirn`, `lokal.modell`/`lokal.url` bzw. `claude.modell` in `config.yaml` (Kommentare bleiben,
  Sicherung `config.yaml.vorher`); der Assistent startet danach einmal neu.
- Eine neue Serveradresse wird auch gespeichert, wenn der Server gerade keine Modellliste liefert – das bisherige
  Modell bleibt dann gewählt (früher ging die Adresse in dem Fall still verloren).
- Für Claude muss `ANTHROPIC_API_KEY` unter Schlüssel eingetragen sein.

## Phonon

Unter „Stimme“ lässt sich statt Piper **Phonon** wählen. „Testen und übernehmen“ lädt das Modell, erzeugt in einem
eigenen Prozess einen Testsatz und stellt erst um, wenn das geklappt hat. Die Meldung nennt die Rechenzeit.

Einmalig nötig: auf huggingface.co/gradium/phonon-40m-de den Bedingungen zustimmen, im eigenen Konto unter
huggingface.co/settings/tokens ein Token (Read) anlegen und bei den Schlüsseln als `HF_TOKEN` eintragen. Das deutsche Modell steht unter CC BY-NC 4.0 (nur nicht-kommerziell).

**Ohne Token:** `config.json`, `tokenizer.json`, `model.q8.gguf` und `default-voice.safetensors` von der Modellseite im
Browser herunterladen und auf dem Pi nach `modelle/phonon-de/` legen. Liegen alle vier dort, werden sie genommen,
ohne Eintrag in `config.yaml`. Die Stimme lädt der Pi selbst aus dem frei zugänglichen Katalog `gradium/phonon-voices`.

## Stimme vom eigenen Server

„Eigener Server“ unter „Stimme“: Serveradresse eintragen (`http://<server>:8091/v1`), Stimme wählen, speichern – der
Server wird dabei getestet. Einrichtung des Servers: [SPRACHSERVER.md](SPRACHSERVER.md). Ist der Server aus, spricht Piper.

## Gradium Cloud

Dritte Wahl unter „Stimme“. Braucht `GRADIUM_API_KEY` bei den Schlüsseln. Jede Antwort geht als Text an Gradium und
verbraucht Guthaben (1 Guthabenpunkt je Zeichen). Ist die Cloud nicht erreichbar, spricht Piper.

## ElevenLabs Cloud

Vierte Wahl unter „Stimme“. Braucht `ELEVENLABS_API_KEY` bei den Schlüsseln (elevenlabs.io → Einstellungen → API-Keys).
Die Stimmenliste kommt aus deinem Konto. Beim Speichern wird die Stimme mit einem Testsatz geprüft; lehnt ElevenLabs sie
ab (z. B. Bibliotheksstimmen im Gratis-Tarif), steht dessen Meldung in der Karte. Jede Antwort geht als Text an
ElevenLabs und kostet Credits: mit `eleven_flash_v2_5` (Standard) 0,5 je Zeichen, im Log steht je Satz der Verbrauch
(`ElevenLabs: 12.5 Credits für 25 Zeichen`). Der Gratis-Tarif (10.000 Credits im Monat) ist nur nicht-kommerziell und
verlangt eine Namensnennung. Sind die Credits leer oder fehlt das Internet, spricht Piper (nach einem Fehler eine Minute
lang ohne neuen Versuch).

## Updates per ZIP

System → Update einspielen → `wohnzimmer-assistent.zip` (Ordner `wohnzimmer-assistent/` im ZIP, max. 50 MB).
Wie `unzip -o`, aber geschützt: `config.yaml`, `.env`, `systemprompt.txt`, `systemprompt_klein.txt`, `daten/`, `stimmen/`, `modelle/`,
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

`musik_einrichten.sh` legt zusätzlich `/etc/sudoers.d/assistent-musik` an: nur der root-eigene Einhäng-Helfer
`/usr/local/sbin/assistent-musik-einhaengen` (Freigabe für die Musik einhängen, aushängen, Status). Das Passwort
der Freigabe bekommt er über stdin, nicht auf der Befehlszeile.

## Sicherheit

Passwort mind. 7 Zeichen (scrypt-Hash in `daten/web_passwort`, ändern: `.venv/bin/python -m assistent.web --passwort`).
Sitzungs-Cookie `HttpOnly; SameSite=Strict`, 7 Tage. Schreibende Anfragen brauchen den Header `X-Assistent: 1`
(Schutz gegen fremde Seiten). Nach 10 Fehlversuchen pro Minute wird gesperrt. Nur HTTP – nicht ins Internet
freigeben. Mehr: [SICHERHEIT.md](SICHERHEIT.md).

## API

Die Schnittstellen der Verwaltung, der Handy-App und des Assistenten selbst stehen in [API.md](API.md).
