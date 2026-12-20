"""Regler fürs Webinterface: jede einstellbare Zahl, jeder Schalter und jede kleine Auswahl aus config.yaml mit
Kurzbeschreibung. Gespeichert wird zeilenweise in config.yaml (Kommentare bleiben stehen)."""
from __future__ import annotations

import math
import re

ADRESSE = re.compile(r"^https?://[^\s\"'#]+$")
SENSOR = re.compile(r"^sensor\.[a-z0-9_]{1,100}$")

# art: zahl (min, max, schritt, einheit) | schalter | auswahl (optionen: [(wert, titel), …])
#      | adresse (Textfeld für eine http(s)-Adresse, leer erlaubt; platzhalter)
#      | sensor (Textfeld für einen Home-Assistant-Sensor „sensor.…“, leer erlaubt; platzhalter)
GRUPPEN: list[dict] = [
    {"titel": "Lautsprecher und Mikrofon", "regler": [
        {"schluessel": "audio.lautstaerke", "titel": "Lautstärke", "art": "zahl", "min": 0, "max": 100, "schritt": 5,
         "einheit": "%", "text": "Grundlautstärke beim Start. Per Sprache lässt sie sich jederzeit ändern."},
        {"schluessel": "audio.mikro_verstaerkung", "titel": "Mikrofon-Verstärkung", "art": "zahl", "min": 0.5,
         "max": 8, "schritt": 0.1, "einheit": "×", "text": "Hebt leise Mikrofone digital an. Zu hoch: Rauschen "
         "und mehr Fehlauslöser. Den Pegel siehst du in der Übersicht."},
        {"schluessel": "audio.halbduplex", "titel": "Halbduplex", "art": "schalter",
         "text": "Mikrofon ist taub, solange der Assistent spricht. Für Mikrofone ohne Echounterdrückung."},
        {"schluessel": "audio.halbduplex_nachlauf_s", "titel": "Nachlauf nach dem Sprechen", "art": "zahl",
         "min": 0, "max": 1.5, "schritt": 0.05, "einheit": "s",
         "text": "So lange bleibt das Mikrofon nach dem letzten Ton noch taub (nur Halbduplex)."},
        {"schluessel": "audio.halbduplex_nachlauf_bt_s", "titel": "Nachlauf bei Bluetooth-Box", "art": "zahl",
         "min": 0, "max": 2, "schritt": 0.05, "einheit": "s",
         "text": "Wie oben, wenn der Ton über Bluetooth läuft (das hängt etwas nach)."},
        {"schluessel": "audio.wachhalten", "titel": "Lautsprecher wachhalten", "art": "schalter",
         "text": "Spielt im Leerlauf Stille, damit eine Box nicht einschläft und kein Satzanfang verloren geht."},
    ]},
    {"titel": "Wake Word", "regler": [
        {"schluessel": "wakeword.vad_schwelle", "titel": "Nur bei Sprache auslösen", "art": "zahl", "min": 0,
         "max": 1, "schritt": 0.05, "text": "0 = aus. Z. B. 0,5: Das Wake Word zählt nur, wenn gleichzeitig "
         "Sprache erkannt wird – hilft gegen Fernseher."},
        {"schluessel": "wakeword.unterbrechen", "titel": "Unterbrechen erlaubt", "art": "schalter",
         "text": "Das Wake Word stoppt eine laufende Antwort."},
    ]},
    {"titel": "Aufnahme", "regler": [
        {"schluessel": "aufnahme.stille_ende_ms", "titel": "Ende nach Stille", "art": "zahl", "min": 300,
         "max": 2000, "schritt": 50, "einheit": "ms", "text": "So lange Stille, bis die Frage als fertig gilt. "
         "Kürzer = schnellere Antwort, aber wer Pausen macht, wird abgeschnitten."},
        {"schluessel": "aufnahme.vorab_erkennung_ms", "titel": "Spracherkennung vorab starten", "art": "zahl",
         "min": 0, "max": 1000, "schritt": 50, "einheit": "ms", "text": "Schon nach so viel Stille wird die Aufnahme "
         "erkannt, während noch aufs Ende gewartet wird. Spart fast die ganze Erkennungszeit. 0 = aus. Nur für "
         "Spracherkennung auf einem Server oder in der Cloud."},
        {"schluessel": "aufnahme.verstanden_ton", "titel": "„Verstanden“-Ton", "art": "schalter",
         "text": "Leiser kurzer Ton, sobald die Frage aufgenommen ist – man hört sofort, dass es weitergeht."},
        {"schluessel": "aufnahme.max_sekunden", "titel": "Längste Frage", "art": "zahl", "min": 5, "max": 30,
         "schritt": 1, "einheit": "s", "text": "Danach wird die Aufnahme beendet, auch wenn noch gesprochen wird."},
        {"schluessel": "aufnahme.start_timeout_s", "titel": "Warten nach dem Wake Word", "art": "zahl", "min": 2,
         "max": 15, "schritt": 1, "einheit": "s", "text": "Kommt so lange keine Sprache, geht das Mikrofon wieder zu."},
        {"schluessel": "aufnahme.vad_aggressivitaet", "titel": "Geräuschfilter", "art": "zahl", "min": 0, "max": 3,
         "schritt": 1, "text": "0–3: höher filtert Geräusche stärker, schluckt aber auch leise Sprache."},
        {"schluessel": "aufnahme.nachfrage_modus", "titel": "Ohne Wake Word weiter zuhören", "art": "auswahl",
         "optionen": [["aus", "nie"], ["frage", "nur nach Rückfragen"], ["aktion", "außer nach ausgeführten Befehlen"],
                      ["immer", "nach jeder Antwort"]],
         "text": "Ob nach einer Antwort kurz weiter zugehört wird, damit du ohne Wake Word nachfragen kannst."},
        {"schluessel": "aufnahme.nachfrage_s", "titel": "Nachfrage-Fenster", "art": "zahl", "min": 0, "max": 15,
         "schritt": 1, "einheit": "s", "text": "So lange wird nach einer Antwort weiter zugehört (0 = aus)."},
    ]},
    {"titel": "Stimme", "regler": [
        {"schluessel": "tts.tempo", "titel": "Sprechtempo", "art": "zahl", "min": 0.6, "max": 1.6, "schritt": 0.05,
         "einheit": "×", "text": "Über 1 schneller, unter 1 langsamer. Wirkt nur bei Piper."},
        {"schluessel": "tts.phonon_threads", "titel": "Rechenkerne für Phonon", "art": "zahl", "min": 1, "max": 4,
         "schritt": 1, "text": "Nur für Phonon auf dem Pi. Mehr Kerne = schneller, aber der Pi hat dann weniger "
         "Luft fürs Zuhören."},
        {"schluessel": "tts.server_strom", "titel": "Stimme vom Server als Strom", "art": "schalter",
         "text": "Der Satz beginnt, sobald der Server die ersten Stücke gerechnet hat. Nur bei „Eigener Server“. "
         "Ausschalten, falls es mitten im Satz hakt."},
    ]},
    {"titel": "Websuche (eigener Server)", "regler": [
        {"schluessel": "websuche.anbieter", "titel": "Suchmaschine", "art": "auswahl",
         "optionen": [["duckduckgo", "DuckDuckGo"], ["searxng", "SearXNG"],
                      ["searxng, duckduckgo", "SearXNG, sonst DuckDuckGo"], ["aus", "aus"]],
         "text": "Womit der KI-Agent auf dem eigenen Server im Netz sucht."},
        {"schluessel": "websuche.searxng_url", "titel": "SearXNG-Adresse", "art": "adresse",
         "platzhalter": "http://192.168.1.10:8888", "text": "Adresse deiner SearXNG-Suchmaschine im Heimnetz. "
         "Dort muss das Format json erlaubt sein. Leer = SearXNG wird übersprungen."},
        {"schluessel": "websuche.vorab", "titel": "Vorab suchen", "art": "schalter",
         "text": "Bei Fragen zu Personen, Daten und Zahlen immer erst suchen, statt dem Modellwissen zu trauen."},
        {"schluessel": "websuche.max_ergebnisse", "titel": "Treffer", "art": "zahl", "min": 1, "max": 10,
         "schritt": 1, "text": "So viele Suchtreffer bekommt der KI-Agent."},
        {"schluessel": "websuche.seite_max_zeichen", "titel": "Länge gelesener Seiten", "art": "zahl", "min": 1000,
         "max": 20000, "schritt": 500, "einheit": "Zeichen",
         "text": "So viel Text einer Webseite liest er höchstens. Mehr = gründlicher, aber langsamer."},
    ]},
    {"titel": "KI-Agent: eigener Server", "regler": [
        {"schluessel": "lokal.max_tokens", "titel": "Längste Antwort", "art": "zahl", "min": 100, "max": 4000,
         "schritt": 50, "einheit": "Token", "text": "Obergrenze für die Antwortlänge."},
        {"schluessel": "lokal.verlauf_minuten", "titel": "Gedächtnis", "art": "zahl", "min": 0, "max": 60,
         "schritt": 1, "einheit": "min", "text": "So lange erinnert er sich an das bisherige Gespräch."},
        {"schluessel": "lokal.max_runden", "titel": "Gesprächsrunden im Gedächtnis", "art": "zahl", "min": 1,
         "max": 30, "schritt": 1, "text": "Mehr Runden = mehr Zusammenhang, aber längere Anfragen."},
        {"schluessel": "lokal.timeout_s", "titel": "Wartezeit auf den Server", "art": "zahl", "min": 10, "max": 300,
         "schritt": 5, "einheit": "s", "text": "Antwortet der Server so lange nicht, gibt es eine Fehlermeldung."},
        {"schluessel": "lokal.denken", "titel": "Denkphase", "art": "auswahl",
         "optionen": [["auto", "automatisch (bei kleinen Modellen aus)"], ["aus", "aus (schnell)"],
                      ["an", "immer (langsamer, gründlicher)"], ["websuche", "nur bei Websuche (bessere Zusammenfassungen)"]],
         "text": "Ob das Modell vor der Antwort „nachdenkt“. Kostet Zeit; kleine Modelle treffen ohne sie die Werkzeuge "
                 "besser. Die passenden Felder für den Server (reasoning_effort, enable_thinking) schickt der Assistent selbst."},
        {"schluessel": "lokal.werkzeuge", "titel": "Werkzeuge ans Modell", "art": "auswahl",
         "optionen": [["auto", "automatisch erkennen"], ["nativ", "als Werkzeugliste (tools)"],
                      ["vorlage", "über die Modellvorlage (z. B. SmolLM3)"], ["text", "als Text im Systemprompt"]],
         "text": "Wie Licht, Timer, Musik & Co. beim Modell ankommen. Automatisch prüft der Assistent beim Start, was "
                 "der Server kann – nur ändern, wenn das Log etwas anderes nahelegt."},
    ]},
    {"titel": "KI-Agent: OpenAI", "regler": [
        {"schluessel": "openai.max_tokens", "titel": "Längste Antwort", "art": "zahl", "min": 100, "max": 4000,
         "schritt": 50, "einheit": "Token", "text": "Obergrenze für die Antwortlänge. Bei Denkmodellen zählt das "
         "Nachdenken mit – ist der Wert zu klein, kommt gar keine Antwort."},
        {"schluessel": "openai.verlauf_minuten", "titel": "Gedächtnis", "art": "zahl", "min": 0, "max": 60,
         "schritt": 1, "einheit": "min", "text": "So lange erinnert er sich an das bisherige Gespräch."},
        {"schluessel": "openai.max_runden", "titel": "Gesprächsrunden im Gedächtnis", "art": "zahl", "min": 1,
         "max": 30, "schritt": 1, "text": "Mehr Runden = mehr Zusammenhang, aber teurere Anfragen."},
        {"schluessel": "openai.timeout_s", "titel": "Wartezeit auf OpenAI", "art": "zahl", "min": 10, "max": 300,
         "schritt": 5, "einheit": "s", "text": "Antwortet OpenAI so lange nicht, gibt es eine Fehlermeldung."},
    ]},
    {"titel": "KI-Agent: Claude", "regler": [
        {"schluessel": "claude.max_tokens", "titel": "Längste Antwort", "art": "zahl", "min": 64, "max": 4096,
         "schritt": 64, "einheit": "Token", "text": "Obergrenze für die Antwortlänge."},
        {"schluessel": "claude.verlauf_minuten", "titel": "Gedächtnis", "art": "zahl", "min": 0, "max": 60,
         "schritt": 1, "einheit": "min", "text": "So lange erinnert er sich an das bisherige Gespräch."},
        {"schluessel": "claude.max_runden", "titel": "Gesprächsrunden im Gedächtnis", "art": "zahl", "min": 1,
         "max": 30, "schritt": 1, "text": "Mehr Runden = mehr Zusammenhang, aber teurere Anfragen."},
        {"schluessel": "claude.websuche", "titel": "Websuche von Anthropic", "art": "schalter",
         "text": "Claude darf selbst im Netz suchen (kostet je Suche etwa 1 Cent)."},
        {"schluessel": "claude.websuche_max", "titel": "Suchen pro Frage", "art": "zahl", "min": 1, "max": 10,
         "schritt": 1, "text": "Höchstens so viele Websuchen pro Frage."},
    ]},
    {"titel": "Leuchten, Home Assistant, Bluetooth", "regler": [
        {"schluessel": "leds.aktiv", "titel": "LEDs", "art": "schalter", "text": "Leuchtring an oder aus."},
        {"schluessel": "leds.helligkeit", "titel": "LED-Helligkeit", "art": "zahl", "min": 0, "max": 100,
         "schritt": 5, "einheit": "%", "text": "Helligkeit des Leuchtrings."},
        {"schluessel": "homeassistant.bestaetigung", "titel": "Nach dem Schalten", "art": "auswahl",
         "optionen": [["ton", "nur kurzer Ton"], ["sprache", "Antwort sprechen"]],
         "text": "Was nach einem erfolgreichen Befehl an Home Assistant kommt."},
        {"schluessel": "strom.zaehler_sensor", "titel": "Stromverbrauch", "art": "sensor",
         "platzhalter": "sensor.zahler_411_kpl_leistung", "text": "Leistungssensor des Netzzählers in Home Assistant "
         "(Bezug bzw. Einspeisung). Die App zeigt ihn in der Kachel „Stromverbrauch“, „Kann ich jetzt Wäsche "
         "waschen?“ rechnet damit. Leer = nicht eingerichtet."},
        {"schluessel": "einkaufsliste.quelle", "titel": "Einkaufsliste", "art": "auswahl",
         "optionen": [["auto", "automatisch"], ["homeassistant", "Home Assistant"], ["lokal", "auf dem Pi"]],
         "text": "Wo die Einkaufsliste liegt. Automatisch = Home Assistant, wenn eingerichtet."},
        {"schluessel": "bluetooth.musik_pausieren", "titel": "Handy-Musik pausieren", "art": "schalter",
         "text": "Musik vom Handy pausiert, solange der Assistent zuhört oder spricht."},
        {"schluessel": "bluetooth.kopplung_s", "titel": "Sichtbar zum Koppeln", "art": "zahl", "min": 30,
         "max": 600, "schritt": 30, "einheit": "s", "text": "So lange ist er nach „Bluetooth koppeln“ sichtbar."},
    ]},
    {"titel": "Musik", "regler": [
        {"schluessel": "musik.beim_sprechen", "titel": "Während der Assistent dran ist", "art": "auswahl",
         "optionen": [["pausieren", "Musik pausieren"], ["leiser", "Musik leiser"], ["aus", "weiterspielen"]],
         "text": "Was die Musik vom NAS macht, solange der Assistent zuhört oder spricht. Pausieren hilft der "
         "Spracherkennung am meisten."},
        {"schluessel": "musik.leiser_prozent", "titel": "So leise beim Sprechen", "art": "zahl", "min": 0,
         "max": 80, "schritt": 5, "einheit": "%", "text": "Nur bei „Musik leiser“: so viel der Lautstärke bleibt."},
        {"schluessel": "musik.lautstaerke", "titel": "Start-Lautstärke der Musik", "art": "zahl", "min": 5,
         "max": 100, "schritt": 5, "einheit": "%", "text": "Gilt, bis per Sprache oder App „lauter“/„leiser“ "
         "gesagt wird – danach merkt sich der Pi die zuletzt gewählte."},
        {"schluessel": "musik.schritt", "titel": "Schritt für lauter/leiser", "art": "zahl", "min": 2, "max": 25,
         "schritt": 1, "einheit": "%", "text": "Um so viel ändert „lauter“ oder „leiser“ die Musik."},
        {"schluessel": "musik.einlesen_stunden", "titel": "Sammlung neu einlesen", "art": "zahl", "min": 0,
         "max": 168, "schritt": 1, "einheit": "h", "text": "So oft schaut der Pi nach neuen Liedern (0 = nur über "
         "den Knopf „Jetzt einlesen“)."},
    ]},
    {"titel": "Timer", "regler": [
        {"schluessel": "timer.klingeldauer_s", "titel": "Klingeldauer", "art": "zahl", "min": 5, "max": 3600,
         "schritt": 5, "einheit": "s", "text": "So lange piept ein abgelaufener Timer, wenn ihn niemand stoppt – im "
         "Wohnzimmer und auf dem Handy. Im Wohnzimmer stoppt ihn das Wake Word, auf dem Handy der Knopf „Stopp“. "
         "Standard: 600 s (10 Minuten)."},
    ]},
    {"titel": "Netz", "regler": [
        {"schluessel": "web.hotspot", "titel": "Notfall-Hotspot", "art": "schalter",
         "text": "Ohne bekanntes WLAN nach einer Weile ein eigenes WLAN zum Einrichten öffnen."},
        {"schluessel": "web.hotspot_nach_s", "titel": "Hotspot nach", "art": "zahl", "min": 60, "max": 900,
         "schritt": 30, "einheit": "s", "text": "So lange ohne WLAN, bis der Hotspot startet."},
    ]},
]

ALLE = {r["schluessel"]: r for g in GRUPPEN for r in g["regler"]}


def _lesen(cfg: dict, schluessel: str):
    abschnitt, name = schluessel.split(".", 1)
    return (cfg.get(abschnitt) or {}).get(name)


def _mit_wert(r: dict, wert) -> dict:
    """Regler samt aktuellem Wert. Ein selbst eingetragener Auswahlwert kommt als eigener Eintrag dazu – sonst zeigt
    der Browser den ersten an und überschreibt damit beim Speichern den echten."""
    if r["art"] == "auswahl" and wert not in [o[0] for o in r["optionen"]]:
        return dict(r, wert=wert, optionen=r["optionen"] + [[wert, str(wert)]])
    if r["art"] in ("adresse", "sensor"):
        return dict(r, wert=str(wert or ""))
    return dict(r, wert=wert)


def uebersicht(cfg: dict) -> dict:
    """Alle Regler mit dem aktuellen Wert (config.yaml gemischt mit den Standardwerten)."""
    return {"gruppen": [{"titel": g["titel"], "regler": [_mit_wert(r, _lesen(cfg, r["schluessel"])) for r in g["regler"]]}
                        for g in GRUPPEN]}


def pruefen(schluessel: str, wert):
    """→ (Wert im richtigen Typ, Fehler)."""
    r = ALLE.get(schluessel)
    if r is None:
        return None, f"Unbekannte Einstellung: {schluessel}"
    if r["art"] == "schalter":
        if not isinstance(wert, bool):
            return None, f"{r['titel']}: an oder aus erwartet"
        return wert, ""
    if r["art"] == "adresse":
        if not isinstance(wert, str) or len(wert) > 300:
            return None, f"{r['titel']}: Text erwartet"
        wert = wert.strip()
        if wert and not ADRESSE.match(wert):
            return None, f"{r['titel']}: muss mit http:// oder https:// beginnen, ohne Leerzeichen"
        return wert, ""
    if r["art"] == "sensor":
        if not isinstance(wert, str) or len(wert) > 200:
            return None, f"{r['titel']}: Text erwartet"
        wert = wert.strip().lower()
        if wert and not SENSOR.match(wert):
            return None, f"{r['titel']}: muss „sensor.…“ heißen (nur Kleinbuchstaben, Ziffern, _)"
        return wert, ""
    if r["art"] == "auswahl":
        erlaubt = [o[0] for o in r["optionen"]]
        if wert not in erlaubt:
            return None, f"{r['titel']}: nur {', '.join(erlaubt)}"
        return wert, ""
    try:
        zahl = float(wert)
    except (TypeError, ValueError):
        return None, f"{r['titel']}: Zahl erwartet"
    if not math.isfinite(zahl) or not r["min"] <= zahl <= r["max"]:
        return None, f"{r['titel']}: erlaubt sind {r['min']} bis {r['max']}"
    ganz = all(float(x).is_integer() for x in (r["min"], r["max"], r["schritt"]))
    return (int(round(zahl)) if ganz else round(zahl, 3)), ""


def speichern(text: str, werte: dict) -> tuple[str, list[str], list[str]]:
    """Setzt die Werte in den config.yaml-Text. → (neuer Text, Fehler, gesetzte Schlüssel)"""
    from .modelle import yaml_wert_setzen

    fehler, gesetzt = [], []
    for schluessel, wert in (werte or {}).items():
        neu, f = pruefen(str(schluessel), wert)
        if f:
            fehler.append(f)
            continue
        abschnitt, name = str(schluessel).split(".", 1)
        text = yaml_wert_setzen(text, abschnitt, name, neu)
        gesetzt.append(schluessel)
    return text, fehler, gesetzt
