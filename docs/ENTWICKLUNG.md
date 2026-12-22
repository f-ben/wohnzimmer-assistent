# Entwicklung

## Umgebung am PC

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/pip install --no-deps openwakeword==0.6.0
.venv/bin/python -m pytest -q          # ~145 Tests, ca. 1 Minute, keine Hardware nötig
```

Unter Linux braucht `sounddevice` die Bibliothek PortAudio (`libportaudio2`) – nur zum Import; die Tests
ersetzen alle Audiogeräte. `--text` funktioniert auch am PC (Gehirn + Werkzeuge ohne Mikrofon).

## Tests

| Datei | Prüft |
|---|---|
| `test_logik.py` | Text fürs Vorlesen, SatzSplitter, Konfiguration, Timer, Werkzeuge |
| `test_ablauf.py` | Hauptschleife mit nachgebautem Mikro/STT/Gehirn: Wake Word, Halbduplex, Vorlauf, Nachfrage, Unterbrechen |
| `test_lokal.py` | lokales Gehirn (Streaming, Tool-Calls, Denkfilter), Vorab-Suche, `faktenfrage`, Websuche-Fallback, Uhrzeiten/Daten |
| `test_kleine_modelle.py` | andere/kleine Modelle: Werkzeuge als Text, Prüfung des Servers, Denkmodelle, Aufträge mit Erinnerung und Notweg, Kompaktmodus (große Modelle unverändert) |
| `test_lautsprecher.py` | Wiederverbinden, Wachhalten (nachgebautes sounddevice) |
| `test_waehrung.py` | Währungsfragen, Kursabfrage, kurzer erster Satz |
| `test_strom.py` | Schwellen-Check (Alexa-Port) und Prognose |
| `test_einkauf.py` | Einkaufsliste HA/lokal |
| `test_systemprompt.py` | Vorlage, Platzhalter, eigene Datei |
| `test_videos.py` | Video-Adressen erkennen, Videosuche, `video_zeigen`, Karte beim Lesen einer Video-Seite, Ereignis `videos`, CSP und Player im Web-Chat; Systemprompt im Webinterface bearbeiten |
| `test_rezept.py` | Zutaten auf Rezeptseiten finden, Rezept liegt den Suchtreffern bei |
| `test_werkzeug_uebersicht.py` | Reiter „Werkzeuge“: aktive/abgeschaltete Werkzeuge, Bereiche, Parameter |
| `test_bt.py` | Handy-Kopplung mit nachgebautem bluetoothctl |
| `test_audioweg.py` | PipeWire-Ausgaben, Box koppeln/wählen, Wachhund, Box per Sprache |
| `test_web.py` | echter HTTP-Server mit nachgebauten Systembefehlen: Anmeldung, API, Update-ZIP, WLAN-Rückfall |
| `test_modelle.py` | Wake Word/Stimme: Katalog, Download mit Fortschritt, YAML-Zeile setzen, Hochladen |

Prinzip: Alles, was Hardware oder Systemprogramme braucht, bekommt eine austauschbare Funktion/Klasse
(`run`, `oeffnen`, `ausfuehren`, Fake-Klassen in den Tests). **Jeder behobene Fehler bekommt einen Test.**

## Konventionen

- **Deutsch**: Bezeichner, Kommentare, Log-Meldungen, Oberfläche. Werkzeugnamen in `snake_case` ohne Umlaute.
- Python ≥ 3.11, `from __future__ import annotations`, Typen mit `|`.
- **Speicher sparen** (CM4 1 GB): schwere Pakete nur lazy importieren; das Webinterface nutzt nur die
  Standardbibliothek und importiert weder openWakeWord noch Piper.
- Neue Einstellung: Standardwert in `config.py` (`STANDARD`) **und** kommentiert in `config.example.yaml`
  **und** in `docs/KONFIGURATION.md`.
- Texte, die vorgelesen werden, sind kurz und ohne Anglizismen; Zahlen als Ziffern.
- Fehler aus Systemprogrammen in verständliche Sätze übersetzen (siehe `Audioweg._diagnose`).

## Eigenes Werkzeug

1. In `Werkzeuge.definitionen()` einen Eintrag (`name`, `description`, `input_schema`) – ggf. nur unter einer
   Bedingung (`if self.ha_aktiv:`).
2. Methode `_w_<name>(self, …)` → gibt `str` oder `dict` zurück (wird JSON).
3. Schaltet es etwas: Namen in `AKTIONEN` aufnehmen (beeinflusst das Nachfrage-Verhalten).
4. Darf es zeitversetzt laufen: in `PLANBARE_WERKZEUGE`.
5. Braucht das Modell eine Regel dazu: in `gehirn.py` (`SMARTHOME_HINWEIS` o. ä.). Kleine Modelle sehen es nur,
   wenn es in `WERKZEUG_GRUPPEN` steht (Kompaktmodus); eine Kurzregel gehört ggf. nach `KOMPAKT_REGELN`.
6. Dauert es lange: `self.zwischendurch("Moment …")` spricht sofort einen Satz.
7. Für den Reiter „Werkzeuge“ im Webinterface: Namen in `BEREICHE` (`werkzeuge.py`) eintragen, bei einer Bedingung
   auch in `BEDINGUNGEN` (ein Test schlägt fehl, wenn der Bereich fehlt).
8. Test schreiben.

## Paket bauen und ausliefern

```bash
cd ..   # Ordner über wohnzimmer-assistent/
zip -qr wohnzimmer-assistent.zip wohnzimmer-assistent \
  -x '*/__pycache__/*' '*/.pytest_cache/*' '*/.venv/*' '*/.git/*' \
     'wohnzimmer-assistent/daten/*' 'wohnzimmer-assistent/stimmen/*' 'wohnzimmer-assistent/modelle/*' \
     'wohnzimmer-assistent/systemprompt*.txt' 'wohnzimmer-assistent/config.yaml' 'wohnzimmer-assistent/.env' \
     'wohnzimmer-assistent/android/*'
```

Die Android-App (`android/`) gehört nicht ins Pi-Paket – siehe [ANDROID_APP.md](ANDROID_APP.md).

Das ZIP muss den Ordner `wohnzimmer-assistent/` enthalten (sonst lehnt das Webinterface es ab) und unter
50 MB bleiben. Einspielen: Webinterface → System → Update, oder `scp` + `unzip -o` + Dienste neu starten.

## Gehäuse (hardware/)

Parametrisch mit `manifold3d` + `trimesh`. Nach jeder Änderung `python gehaeuse.py`, dann **immer**
`python pruefen.py` (geschlossenes Netz, jede 0,2-mm-Schicht gefüllt = im Slicer massiv, nicht hohl) und
`python passung.py` (Kollisionen/Passungen). Siehe [../hardware/README.md](../hardware/README.md).
