"""Interne Steuer-Schnittstelle des Assistenten – nur auf 127.0.0.1, für das Webinterface (und darüber die Handy-App).

GET  /zustand   Zustand, Mikro-Pegel, Wake-Word-Score, letzte Frage/Antwort
GET  /appstatus Zustand + Lautstärke, Ausgabe, laufende Timer, Stromverbrauch (strom.zaehler_sensor) – für die
                Statuskarte der App
POST /sagen     {"text": "..."} – Probesatz sprechen
POST /fragen    {"text": "...", "laut": false} – Frage aus der Handy-App ans Gehirn (eigener Verlauf).
                Antwort als Server-Sent Events: "text" {"text": Stück} …, dann "fertig" {"antwort"} oder
                "fehler" {"fehler"}. laut: Antwort zusätzlich im Wohnzimmer sprechen.
                Mit "handy_timer": [{"id", "name", "dauer_s", "rest_s"}, …] stellt bzw. löscht die KI Timer auf dem
                Handy: Ereignis "timer" {"stellen": {"id", "name", "dauer_s", "nachricht", "klingeln_s"}} bzw.
                {"loeschen": [id, …]}.
GET  /einkauf   {"artikel": [...]} – offene Einträge der Einkaufsliste
POST /einkauf   {"hinzufuegen": [...], "entfernen": [...]} – entfernt nur gleich geschriebene Einträge
POST /hoeren    WAV (16 kHz, mono, 16 bit) – Spracheingabe „Remote“ der App, erkannt mit dem eingestellten
                STT-Dienst → {"text": "..."}
POST /vergessen Verlauf der App-Unterhaltung löschen („Neue Unterhaltung“), das Wohnzimmer bleibt unberührt
POST /schalten  {"entity": "light.…"} – Licht/Schalter umschalten: an → aus, aus → an (ohne Helligkeit, also die
                letzte) → {"entity", "zustand", "helligkeit"}
GET  /geraete   Lichter und Schalter aus Home Assistant (für die Auswahl in der App)
POST /sprechen  {"text": "...", "strom": true} – Sprachausgabe „Remote“ der App: Ton mit der hier eingestellten Stimme
                in Stücken (PCM, 16 bit, mono, Rate im Kopf X-Sample-Rate); ohne "strom" als ganzes WAV
GET  /musik     Musik vom NAS: Zustand, laufender Titel, Lautstärke, Sammlung ({"eingerichtet": false} ohne Musik)
GET  /musik/suche?q=…  passende Künstler, Alben, Titel und Listen (Reiter „Musik“ der App)
POST /musik     {"aktion": "naechstes", "wert": …} · {"suche": "Queen", "art": "auto"} · {"album", "kuenstler"} ·
                {"liste"} · {"pfade": [...], "start": 2} · {"einlesen": true} → {"text", …Zustand}
"""
from __future__ import annotations

import io
import itertools
import json
import logging
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Iterator

log = logging.getLogger(__name__)

# Gegenseite hat aufgelegt (Browser-Tab zu, Webinterface-Timeout, während der Pi ausgelastet war):
# kein Fehler, nur kein Empfänger mehr für die Antwort.
VERBINDUNG_WEG = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)

MAX_JSON_BYTES = 10_000
MAX_AUDIO_BYTES = 2_000_000     # gut 60 s WAV mit 16 kHz/16 bit; die App nimmt höchstens 30 s auf
MAX_FRAGE_ZEICHEN = 1000
from .anhaenge import MAX_KOERPER_BYTES  # noqa: E402  (Größe der Frage mit Anhängen)
MAX_ARTIKEL = 50
# Lang genug für Links (Rezepte, Produkte): Wird beim Abhaken gekürzt, passt der Eintrag nicht mehr und bleibt stehen
MAX_ARTIKEL_LAENGE = 2000
MAX_SPRECHEN_ZEICHEN = 600
SCHALTBAR = re.compile(r"^(light|switch)\.[a-z0-9_]{1,100}$")

# Schnellbefehl-Kachel: Der Nutzer hat nur eine Taste gedrückt und kann nicht antworten
KACHEL_HINWEIS = ("\n\n[Diese Anfrage kommt von einer Schnellbefehl-Taste in der Handy-App. Der Nutzer kann nicht "
                  "antworten: Stelle keine Rückfragen, triff die naheliegende Annahme und führe aus. Fehlt etwas "
                  "Wesentliches, sag kurz, was fehlt – ohne Frage am Ende.]")


class RuhigerServer(ThreadingHTTPServer):
    """ThreadingHTTPServer, der abgebrochene Verbindungen nicht als Traceback ins Journal schreibt."""

    daemon_threads = True

    def handle_error(self, request, client_address):
        fehler = sys.exc_info()[1]
        if isinstance(fehler, VERBINDUNG_WEG):
            log.debug("Verbindung von %s abgebrochen: %s", client_address, fehler)
            return
        log.exception("Fehler bei Anfrage von %s", client_address)


def zustand(a) -> dict:
    scores = list(getattr(a, "score_verlauf", []))
    return {
        "zustand": a.zustand,
        "pegel_db": round(float(getattr(a, "pegel_db", -90.0)), 1),
        "wake_score": round(float(max(scores)), 2) if scores else 0.0,   # numpy-Werte → normale Zahl
        "wake_schwelle": float(a.cfg["wakeword"]["schwelle"]),
        "spricht": bool(a.stimme.beschaeftigt()),
        "letzte_frage": getattr(a, "letzte_frage", ""),
        "letzte_antwort": getattr(a, "letzte_antwort", ""),
        "letzte_zeit": getattr(a, "letzte_zeit", 0.0),
        "name": a.cfg["assistent"]["name"],
    }


# ---------------------------------------------------------------- Handy-App

_gehirn_lock = threading.Lock()

STROM_CACHE_S = 60
STROM_ERSTER_WERT_S = 2.0     # beim ersten Abruf kurz warten, damit die App gleich einen Wert sieht


class StromCache:
    """Aktuelle Leistung am Netzzähler in kW aus Home Assistant – höchstens einmal pro Minute gelesen und nie blockierend:
    Ist der Wert alt, wird er im Hintergrund erneuert und solange der alte geliefert."""

    def __init__(self, lesen, zeit=None):
        import time

        self.lesen, self.zeit = lesen, zeit or time.monotonic
        self.wert: float | None = None
        self.stand = -1e9
        self._laeuft = False
        self._lock = threading.Lock()

    def _erneuern(self):
        try:
            wert = self.lesen()
        except Exception as e:  # noqa: BLE001
            log.debug("Stromwert nicht lesbar: %s", e)
            wert = None
        with self._lock:
            self.wert, self._laeuft = wert, False

    def holen(self, warten_s: float = 0) -> float | None:
        """[warten_s]: so lange höchstens auf einen frischen Wert warten (nur sinnvoll beim allerersten Abruf)."""
        with self._lock:
            if self._laeuft or self.zeit() - self.stand < STROM_CACHE_S:
                return self.wert
            self._laeuft, self.stand = True, self.zeit()
        faden = threading.Thread(target=self._erneuern, daemon=True, name="strom-status")
        faden.start()
        if warten_s > 0:
            faden.join(warten_s)
        return self.wert


def strom_kw(werkzeuge) -> float | None:
    """Leistung am Netzzähler in kW: Bezug (+) bzw. Einspeisung (−), unabhängig von strom.vorzeichen."""
    c = werkzeuge.cfg.get("strom", {})
    sensor = c.get("zaehler_sensor")
    if not (getattr(werkzeuge, "ha_aktiv", False) and sensor):
        return None
    z = werkzeuge._ha("GET", f"/api/states/{sensor}")
    wert = float(z["state"])
    if (z.get("attributes", {}).get("unit_of_measurement") or "W").strip().lower() != "kw":
        wert /= 1000
    if c.get("vorzeichen", "bezug_positiv") == "einspeisung_positiv":
        wert = -wert
    return round(wert, 2)


def geraet_zustand(werkzeuge, entity: str) -> dict:
    """Zustand eines Lichts/Schalters für die Kachel: {"zustand": "on"/"off"/…, "helligkeit": 0–100 oder None}."""
    s = werkzeuge._ha("GET", f"/api/states/{entity}")
    hell = (s.get("attributes") or {}).get("brightness")
    return {"zustand": s.get("state", "unknown"),
            "helligkeit": round(int(hell) * 100 / 255) if isinstance(hell, (int, float)) and s.get("state") == "on" else None}


def umschalten(werkzeuge, entity: str) -> dict:
    """Licht-Kachel: ist es an, aus; sonst an – ohne Helligkeit, dann nimmt Hue/HA die zuletzt eingestellte."""
    entity = entity.strip().lower()
    if not SCHALTBAR.match(entity):
        raise ValueError("Nur Lichter (light.…) und Schalter (switch.…) lassen sich umschalten.")
    domain = entity.split(".")[0]
    if domain not in werkzeuge.cfg["homeassistant"].get("erlaubte_domains", []):
        raise ValueError(f"Domain {domain} ist nicht freigegeben (homeassistant.erlaubte_domains).")
    vorher = geraet_zustand(werkzeuge, entity)["zustand"]
    dienst = "turn_off" if vorher == "on" else "turn_on"
    werkzeuge._ha("POST", f"/api/services/{domain}/{dienst}", json={"entity_id": entity})
    log.info("App: %s.%s für %s", domain, dienst, entity)
    try:
        jetzt = geraet_zustand(werkzeuge, entity)
    except Exception:  # noqa: BLE001 – geschaltet ist es trotzdem
        jetzt = {"zustand": "off" if dienst == "turn_off" else "on", "helligkeit": None}
    if jetzt["zustand"] == vorher:         # HA hat den neuen Zustand noch nicht gemeldet
        jetzt = {"zustand": "off" if dienst == "turn_off" else "on", "helligkeit": None}
    return dict(jetzt, entity=entity)


def schaltbare_geraete(werkzeuge) -> list[dict]:
    """Lichter und Schalter mit Namen und Raum – für die Auswahl beim Anlegen einer Kachel."""
    return sorted(
        ({"entity": g["entity_id"], "name": g.get("name") or g["entity_id"], "bereich": g.get("bereich") or ""}
         for g in werkzeuge._alle_geraete() if SCHALTBAR.match(g["entity_id"])),
        key=lambda g: (g["bereich"], g["name"]),
    )


def sprechen_wav(a, text: str) -> bytes:
    """Text mit der eingestellten Stimme sprechen (wie im Wohnzimmer) und als WAV liefern."""
    import wave

    import numpy as np

    from .sprechen import fuer_sprache

    text = fuer_sprache(text)
    # Nur Emojis: ein Hauch Stille statt eines Fehlers – sonst liest die App den Rest mit der Handy-Stimme vor
    ton = np.asarray(a.tts.synthetisieren(text), dtype=np.float32) if text else np.zeros(int(a.tts.rate) // 20, np.float32)
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(a.tts.rate))
        w.writeframes((np.clip(ton, -1, 1) * 32767).astype("<i2").tobytes())
    return puffer.getvalue()


def sprechen_strom(a, text: str) -> Iterator[bytes]:
    """Wie sprechen_wav, aber in Stücken (PCM, 16 bit, mono), sobald die Stimme sie liefert: Die App spielt den Anfang,
    während der Rest noch entsteht. Gemessen am 22.12.2026 mit Bens Sprachserver, Satz mit 163 Zeichen: erster Ton nach
    0,1 s, ganzes WAV erst nach 3,3 s – so lange stand der Text schon da, bevor die App zu sprechen begann."""
    import numpy as np

    from .sprechen import fuer_sprache

    text = fuer_sprache(text)
    if not text:        # nur Emojis: ein Hauch Stille, siehe sprechen_wav
        yield bytes(int(a.tts.rate) // 20 * 2)
        return
    strom = getattr(a.tts, "synthetisieren_strom", None)
    quelle = strom(text) if strom is not None else iter([a.tts.synthetisieren(text)])
    try:
        for ton in quelle:
            if len(ton):
                yield (np.clip(np.asarray(ton, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes()
    finally:
        if hasattr(quelle, "close"):
            quelle.close()      # App hat aufgelegt: auch den Sprachserver nicht weiterrechnen lassen


def app_status(a, geraete: list[str] | None = None) -> dict:
    """Für die Statuskarte der App: billig genug, um alle paar Sekunden gefragt zu werden."""
    import time

    z = zustand(a)
    lautsprecher = getattr(a, "lautsprecher", None)
    z["lautstaerke"] = int(lautsprecher.lautstaerke) if lautsprecher is not None else None
    w = a.werkzeuge
    z["ausgabe"] = None
    if a.cfg.get("audio", {}).get("system") == "pipewire":
        try:
            wahl = w.audioweg.gewaehlt()   # liest nur eine kleine Datei
            z["ausgabe"] = wahl.get("titel") or wahl.get("name") or None
        except Exception as e:  # noqa: BLE001
            log.debug("Ausgabe nicht lesbar: %s", e)
    jetzt = time.time()
    z["timer"] = [{"name": n, "rest_s": max(0, round(e - jetzt)), "aktion": bool(akt)}
                  for n, (e, _, _, akt) in sorted(list(getattr(w, "timer", {}).items()), key=lambda x: x[1][0])]
    z["strom_kw"] = None
    sensor = (getattr(w, "cfg", None) or {}).get("strom", {}).get("zaehler_sensor")
    if sensor and getattr(w, "ha_aktiv", False):   # ohne Home Assistant gar nicht erst versuchen
        cache = getattr(a, "_strom_cache", None)
        neu = cache is None
        if neu:
            cache = a._strom_cache = StromCache(lambda: strom_kw(w))
        z["strom_kw"] = cache.holen(STROM_ERSTER_WERT_S if neu else 0)
    # Zustand der Geräte auf den Kacheln („an · 60 %“) – nur die gefragten, nur Lichter/Schalter
    z["geraete"] = {}
    if geraete and getattr(w, "ha_aktiv", False):
        for e in geraete[:12]:
            e = e.strip().lower()
            if SCHALTBAR.match(e):
                try:
                    z["geraete"][e] = geraet_zustand(w, e)
                except Exception as fehler:  # noqa: BLE001
                    log.debug("Zustand von %s nicht lesbar: %s", e, fehler)
    return z


def app_gehirn(a):
    """Eigenes Gehirn für die App (eigener Verlauf, gleiche Werkzeuge) – erst bei der ersten Frage angelegt."""
    with _gehirn_lock:
        gehirn = getattr(a, "_app_gehirn", None)
        if gehirn is None:
            from .gehirn import gehirn_erstellen

            gehirn = gehirn_erstellen(a.cfg, a.werkzeuge)
            gehirn.app = True
            a._app_gehirn = gehirn
        return gehirn


def _fehlertext(a, e: Exception) -> str:
    erklaeren = getattr(a, "_fehlertext", None)
    try:
        if erklaeren:
            return erklaeren(e).replace("punkt e n v", ".env")   # Text ist fürs Vorlesen geschrieben
    except Exception:  # noqa: BLE001
        pass
    return "Da ist etwas schiefgegangen. Versuch es bitte nochmal."


def fragen(a, text: str, laut: bool, senden: Callable[[str, dict], None], kachel: bool = False,
           handy_timer: list | None = None, anhaenge: list | None = None) -> None:
    """Frage aus der App beantworten; senden(ereignis, daten) liefert Stücke an die App.

    Legt die App auf (senden wirft VERBINDUNG_WEG), bricht das Gehirn ab wie bei „Stopp“.
    handy_timer: die laufenden Timer der App – dann stellen und löschen die Timer-Werkzeuge Timer auf dem Handy
    (Ereignis „timer“) statt im Wohnzimmer. None: wie bisher auf dem Pi (ältere App, „Antwort im Wohnzimmer“).
    anhaenge: Dateien der App ({"name", "typ", "daten": Base64}), siehe anhaenge.py."""
    abbruch = threading.Event()
    splitter = None
    if laut:
        from .sprechen import SatzSplitter

        splitter = SatzSplitter(a.stimme.sagen)

    def schicken(ereignis: str, daten: dict):
        if abbruch.is_set():
            return
        try:
            senden(ereignis, daten)
        except VERBINDUNG_WEG:
            log.info("App hat die Verbindung getrennt – Antwort abgebrochen")
            abbruch.set()

    def bei_text(teil: str):
        if splitter is not None and not abbruch.is_set():
            splitter.feed(teil)
        schicken("text", {"text": teil})

    gezeigt = []

    def bei_bildern(bilder: list[dict]):
        # Bilder vor dem restlichen Text: Die App zeigt sie unter der Antwort, sobald sie da sind
        gezeigt.extend(bilder)
        schicken("bilder", {"bilder": bilder})

    videos = []

    def bei_videos(karten: list[dict]):
        # Video-Karten (videos.py): App und Web-Chat zeigen sie unter der Antwort, YouTube & Co. direkt abspielbar
        videos.extend(karten)
        schicken("videos", {"videos": karten})

    zusatz = {}
    if handy_timer is not None:
        from .timerliste import HandyTimer

        klingeln = int((a.cfg.get("timer") or {}).get("klingeldauer_s", 600) or 0)
        zusatz["handy_timer"] = HandyTimer(handy_timer, klingeln, lambda d: schicken("timer", d),
                                           getattr(a.werkzeuge, "zone", None))
    if anhaenge:
        from .anhaenge import STANDARD_FRAGE, vorbereiten

        anhang = vorbereiten(anhaenge, bilder_erlaubt=bool((a.cfg.get("app") or {}).get("anhaenge_bilder", True)))
        zusatz["anhang"] = anhang
        text = text or STANDARD_FRAGE
        log.info("App: %s (Anhänge: %s)", text, ", ".join(anhang.namen) or "keine lesbar")
    else:
        log.info("App: %s", text)
    try:
        antwort = app_gehirn(a).fragen(text + (KACHEL_HINWEIS if kachel else ""), bei_text, abbruch,
                                       bei_bildern=bei_bildern, bei_videos=bei_videos, **zusatz).strip()
    except Exception as e:  # noqa: BLE001
        log.exception("App-Frage fehlgeschlagen")
        schicken("fehler", {"fehler": _fehlertext(a, e)})
        return
    if abbruch.is_set():
        return
    if not antwort and not gezeigt and not videos:   # nur Werkzeuge, kein Text: trotzdem etwas anzeigen (Bilder
        # oder Videos reichen allein)
        antwort = "Erledigt."
        bei_text(antwort)
    if splitter is not None:
        splitter.flush()
    log.info("%s (App): %s", a.cfg["assistent"]["name"],
             antwort or "(" + ", ".join(t for t in (f"{len(gezeigt)} Bilder" if gezeigt else "",
                                                     f"{len(videos)} Videos" if videos else "") if t) + ", ohne Text)")
    daten = {"antwort": antwort}
    try:
        daten["gedaechtnis"] = app_gehirn(a).gedaechtnis()   # die App zeigt damit den Balken „das weiß der Assistent noch“
    except Exception:  # noqa: BLE001
        log.debug("Gedächtnisstand nicht lesbar", exc_info=True)
    schicken("fertig", daten)


def _artikel(wert) -> list[str]:
    if isinstance(wert, str):
        wert = [wert]
    if not isinstance(wert, list):
        return []
    return [t for t in (str(x).strip()[:MAX_ARTIKEL_LAENGE] for x in wert[:MAX_ARTIKEL]) if t]


def einkauf_aendern(a, daten: dict) -> dict:
    liste = a.werkzeuge.einkaufsliste()
    hinzu, weg = _artikel(daten.get("hinzufuegen")), _artikel(daten.get("entfernen"))
    loeschen = _artikel(daten.get("loeschen"))
    ergebnis: dict = {"hinzugefuegt": [], "stand_schon_drauf": [], "entfernt": [], "nicht_gefunden": [], "geloescht": []}
    if hinzu:
        h = liste.hinzufuegen(hinzu)
        ergebnis["hinzugefuegt"], ergebnis["stand_schon_drauf"] = h["hinzugefuegt"], h["stand_schon_drauf"]
    if weg:
        e = liste.entfernen(weg, genau=True)
        ergebnis["entfernt"], ergebnis["nicht_gefunden"] = e["entfernt"], e.get("nicht_gefunden", [])
        if e.get("nicht_entfernt"):
            ergebnis["nicht_entfernt"] = e["nicht_entfernt"]
    if loeschen:   # ganz löschen (✕ unter „Erledigte anzeigen“)
        g = liste.loeschen(loeschen)
        ergebnis["geloescht"] = g["geloescht"]
        ergebnis["nicht_gefunden"] += g["nicht_gefunden"]
    ergebnis["artikel"] = liste.anzeigen()["artikel"]
    ergebnis["erledigt"] = liste.erledigt()
    teile = [f"{name} {ergebnis.get(k, [])!r}" for k, name in (("hinzugefuegt", "hinzugefügt"), ("stand_schon_drauf", "stand schon drauf"),
             ("entfernt", "abgehakt"), ("geloescht", "gelöscht"), ("nicht_gefunden", "nicht gefunden"),
             ("nicht_entfernt", "NICHT abgehakt"))]
    log.info("Einkaufsliste (App): %s", ", ".join(t for t in teile if not t.endswith(" []")))
    return ergebnis


# ---------------------------------------------------------------- Musik (App und Webinterface)

MAX_MUSIK_EINTRAEGE = 500


def _musik(a):
    """Das Musik-Objekt – oder None, wenn Musik nicht eingerichtet ist (dann nicht extra anlegen)."""
    w = a.werkzeuge
    if getattr(w, "_musik", None) is None and not w.musik_moeglich():
        return None
    return w.musik


def musik_lesen(a, pfad: str, q: dict) -> tuple[int, dict]:
    """GET /musik → Zustand; GET /musik/suche?q=… → passende Künstler, Alben, Titel, Listen."""
    musik = _musik(a)
    if musik is None:
        return 200, {"eingerichtet": False, "zustand": "aus"}
    try:
        if pfad == "/musik/suche":
            suche = str((q.get("q") or [""])[0]).strip()[:100]
            return 200, musik.bibliothek.durchsuchen(suche) if suche else {"kuenstler": [], "alben": [],
                                                                           "titel": [], "listen": []}
        return 200, dict(musik.status(), eingerichtet=True)
    except Exception as e:  # noqa: BLE001
        log.warning("Musik (App) nicht lesbar: %s", e)
        return 502, {"fehler": "Musik gerade nicht erreichbar"}


def musik_aendern(a, daten: dict) -> tuple[int, dict]:
    """POST /musik: {"aktion", "wert"} steuern · {"suche", "art", "mischen"} abspielen wie per Sprache ·
    {"album", "kuenstler"} bzw. {"kuenstler"} bzw. {"liste"} genau das aus der Suche ·
    {"pfade": [...], "start"} diese Titel ab Nummer start · {"einlesen": true}."""
    w = a.werkzeuge
    if daten.get("einlesen"):
        gestartet = w.musik.bibliothek.im_hintergrund_einlesen()   # legt die Musik auch an, wenn neu eingerichtet
        log.info("Musik einlesen gestartet" if gestartet else "Musik wird schon eingelesen")
        return 200, {"ok": True, "laeuft": True, "bibliothek": w.musik.bibliothek.info()}
    musik = _musik(a)
    if musik is None:
        return 400, {"fehler": "Musik ist nicht eingerichtet (Webinterface: Einstellungen → Musik)."}
    try:
        auswahl = None
        if isinstance(daten.get("pfade"), list):
            pfade = [str(p) for p in daten["pfade"][:MAX_MUSIK_EINTRAEGE]]
            titel = musik.bibliothek.nach_pfaden(pfade)
            auswahl = {"name": str(daten.get("name") or "")[:200], "titel": titel}
        elif daten.get("album") or daten.get("kuenstler"):
            auswahl = musik.bibliothek.genau(str(daten.get("album") or ""), str(daten.get("kuenstler") or ""))
        elif daten.get("liste"):
            auswahl = musik.bibliothek.liste_genau(str(daten["liste"]))
        if auswahl is not None:
            if not auswahl["titel"]:
                return 404, {"fehler": "Nichts davon in der Sammlung gefunden"}
            status = musik.eintraege_abspielen(auswahl["titel"], int(daten.get("start") or 0), auswahl["name"])
            log.info("Musik (App): %s ab Titel %s", status.get("name"), daten.get("start") or 0)
            return 200, {"text": f"Spiele {status.get('name', '')}.", **status}
        if "suche" in daten or daten.get("art") == "alles":
            text = musik.abspielen(str(daten.get("suche", ""))[:200], str(daten.get("art") or "auto"),
                                   bool(daten.get("mischen")))
        else:
            wert = daten.get("wert")
            text = musik.steuern(str(daten.get("aktion", "")), None if wert in (None, "") else int(wert))
        log.info("Musik (App): %s", text)
        return 200, {"text": text, **musik.status()}
    except (TypeError, ValueError) as e:
        return 400, {"fehler": f"Ungültige Angabe: {e}"}
    except Exception as e:  # noqa: BLE001
        log.warning("Musik (App) fehlgeschlagen: %s", e)
        return 502, {"fehler": f"Musik gerade nicht steuerbar: {e}"}


def wav_lesen(roh: bytes):
    """WAV der App → int16-Abtastwerte, wie sie die Spracherkennung vom Mikrofon bekommt."""
    import wave

    import numpy as np

    try:
        with wave.open(io.BytesIO(roh)) as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
                raise ValueError("WAV muss 16 kHz, mono, 16 bit sein")
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    except (wave.Error, EOFError) as e:
        raise ValueError(f"keine gültige WAV-Datei ({e})") from None
    if not len(pcm):
        raise ValueError("Aufnahme ist leer")
    return pcm


# ---------------------------------------------------------------- Server

def steuerung_starten(assistent, port: int) -> RuhigerServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # nicht ins Log des Assistenten
            pass

        def _antwort(self, code: int, daten: dict):
            roh = json.dumps(daten, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def _sse(self, ereignis: str, daten: dict):
            self.wfile.write(f"event: {ereignis}\ndata: {json.dumps(daten, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

        def do_GET(self):
            if self.path == "/zustand":
                return self._antwort(200, zustand(assistent))
            if self.path.split("?")[0] == "/appstatus":
                from urllib.parse import parse_qs, urlparse

                q = parse_qs(urlparse(self.path).query)
                geraete = [e for e in q.get("geraete", [""])[0].split(",") if e.strip()]
                return self._antwort(200, app_status(assistent, geraete))
            if self.path == "/geraete":
                try:
                    return self._antwort(200, {"geraete": schaltbare_geraete(assistent.werkzeuge)})
                except Exception as e:  # noqa: BLE001
                    log.warning("Geräteliste nicht lesbar: %s", e)
                    return self._antwort(502, {"fehler": "Home Assistant nicht erreichbar"})
            if self.path == "/einkauf":
                try:
                    liste = assistent.werkzeuge.einkaufsliste()
                    return self._antwort(200, {"artikel": liste.anzeigen()["artikel"], "erledigt": liste.erledigt()})
                except Exception as e:  # noqa: BLE001
                    log.warning("Einkaufsliste nicht lesbar: %s", e)
                    return self._antwort(502, {"fehler": "Einkaufsliste nicht erreichbar"})
            if self.path.split("?")[0] in ("/musik", "/musik/suche"):
                from urllib.parse import parse_qs, urlparse

                url = urlparse(self.path)
                return self._antwort(*musik_lesen(assistent, url.path, parse_qs(url.query)))
            self._antwort(404, {"fehler": "unbekannt"})

        def _hoeren(self):
            laenge = int(self.headers.get("Content-Length") or 0)
            if laenge <= 0:
                return self._antwort(400, {"fehler": "Aufnahme fehlt"})
            if laenge > MAX_AUDIO_BYTES:
                # Erst auslesen, dann antworten – sonst bricht die Verbindung beim Sender ab, statt 413 zu melden
                # (nur 127.0.0.1, das Webinterface begrenzt die Größe vorher schon)
                rest = laenge
                while rest > 0:
                    stueck = self.rfile.read(min(65536, rest))
                    if not stueck:
                        break
                    rest -= len(stueck)
                return self._antwort(413, {"fehler": "Aufnahme zu lang"})
            try:
                pcm = wav_lesen(self.rfile.read(laenge))
            except ValueError as e:
                return self._antwort(400, {"fehler": str(e)})
            try:
                text = assistent.stt.transkribieren(pcm)
            except Exception:  # noqa: BLE001
                log.exception("Spracherkennung (App) fehlgeschlagen")
                return self._antwort(502, {"fehler": "Spracherkennung nicht erreichbar"})
            return self._antwort(200, {"text": text})

        def _sprechen_strom(self, text: str):
            """Ton in Stücken („chunked“). Bricht er mittendrin ab, fehlt das Endstück – so merkt es die App."""
            start, proben = time.monotonic(), 0
            quelle = sprechen_strom(assistent, text)
            try:
                try:
                    anfang = next(quelle, b"")      # Fehler vor dem ersten Ton → saubere Fehlermeldung
                except Exception:  # noqa: BLE001
                    log.exception("Sprachausgabe (App) fehlgeschlagen")
                    return self._antwort(502, {"fehler": "Sprachausgabe auf dem Pi fehlgeschlagen"})
                erstes = time.monotonic() - start
                self.send_response(200)
                self.send_header("Content-Type", "audio/pcm")
                self.send_header("X-Sample-Rate", str(int(assistent.tts.rate)))
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for stueck in itertools.chain([anfang], quelle):
                    if stueck:
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(stueck), stueck))
                        self.wfile.flush()
                        proben += len(stueck) // 2
                self.wfile.write(b"0\r\n\r\n")
                log.info("Sprachausgabe (App): erster Ton nach %.1fs, fertig nach %.1fs für %.1fs Ton (%d Zeichen)",
                         erstes, time.monotonic() - start, proben / int(assistent.tts.rate), len(text))
            except VERBINDUNG_WEG:
                log.debug("App hat beim Vorlesen aufgelegt")
            except Exception:  # noqa: BLE001
                log.exception("Sprachausgabe (App) mitten im Satz fehlgeschlagen")
            finally:
                quelle.close()

        def do_POST(self):
            if self.path == "/hoeren":
                return self._hoeren()
            laenge = int(self.headers.get("Content-Length") or 0)
            if self.path == "/fragen":      # mit Anhängen deutlich größer als alles andere
                if laenge > MAX_KOERPER_BYTES:
                    return self._antwort(413, {"fehler": "Anhänge zu groß"})
            else:
                laenge = min(laenge, MAX_JSON_BYTES)
            try:
                daten = json.loads(self.rfile.read(laenge) or b"{}")
            except ValueError:
                return self._antwort(400, {"fehler": "kein JSON"})
            if not isinstance(daten, dict):
                return self._antwort(400, {"fehler": "kein JSON-Objekt"})
            if self.path == "/sagen":
                text = str(daten.get("text", "")).strip()[:500]
                if not text:
                    return self._antwort(400, {"fehler": "text fehlt"})
                assistent.stimme.sagen(text)
                return self._antwort(200, {"ok": True})
            if self.path == "/fragen":
                text = str(daten.get("text", "")).strip()[:MAX_FRAGE_ZEICHEN]
                anhaenge = daten.get("anhaenge") if isinstance(daten.get("anhaenge"), list) else None
                if not text and not anhaenge:
                    return self._antwort(400, {"fehler": "text fehlt"})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                from .timerliste import handy_timer_lesen

                return fragen(assistent, text, bool(daten.get("laut")), self._sse, kachel=bool(daten.get("kachel")),
                              handy_timer=handy_timer_lesen(daten.get("handy_timer")), anhaenge=anhaenge)
            if self.path == "/schalten":
                try:
                    return self._antwort(200, umschalten(assistent.werkzeuge, str(daten.get("entity", ""))))
                except ValueError as e:
                    return self._antwort(400, {"fehler": str(e)})
                except Exception as e:  # noqa: BLE001
                    log.warning("Umschalten nicht möglich: %s", e)
                    return self._antwort(502, {"fehler": "Home Assistant nicht erreichbar"})
            if self.path == "/sprechen":
                text = str(daten.get("text", "")).strip()[:MAX_SPRECHEN_ZEICHEN]
                if not text:
                    return self._antwort(400, {"fehler": "text fehlt"})
                if daten.get("strom"):
                    return self._sprechen_strom(text)
                try:
                    roh = sprechen_wav(assistent, text)
                except Exception:  # noqa: BLE001
                    log.exception("Sprachausgabe (App) fehlgeschlagen")
                    return self._antwort(502, {"fehler": "Sprachausgabe auf dem Pi fehlgeschlagen"})
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)
                return
            if self.path == "/vergessen":
                gehirn = getattr(assistent, "_app_gehirn", None)   # noch keine App-Frage: nichts zu vergessen
                if gehirn is not None:
                    gehirn.vergessen()
                return self._antwort(200, {"ok": True})
            if self.path == "/einkauf":
                try:
                    return self._antwort(200, einkauf_aendern(assistent, daten))
                except Exception as e:  # noqa: BLE001
                    log.warning("Einkaufsliste nicht änderbar: %s", e)
                    return self._antwort(502, {"fehler": "Einkaufsliste nicht erreichbar"})
            if self.path == "/musik":
                return self._antwort(*musik_aendern(assistent, daten))
            self._antwort(404, {"fehler": "unbekannt"})

    server = RuhigerServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="steuerung").start()
    log.info("Steuer-Schnittstelle auf 127.0.0.1:%d", port)
    return server
