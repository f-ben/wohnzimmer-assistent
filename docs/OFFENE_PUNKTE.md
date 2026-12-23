# Offene Punkte und Ideen

Stand: Dezember 2026. Nichts davon ist umgesetzt, sofern nicht anders vermerkt. Erledigtes steht ganz unten.

## Todo-Liste (Ben, 14.12.2026)

Die Nummern bleiben fest, auch wenn Punkte erledigt sind.

- **1.** a) ~~Musik von einem (entfernten) Dateisystem abspielen~~ – erledigt, siehe unten.
  b) Kalender anbinden – Google Calendar oder CalDAV?
- **2.** Spotify anbinden. *Zurückgestellt (Ben, 19.12.2026).* Plan dafür: go-librespot als Spotify-Connect-Lautsprecher
  (Premium nötig), Suche über die Spotify Web API mit eigener Entwickler-App; die Anmeldung braucht wegen der
  Rückleitungs-Regeln von Spotify den Umweg „Adresse aus dem Browser ins Webinterface kopieren“.
- **4.** Verwendete Bibliotheken und Werkzeuge auf kommerzielle Nutzbarkeit prüfen (Lizenzen).
- **5.** Home Assistant absichern, sodass z. B. die Heizung nicht per Sprache gesteuert werden kann. *Teilweise
  (23.12.2026): `climate` aus `homeassistant.erlaubte_domains` nehmen sperrt jetzt auch Sätze an Assist
  ([HOME_ASSISTANT.md](HOME_ASSISTANT.md)).*
- **26.** Anhänge in der App (umgesetzt am 20.12.2026, `docs/ANDROID_APP.md`): **auf dem Gerät noch nicht ausprobiert** –
  weder die Dateiauswahl noch Vollbild/„Öffnen mit“ noch ein echtes Foto an `Qwen4-35B-NVFP4`. Zu prüfen: versteht
  Basalt Bilder (sonst `app.anhaenge_bilder: false`), und `pypdf` auf dem Pi installieren (`pip install -r requirements.txt`)
  für PDFs.
- **23.** Wenn bei laufender Musik das Wake Word schlecht erkannt wird: PipeWire-Echounterdrückung
  (`module-echo-cancel`, WebRTC) einrichten. Sie rechnet alles, was der Pi selbst abspielt (Musik und Stimme), aus
  dem Mikrofon heraus. Vorher die Rechenlast auf dem CM4 messen. Klappt es, kann evtl. auch der Halbduplex-Betrieb
  entfallen.
- **25.** Lautstärke überarbeiten, sobald der FRS-Lautsprecher geliefert ist:
  a) Musik-Lautstärke in der App: eigener Regler im Reiter „Musik“ (so ist es jetzt) oder die Lautstärketasten bzw.
  der Regler von Android (dafür müsste die App eine Mediensitzung anmelden, die die Tasten an den Pi weitergibt)?
  b) Lautstärke allgemein prüfen: Stimme (`audio.lautstaerke`) und Musik (`musik.lautstaerke`, gleiche Kurve
  `Prozent^1,6`) im Verhältnis zueinander, Standardwerte und Schrittweite („lauter“/„leiser“) am neuen Lautsprecher
  einstellen.
- **26.** Musik dort abspielen, wo sie gestartet wurde. **Erst, wenn das Raumkonzept steht.**
  - aus dem Chat oder dem Reiter „Musik“ der App → auf dem Handy (Pi streamt vom NAS, App mit eigenem Player,
    Hintergrund und Sperrbildschirm-Steuerung)
  - aus dem Chat mit Raum („spiele Prodigy im Wohnzimmer“) → auf dem Lautsprecher in diesem Raum
  - per Wake Word am Gerät → auf dem Gerät selbst, aber trotzdem aus der App steuerbar (das wird knifflig:
    Befehle müssen an das Gerät gehen, auf dem die Musik gerade läuft)

  Stand jetzt (19.12.2026): Musik läuft immer auf dem Pi, egal von wo gestartet; der Reiter „Musik“ ist nur die
  Fernbedienung.
- **27.** Prüfen, ob es sinnvoll ist, die Musikdatenbank von der KI erstellen zu lassen: Ordner- und Dateinamen
  weichen ab und sind durcheinander.
  - Vorab-Notiz zum Vergleich: zuerst die Tags in den Dateien (ID3 usw., z. B. über `mutagen`), dann für Dateien
    ohne brauchbare Tags ein akustischer Fingerabdruck (AcoustID/MusicBrainz, wie bei MusicBrainz Picard) –
    beides ist verlässlicher als eine KI. Die KI nur für den Rest einsetzen, einmalig (auf Basalt statt dem Pi)
    und mit gespeichertem Ergebnis.
## Als Nächstes

- **Schalten über Home Assistant neu aufbauen (Version 2)**: Plan mit Messwerten in [PLAN_SCHALTEN.md](PLAN_SCHALTEN.md).
- **Bluetooth-Steuerung auf D-Bus umstellen** (`busctl` / `org.bluez` statt `bluetoothctl`), falls `bluetoothctl`
  im Betrieb abstürzt. Betroffen: `bt.py`, `audioweg.py` (Geräte, Kopplung, Verbinden, Info).

## Eigenes Wake Word „Hey Claude“

openWakeWord-Modelle lassen sich mit synthetischen Stimmen trainieren (offizielles Trainings-Notebook,
Piper-Stimmen für Beispielsätze, Negativ-Daten). Ergebnis `hey_claude.onnx` → im Webinterface hochladen.
Training braucht eine GPU (Colab oder eigener Rechner), nicht den Pi.

## Funktionen

- Lautstärke der Bluetooth-Box per Sprache über PipeWire (`wpctl set-volume`) statt nur Software-Pegel.
- Musik vom Handy (Bluetooth) per Sprache steuern (AVRCP: weiter, zurück) – Pause/Fortsetzen gibt es schon.
  Musik vom NAS lässt sich schon ganz steuern ([MUSIK.md](MUSIK.md)).
- Mehrere Räume / mehrere Geräte mit gemeinsamem Server.

## Dokumentation

- Die frühere Bauanleitung (Claude-Dokument) beschreibt noch Pi 5, Claude als Gehirn und ALSA.
  Aktuell sind die Dateien in `docs/`.

## Erledigt bzw. nicht mehr nötig

Umgesetzt am 19.12.2026 (Details in [ANDROID_APP.md](ANDROID_APP.md), „Nachträge vom 19.12.2026“; WireGuard und
Klingeln der Handy-Timer noch nicht auf dem echten Handy geprüft):

- **8.** Android-App: Nach einer Neuinstallation steht die Sprachausgabe auf „Remote“.
- **9.** Android-App: WireGuard-Tunnel ließ sich nicht mehr einschalten – der Einschaltbefehl wurde übersprungen,
  sobald die App den Tunnel schon einmal eingeschaltet hatte. Jetzt bei jedem Fehlversuch neu, Wartezeit 10 s.
- **10.** Android-App: Timer aus der App klingeln auf dem Handy statt auf der Bluetooth-Box (eigene Wecker; die
  Uhr-App von Android kann gestellte Timer nicht per App löschen). Löschen („Timer löschen/entfernen/abbrechen“),
  bei mehreren über die Dauer („10-Minuten-Timer löschen“) – auch im Wohnzimmer. Klingeldauer im Webinterface
  (`timer.klingeldauer_s`, Standard 10 Minuten); im Wohnzimmer stoppt das Wake Word das Piepen.
- **13.** Android-App, Schnellzugriff-Widget: Überschrift „Schnellzugriff“ entfernt.
- **15.** (Nachtrag) Android-App: Links in der Einkaufsliste sind in App und Widget anklickbar (Browser).
- **15.** (Nachtrag 2) Links im Chat der App anklickbar. „Setz den Link/die URL/die Adresse auf die Einkaufsliste“:
  Werkzeugbeschreibung erlaubt Links (Nemotron lehnte sie als „keine physischen Artikel“ ab), der Notweg nimmt den
  zuletzt genannten Link mit; gleiche Artikel mit Mengenangabe werden nicht mehr doppelt eingetragen.
- Prüfung vor jedem Werkzeugaufruf (alle Modelle): abgeschriebene Beispiele werden nicht ausgeführt (SmolLM3 dimmte
  die Küche statt des Büros), Link-Platzhalter auf der Einkaufsliste werden durch den echten Link ersetzt; eine
  übrig gebliebene `</tool_call>`-Marke wird nicht mehr angezeigt.
- **22.** Android-App, Einstellungen: Knopf „Log anzeigen“ (Log-API aus Punkt 21, mit Suche und Teilen).
- **1a.** Musik vom NAS (`\\192.168.100.250\public\Musik`, SMB): abspielen mit mpv, per Sprache steuern („nächstes
  Lied“, „das letzte Lied nochmal“, „lauter“ …), Reiter „Musik“ in der App, Freigabe und Zugangsdaten im Webinterface.
  Siehe [MUSIK.md](MUSIK.md). Noch nicht auf dem Pi geprüft: vorher einmal `bash musik_einrichten.sh`.

Laut Ben, Stand 20.12.2026:

- **0.** Offene Punkte aus den bisherigen Sitzungen abarbeiten. (Die übrigen Ideen in den Abschnitten oben bleiben
  als Ideensammlung stehen.)
- **3.** YouTube Music anbinden – **verworfen**. (Plan war: yt-dlp mit JavaScript-Laufzeit bzw. `ytmusicapi`,
  Wiedergabe mit mpv, Anmeldung über `cookies.txt`.)
- **24.** Ein-Klick-Installation: ein Skript richtet alles ein, auch Webinterface und Musik (`oneclickinstall.sh`).
- **29.** DuckDuckGo-Links repariert (21.12.2026): Treffer ohne vollständige Adresse (`/go/v1/…` aus dem ddgs-Modus
  `auto`) werden verworfen, dann fragt der Assistent die Reserve-Suchmaschinen; gilt auch für SearXNG-Treffer.
- **30.** Denken bei der Websuche geprüft (21.12.2026, Nemotron E4B, Qwen3.5-4B, Gemma 4 E4B, SmolLM3-3B; LFM ist
  nicht mehr auf dem Server): Mit Denken lasen Nemotron, Qwen und Gemma Seiten öfter selbst und fassten konkrete
  Fakten zusammen, beim Wetter fragten Nemotron und Gemma aber nach dem Standort, alles 2–5× langsamer. SmolLM3 schrieb
  seine Überlegungen in die Antwort. Details in `docs/GEHIRN_UND_WEBSUCHE.md` (Denken nur bei Websuche).
- **31.** Mittelweg gebaut (21.12.2026): `lokal.denken: websuche` – sonst aus, bei Websuche-Fragen und nach jeder
  Suche an. Auch im Webinterface (Einstellungen → KI-Agent → Denkphase).
- **32.** Folgefragen nach einer Websuche („verlink mir das erste Rezept“) – erledigt ohne Denkphase (21.12.2026):
  Die Adressen standen schon im Verlauf, aber der Systemprompt verbot sie („lies keine Adressen vor“). In App und
  Web-Chat gilt jetzt stattdessen `LINK_REGEL` (auf Nachfrage die vollständige Adresse aus den Suchergebnissen
  schreiben, nie eine erfinden); am Lautsprecher bleibt es beim Verbot.
- **33.** Denkphase über eine Einstellung (21.12.2026): nur noch `lokal.denken` (aus | an | auto | websuche); der
  Assistent schickt selbst `reasoning_effort` und `enable_thinking` passend dazu. Ein altes `reasoning_effort` in
  `lokal.extra` wird beim Laden übernommen.
- **28.** SmolLM3-3B gründlich getestet: über `tools` ignorierte es die Werkzeuge, mit den echten
  Werkzeugbeschreibungen über `xml_tools` und ohne Denkphase 23 von 24 richtig. Umgesetzt: `werkzeuge: vorlage`
  (automatisch erkannt), `denken: auto`, toleranter Leser für Aufrufe im Text.

Laut Ben, Stand 19.12.2026:

- **6.** Android: direkt mit dem Assistenten sprechen, ohne die App zu öffnen.
- **7.** Android-App, Chat: Lautsprecher-Symbol und Schalter bei höherem Eingabefeld.
- **11.** Bilder im Chat (anzeigen, im Netz suchen, zeichnen).
- **12.** Gehäuse kleiner bauen, kleinerer Lautsprecher.
- **14.** Kleinere Modelle testen: Ersatzweg „Werkzeuge als Text“, Kompaktmodus für kleine Modelle, Erinnerung
  und Notweg bei Aufträgen ohne Werkzeugaufruf – siehe
  [GEHIRN_UND_WEBSUCHE.md](GEHIRN_UND_WEBSUCHE.md#andere-und-kleine-modelle). Geprüft mit SmolLM3-3B,
  Nemotron-3.5-Bolt-E4B, Qwen2.5-1.5B, LFM2.5-24B. Ergebnis: Die App ist der Rahmen; ab etwa 3 Mrd. Parametern
  klappt es zuverlässig, darunter nur mit dem Notweg.
- **15.** Bilder und Links im Chat (z. B. Rezept suchen und den Link auf die Einkaufsliste setzen).
- **16.** Webinterface: „Speichern“ auf der Einstellungsseite speicherte nicht (KI-Server nach Neustart zurückgesetzt).
- **17.** Webinterface: feste Leiste Speichern – Neustart – Start – Stopp, ein einziger Speichern-Knopf.
- **18.** Webinterface: API-Schlüssel löschen können.
- **19.** Webinterface, Übersicht: drei Kacheln gleich hoch, darunter ein Chatfenster.
- **20.** Webinterface: SearXNG-URL einstellbar.
- **21.** API ausgebaut, Log über die API abrufbar.
- Geschwindigkeit: Schaltbefehle direkt an Home Assistant (siehe [GESCHWINDIGKEIT.md](GESCHWINDIGKEIT.md)).
- SearXNG auf dem Server eingerichtet.
- Eigene Handy-App zum Abhaken der Einkaufsliste.
- Nicht nötig: Kühlkörper aufs CM4, RAM im Betrieb messen.
- Mikrofone bestellt: reSpeaker XVF3800 (Code und Gehäuse vorbereitet) und INMP441 über I²S
  (Plan: Overlay `dtoverlay=googlevoicehat-soundcard` o. ä., ALSA-Gerät mit 16/32-Bit-Umrechnung, Kanalwahl,
  weiterhin Halbduplex; noch nicht umgesetzt).
