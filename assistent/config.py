"""Lädt config.yaml und .env und stellt Standardwerte bereit."""
from __future__ import annotations

import copy
import logging
import os
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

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
        "systemprompt_klein_datei": "systemprompt_klein.txt",  # dasselbe für den kurzen Prompt kleiner Modelle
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
        "stille_ende_ms": 600,
        "vorab_erkennung_ms": 300,   # schon nach so viel Stille die Spracherkennung starten (0 = aus)
        "verstanden_ton": True,      # kurzer Ton, sobald die Aufnahme fertig ist
        "start_timeout_s": 5,
        "nachfrage_s": 5,
        "nachfrage_modus": "aus",
        "vad_aggressivitaet": 2,
    },
    "stt": {
        "anbieter": "groq",      # groq | openai | server (eigener Rechner) | vosk | lokal (beide auf dem Pi)
        "server_url": "",        # nur server: z. B. http://192.168.100.100:8090/v1
        "server_modell": "",     # nur server: falls er einen Modellnamen verlangt
        "modell": "",
        "url": "",
        "prompt": "",
        "lokal_modell": "small",
    },
    "gehirn": "claude",          # claude | lokal | openai
    "openai": {                  # nur für gehirn: openai (OPENAI_API_KEY in .env)
        "url": "https://api.openai.com/v1",
        "modell": "gpt-4.1-mini",
        "max_tokens": 800,       # als max_completion_tokens geschickt (zählt bei Denkmodellen das Denken mit)
        "timeout_s": 60,
        "verlauf_minuten": 5,
        "max_runden": 10,
        "extra": {},             # zusätzliche Felder für jede Anfrage, z. B. reasoning_effort bei Denkmodellen
    },
    "lokal": {
        "url": "",               # z. B. http://192.168.100.20:8080/v1
        "modell": "",
        "max_tokens": 800,
        "timeout_s": 90,
        "verlauf_minuten": 5,
        "max_runden": 10,
        "extra": {},             # zusätzliche Felder für jede Anfrage (Sonderfälle; die Denkphase steuert "denken")
        # auto | nativ | vorlage | text – wie die Werkzeuge ans Modell gehen. auto prüft beim Start: erst "tools",
        # dann ein Feld der Modellvorlage (vorlage_felder), sonst als Text im Systemprompt
        "werkzeuge": "auto",
        "vorlage_felder": ["xml_tools"],   # vorlage: so heißt das Werkzeug-Feld in der Vorlage (SmolLM3: xml_tools)
        "kompakt": "auto",       # auto | true | false – kurzer Systemprompt (kleine Modelle)
        "kompakt_bis_b": 8,      # auto: Kompaktmodus bis zu so vielen Mrd. Parametern (laut Modellname, z. B. "3B")
        "werkzeug_filter": False,   # True: im Kompaktmodus nur Werkzeuge anbieten, deren Schlagwort in der Frage steht
        "denken": "auto",        # auto | an | aus | websuche – die einzige Einstellung für die Denkphase;
                                 # auto: bei kleinen Modellen aus, sonst wie der Server will; websuche: nur bei
                                 # Websuche-Fragen und beim Lesen der Treffer (Felder schickt das Gehirn selbst)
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
        "engine": "piper",                  # piper | phonon | server (Phonon im Heimnetz) | gradium | elevenlabs
        "elevenlabs_stimme": "21m00Tcm4TlvDq8ikWAM",   # Rachel (Standardstimme von ElevenLabs); Auswahl im Webinterface
        "elevenlabs_modell": "eleven_flash_v2_5",      # schnell und günstig (0,5 Credit je Zeichen); eleven_multilingual_v2 klingt voller
        "elevenlabs_url": "https://api.elevenlabs.io",
        "server_url": "",                   # nur server: z. B. http://192.168.100.30:8091/v1 (siehe stt_server/)
        "gradium_stimme": "MxhgvuHuUER7qjmL",   # Jule
        "gradium_url": "https://api.gradium.ai/api",
        "stimme": "de_DE-thorsten-medium",  # Piper-Stimme
        "phonon_stimme": "Henrik",
        "phonon_modell": "hf://gradium/phonon-40m-de",
        "phonon_threads": 2,
        "server_strom": True,               # nur server: Ton stückweise holen, der Satz beginnt früher
        "fuellsatz": "Moment, ich schau nach.",   # bei Websuchen sofort gesprochen ("" = aus)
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
    "musik": {
        # Musik vom NAS (docs/MUSIK.md). Einmalig auf dem Pi: bash musik_einrichten.sh; dann im Webinterface.
        "aktiv": True,
        "freigabe": "",                    # z. B. //192.168.100.250/public/Musik (\\server\freigabe geht auch)
        "benutzer": "",                    # leer = als Gast; das Passwort kennt nur der Pi (/etc/assistent)
        "smb_optionen": "",                # nur bei alten NAS nötig, z. B. vers=1.0
        "ordner": "/mnt/musik",            # hier wird die Freigabe eingehängt (oder ein lokaler Ordner)
        "lautstaerke": 60,                 # Start-Lautstärke der Musik in % (gleiche Kurve wie audio.lautstaerke;
                                           # danach gilt die zuletzt gesagte, daten/musik.json)
        "schritt": 10,                     # „lauter“/„leiser“ um so viele Prozentpunkte
        "beim_sprechen": "pausieren",      # pausieren | leiser | aus – solange der Assistent zuhört/spricht
        "leiser_prozent": 30,              # nur leiser: so viel Prozent der Lautstärke bleiben
        "einlesen_stunden": 1,             # Sammlung so oft neu einlesen, nur Neues/Geändertes (0 = nur per Knopf)
        "max_titel": 500,                  # höchstens so viele Titel in einer Abspielliste
        "mpv_optionen": [],                # zusätzliche Optionen für mpv, z. B. ["--replaygain=album"]
    },
    "timer": {
        # So lange piept ein abgelaufener Timer (Wohnzimmer und Handy-App), wenn ihn niemand stoppt.
        # Im Wohnzimmer stoppt ihn das Wake Word, auf dem Handy der Knopf „Stopp“ in der Benachrichtigung.
        "klingeldauer_s": 600,
    },
    "steuerung": {"port": 8766},           # interne Schnittstelle für das Webinterface (nur 127.0.0.1)
    "app": {
        # Android-App (docs/ANDROID_APP.md). Koppeln im Webinterface unter System → Handy-App.
        "adresse": "",                     # leer = die Adresse, über die das Webinterface geöffnet wurde
        # Anhänge in der App: Bilder gehen als Bild ans Modell – es muss Bilder verstehen (sonst false: dann sieht das
        # Modell nur, dass ein Bild dabei war). Textdateien, PDF, Word und Excel werden immer als Text gelesen.
        "anhaenge_bilder": True,
        # Schnellbefehle: gespeicherte Sätze, die die App beim Antippen an den Assistenten schickt (die KI stellt
        # dabei keine Rückfragen). Mit entity: light.… / switch.… schaltet die Kachel direkt um, ohne KI:
        # an → aus, aus → an mit der zuletzt eingestellten Helligkeit; die Kachel zeigt „an · 60 %“ / „aus“.
        # symbol: licht, mond, timer, wetter, sonne, musik, einkauf (sonst ein neutrales Symbol)
        "befehle": [
            {"titel": "Wetter morgen", "satz": "Wie wird das Wetter morgen?", "symbol": "wetter"},
            {"titel": "Wäsche jetzt?", "satz": "Kann ich jetzt Wäsche waschen?", "symbol": "sonne"},
            {"titel": "Timer 10 Minuten", "satz": "Stell einen Timer auf 10 Minuten.", "symbol": "timer"},
            {"titel": "Licht Wohnzimmer", "symbol": "licht",
             "satz": "Schalte das Licht im Wohnzimmer um: Ist es an, mach es aus. Ist es aus, mach es an, "
                     "ohne eine Helligkeit anzugeben."},
            {"titel": "Gute Nacht", "satz": "Mach alle Lichter aus.", "symbol": "mond"},
        ],
    },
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
    "strom": {
        # "Kann ich jetzt Wäsche waschen?" – Sensoren aus Home Assistant
        "modus": "schwelle",                 # schwelle = wie der Alexa-Skill | prognose = Sonnenprognose
        "zaehler_sensor": "",                # aktuelle Leistung am Netzzähler in W (oder kW)
        "vorzeichen": "bezug_positiv",       # bezug_positiv: + = Netzbezug, − = Einspeisung | einspeisung_positiv
        "erzeugung_sensor": "",              # optional: aktuelle Leistung der eigenen Erzeugung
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
        "bestaetigung": "ton",             # nach erfolgreicher Aktion: ton = nur kurzer Ton | sprache = Antwort sprechen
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


# Deutsches Vosk-Modell (stt.anbieter: vosk), ca. 45 MB, Apache 2.0 – das Webinterface lädt es
VOSK_ORDNER = "modelle/vosk-de"
VOSK_URL = "https://alphacephei.com/vosk/models/vosk-model-small-de-0.15.zip"

# Selbst abgelegtes Phonon-Modell (ohne HF_TOKEN): diese Dateien nach modelle/phonon-de/
PHONON_ORDNER = "modelle/phonon-de"
PHONON_DATEIEN = ("config.json", "tokenizer.json", "model.q8.gguf", "default-voice.safetensors")


def phonon_modell(tts: dict, basis) -> str:
    """Liegt das Modell vollständig in modelle/phonon-de, wird es von dort genommen – sonst wie eingestellt."""
    eingestellt = str(tts.get("phonon_modell") or STANDARD["tts"]["phonon_modell"])
    ordner = Path(basis) / PHONON_ORDNER
    if eingestellt == STANDARD["tts"]["phonon_modell"] and all((ordner / n).is_file() for n in PHONON_DATEIEN):
        return str(ordner)
    return eingestellt


def stt_server_adresse(url: str) -> str:
    """http://pc:8090/v1 → …/v1/audio/transcriptions (eine volle Adresse bleibt, wie sie ist)."""
    url = str(url or "").strip().rstrip("/")
    if not url or url.endswith(("/audio/transcriptions", "/inference")):
        return url
    return url + "/audio/transcriptions"


def tts_server_adresse(url: str) -> str:
    """http://server:8091/v1 → …/v1/audio/speech (eine volle Adresse bleibt, wie sie ist)."""
    url = str(url or "").strip().rstrip("/")
    if not url or url.endswith("/audio/speech"):
        return url
    return url + "/audio/speech"


def _mischen(basis: dict, neu: dict) -> dict:
    ergebnis = copy.deepcopy(basis)
    for schluessel, wert in (neu or {}).items():
        if wert is None and isinstance(ergebnis.get(schluessel), dict):
            continue   # leerer Abschnitt („musik:“, alles darunter auskommentiert): Standardwerte behalten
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


def denken_uebernehmen(cfg: dict, daten: dict) -> None:
    """Die Denkphase steuert nur noch lokal.denken. Ein altes reasoning_effort in lokal.extra (stand früher in
    config.example.yaml als „Denken aus“) wird übernommen: none/minimal → denken: aus, sonst → an – nur, wenn denken
    nicht selbst eingetragen ist. Danach fällt es aus extra weg; die passenden Felder schickt das Gehirn selbst."""
    lokal = cfg.get("lokal") or {}
    extra = dict(lokal.get("extra") or {})
    if "reasoning_effort" not in extra:
        return
    wert = str(extra.pop("reasoning_effort")).strip().lower()
    lokal["extra"] = extra
    if "denken" in ((daten or {}).get("lokal") or {}):
        log.info("lokal.extra.reasoning_effort (%s) wird ignoriert – lokal.denken: %s gilt", wert, lokal.get("denken"))
        return
    lokal["denken"] = "aus" if wert in ("none", "minimal", "") else "an"
    log.info("lokal.extra.reasoning_effort: %s → lokal.denken: %s (reasoning_effort kann aus config.yaml raus)",
             wert, lokal["denken"])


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
    denken_uebernehmen(cfg, daten)

    stt = cfg["stt"]
    if stt["anbieter"] == "server":
        # Eigener Rechner: niemals die Schlüssel der Cloud-Anbieter dorthin schicken
        stt["url"] = stt_server_adresse(stt.get("server_url", ""))
        stt["modell"] = stt.get("server_modell") or "whisper-1"
        stt["api_key"] = os.environ.get("STT_API_KEY", "")
    elif stt["anbieter"] in STT_STANDARD:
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
