"""Lädt config.yaml und .env und stellt Standardwerte bereit."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

BASIS = Path(__file__).resolve().parent.parent

STANDARD: dict = {
    "assistent": {
        "name": "Jarvis",
        "ort": "",
        "region": "",
        "land": "DE",
        "breitengrad": 51.16,
        "laengengrad": 10.45,
        "zeitzone": "Europe/Berlin",
        "persoenlichkeit": "Freundlich, locker, mit trockenem Humor. Du duzt die Leute im Haushalt.",
        "zusatz_regeln": "",                  # eigene Regeln, werden an den Systemprompt angehängt
        "systemprompt_datei": "systemprompt.txt",  # gibt es die Datei, ersetzt sie die eingebaute Vorlage
    },
    "audio": {
        "eingang": "default",
        "ausgang": "default",
        "eingangskanaele": 2,
        "kanal": 0,
        "ausgangskanaele": 1,
        "lautstaerke": 70,
        "mikro_verstaerkung": 1.0,
        "halbduplex": False,
        "system": "alsa",                  # alsa | pipewire (pipewire_einrichten.sh setzt das)
        "halbduplex_nachlauf_s": 0.2,
        "halbduplex_nachlauf_bt_s": 0.6,   # länger, wenn der Ton gerade an eine Bluetooth-Box geht
        "wachhalten": False,
    },
    "wakeword": {
        "modell": "hey_jarvis",
        "schwelle": 0.5,
        "vad_schwelle": 0.0,
        "unterbrechen": True,
    },
    "aufnahme": {
        "max_sekunden": 15,
        "stille_ende_ms": 800,
        "start_timeout_s": 5,
        "nachfrage_s": 5,
        "nachfrage_modus": "aus",
        "vad_aggressivitaet": 2,
    },
    "stt": {
        "anbieter": "groq",
        "modell": "",
        "url": "",
        "prompt": "",
        "lokal_modell": "small",
    },
    "gehirn": "claude",          # claude | lokal
    "lokal": {
        "url": "",               # z. B. http://192.168.100.20:8080/v1
        "modell": "",
        "max_tokens": 800,
        "timeout_s": 90,
        "verlauf_minuten": 5,
        "max_runden": 10,
        "extra": {},             # zusätzliche Felder für jede Anfrage, z. B. reasoning_effort
    },
    "claude": {
        "modell": "claude-haiku-5-5",
        "max_tokens": 1024,
        "verlauf_minuten": 5,
        "max_runden": 10,
        "websuche": True,
        "websuche_version": "web_search_20250305",
        "websuche_max": 3,
    },
    "tts": {
        "stimme": "de_DE-thorsten-medium",
        "tempo": 1.0,
        # vor dem Vorlesen ersetzen (ganze Wörter, Groß/klein egal)
        "aussprache": {"Showbiz": "Showgeschäft"},
    },
    "leds": {
        "aktiv": True,
        "helligkeit": 60,
    },
    "websuche": {
        # Eigene Websuche für das lokale Gehirn (Claude sucht über Anthropic)
        "anbieter": "duckduckgo",   # duckduckgo | searxng | aus
        "vorab": True,              # bei Fragen zu Personen, Daten, Zahlen immer erst suchen
        "searxng_url": "",
        "max_ergebnisse": 5,
        "region": "de-de",
        "seite_max_zeichen": 6000,
    },
    "bluetooth": {
        # Das Gerät als Bluetooth-Lautsprecher fürs Handy (bt_empfaenger.sh richtet es ein)
        "empfaenger": False,
        "name": "Wohnzimmer-Assistent",    # so erscheint es am Handy
        "kopplung_s": 120,                 # so lange ist es nach "Bluetooth koppeln" sichtbar
        "musik_pausieren": True,           # Musik vom Handy pausieren, solange der Assistent dran ist
    },
    "steuerung": {"port": 8766},           # interne Schnittstelle für das Webinterface (nur 127.0.0.1)
    "web": {
        "port": 8080,
        "hotspot": True,                   # ohne Netz nach einer Weile eigenes WLAN aufmachen
        "hotspot_nach_s": 180,
        "hotspot_ssid": "Assistent-Einrichtung",
        "hotspot_passwort": "assistent-einrichten",
    },
    "einkaufsliste": {
        "quelle": "auto",                    # auto = Home Assistant, wenn eingerichtet, sonst lokal | homeassistant | lokal
        "entity": "todo.shopping_list",      # To-do-Liste in Home Assistant
    },
    "pv": {
        # "Kann ich jetzt Wäsche waschen?" – Sensoren aus Home Assistant
        "modus": "schwelle",                 # schwelle = wie der Alexa-Skill | prognose = Sonnenprognose
        "ueberschuss_sensor": "",            # aktuelle Leistung am Netzzähler in W (oder kW)
        "vorzeichen": "bezug_positiv",       # bezug_positiv: + = Netzbezug, − = Einspeisung | einspeisung_positiv
        "pv_sensor": "",                     # optional: aktuelle PV-Leistung
        "speicher_sensor": "",               # optional: Ladestand des Speichers in %
        "mittel_minuten": 10,                # nur prognose: Mittelwert über so viele Minuten
        "wetter_entity": "",                 # nur schwelle: z. B. weather.forecast_home
        "schwelle_entity": "",               # nur schwelle: input_number für die Waschmaschine
        "flaechen": [{"kwp": 17, "neigung": 30, "ausrichtung": 0}],  # ausrichtung: 0 = Süd, -90 = Ost, 90 = West
        "geraete": {
            "waschmaschine": {"text": "die Waschmaschine", "schwelle_w": 1500, "kwh": 1.0, "stunden": 2.0, "spitze_w": 2000},
            "trockner": {"text": "den Trockner", "schwelle_w": 800, "kwh": 1.5, "stunden": 2.5, "spitze_w": 700},
            "spuelmaschine": {"text": "die Spülmaschine", "schwelle_w": 1500, "kwh": 1.0, "stunden": 3.0, "spitze_w": 2000},
        },
    },
    "homeassistant": {
        "url": "",
        "assist_agent": "conversation.home_assistant",
        "sprache": "de",
        "ssl_pruefen": True,
        "erlaubte_domains": [
            "light", "switch", "cover", "climate", "fan",
            "media_player", "scene", "script", "sensor", "binary_sensor",
        ],
    },
}

STT_STANDARD = {
    "groq": ("https://api.groq.com/openai/v1/audio/transcriptions", "whisper-large-v3-turbo", "GROQ_API_KEY"),
    "openai": ("https://api.openai.com/v1/audio/transcriptions", "gpt-4o-mini-transcribe", "OPENAI_API_KEY"),
}


def _mischen(basis: dict, neu: dict) -> dict:
    ergebnis = copy.deepcopy(basis)
    for schluessel, wert in (neu or {}).items():
        if isinstance(wert, dict) and isinstance(ergebnis.get(schluessel), dict):
            ergebnis[schluessel] = _mischen(ergebnis[schluessel], wert)
        else:
            ergebnis[schluessel] = wert
    return ergebnis


def yaml_laden(text: str, name: str = "config.yaml"):
    """Wie yaml.safe_load, aber doppelte Schlüssel fallen auf: YAML nimmt sonst stillschweigend den letzten,
    und z. B. ein zweiter "assistent:"-Block löscht den ersten komplett."""

    class Lader(yaml.SafeLoader):
        pass

    def mapping(lader, knoten, deep=False):
        gesehen = {}
        for k_knoten, _ in knoten.value:
            k = lader.construct_object(k_knoten, deep=deep)
            if k in gesehen:
                raise ValueError(f"{name}: '{k}' steht doppelt (Zeile {gesehen[k] + 1} und "
                                 f"{k_knoten.start_mark.line + 1}). Beide Blöcke zu einem zusammenfassen.")
            gesehen[k] = k_knoten.start_mark.line
        return lader.construct_mapping(knoten, deep=deep)

    Lader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    return yaml.load(text, Lader)


def laden(pfad: str | Path | None = None) -> dict:
    try:
        from dotenv import load_dotenv

        load_dotenv(BASIS / ".env")
    except ImportError:
        pass

    pfad = Path(pfad) if pfad else BASIS / "config.yaml"
    daten = {}
    if pfad.exists():
        daten = yaml_laden(pfad.read_text(encoding="utf-8"), str(pfad)) or {}
    cfg = _mischen(STANDARD, daten)

    stt = cfg["stt"]
    if stt["anbieter"] in STT_STANDARD:
        url, modell, env = STT_STANDARD[stt["anbieter"]]
        stt["url"] = stt["url"] or url
        stt["modell"] = stt["modell"] or modell
        stt["api_key"] = os.environ.get(env, "")

    cfg["homeassistant"]["token"] = os.environ.get("HA_TOKEN", "")
    cfg["basis_ordner"] = BASIS
    cfg["daten_ordner"] = BASIS / "daten"
    cfg["stimmen_ordner"] = BASIS / "stimmen"
    cfg["daten_ordner"].mkdir(exist_ok=True)
    return cfg
