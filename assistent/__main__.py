"""Wohnzimmer-Assistent – Hauptprogramm.

    python -m assistent                 normaler Betrieb (Wake Word → Frage → Antwort)
    python -m assistent --text          Chat im Terminal (ohne Mikrofon), gut zum Testen
    python -m assistent --text --laut   wie --text, aber Antworten werden gesprochen
    python -m assistent --geraete       Audiogeräte anzeigen
    python -m assistent --test-mikro    Pegel und Wake-Word-Score live anzeigen
    python -m assistent --test-sprache "Hallo"   Sprachausgabe testen
    python -m assistent --test-ha       Home-Assistant-Verbindung prüfen
"""
from __future__ import annotations

import argparse
import logging
import re
import signal
import sys
import threading
from collections import deque
import time

import numpy as np

from . import audio
from .config import laden

log = logging.getLogger("assistent")

STOPPWOERTER = re.compile(
    r"^(stopp?|halt|abbrechen|nichts|vergiss es|danke( dir| schön| sehr)?|das wars?|das war's|tschüss|ruhe)[.!]?$",
    re.IGNORECASE,
)


VORLAUF_FRAMES = 15  # 1,2 s vor der Erkennung


def wakeword_entfernen(text: str, modell: str) -> str:
    """"Alexa, wann wurde …" → "wann wurde …". Name aus dem Modell: alexa, hey_jarvis, …/hey_claude.onnx."""
    from pathlib import Path

    name = Path(str(modell)).stem.lower()
    name = re.sub(r"_v\d+(\.\d+)*$", "", name)
    woerter = [w for w in re.split(r"[_\-\s]+", name) if w]
    if not woerter:
        return text.strip()
    # Hauptwort auch ohne "hey"; ähnliche Schreibweisen der Spracherkennung zulassen
    kern = re.escape(woerter[-1])
    vorne = r"(?:" + r"[\s,]*".join(re.escape(w) for w in woerter[:-1]) + r"[\s,]*)?" if len(woerter) > 1 else ""
    muster = re.compile(r"^\W*" + vorne + kern + r"\w{0,2}\b[\s,.!?:;-]*", re.IGNORECASE)
    rest = muster.sub("", text.strip(), count=1)
    return rest[:1].upper() + rest[1:] if rest else rest


def nachfrage_noetig(antwort: str, modus: str, aktion: bool = False) -> bool:
    """Soll nach der Antwort ohne Wake Word weiter zugehört werden?

    "aktion": immer – außer nach einer ausgeführten Aktion (Licht, Timer …); Rückfragen zählen trotzdem
    "frage":  nur wenn die Antwort mit einer Rückfrage endet ("Welches Zimmer?")
    "immer":  nach jeder Antwort · "aus": nie
    """
    text = antwort.strip()
    if not text or modus == "aus":
        return False
    if modus == "immer":
        return True
    rueckfrage = text.rstrip(" \"'“”„»«)").endswith("?")
    if modus == "frage":
        return rueckfrage
    return rueckfrage or not aktion


class Assistent:
    # Vorgaben (im Konstruktor gesetzt; hier, damit Tests ohne __init__ auskommen)
    pegel_db = -90.0
    letzte_frage = ""
    letzte_antwort = ""
    letzte_zeit = 0.0
    _musik_pausieren = False
    score_verlauf: deque = deque(maxlen=12)

    def __init__(self, cfg: dict):
        from .gehirn import gehirn_erstellen
        from .hoeren import Aufnahme, WakeWord, stt_erstellen
        from .leds import Leds
        from .sprechen import Piper, Stimme
        from .werkzeuge import Werkzeuge

        self.cfg = cfg
        a, au, w = cfg["audio"], cfg["aufnahme"], cfg["wakeword"]
        self.leds = Leds(cfg["leds"]["aktiv"], cfg["leds"]["helligkeit"])
        self.tts = Piper(cfg["stimmen_ordner"], cfg["tts"]["stimme"], cfg["tts"]["tempo"])
        self.lautsprecher = audio.Lautsprecher(a["ausgang"], self.tts.rate, a["ausgangskanaele"], a["lautstaerke"],
                                              a.get("wachhalten", False))
        self.stimme = Stimme(self.tts, self.lautsprecher, beim_sprechen=lambda: self.leds.setzen("sprechen"))
        self.werkzeuge = Werkzeuge(cfg, ansage=self.ansage, lautsprecher=self.lautsprecher,
                                    zwischendurch=self.stimme.sagen)
        self.gehirn = gehirn_erstellen(cfg, self.werkzeuge)
        self.stt = stt_erstellen(cfg)
        self.wakeword = WakeWord(w["modell"], w["schwelle"], w.get("vad_schwelle", 0))
        self.aufnahme = Aufnahme(au["vad_aggressivitaet"], au["stille_ende_ms"], au["max_sekunden"])
        self.mikro = audio.Mikrofon(a["eingang"], a["eingangskanaele"], a["kanal"], a.get("mikro_verstaerkung", 1.0))

        self.zustand = "bereit"          # bereit | zuhoeren | arbeiten
        self.arbeiter: threading.Thread | None = None
        self.abbruch = threading.Event()
        self.nachfrage_erlaubt = False
        self.laeuft = True
        self._stumm_bis = 0.0
        # Für das Webinterface (über die Steuer-Schnittstelle)
        self.pegel_db = -90.0
        self.score_verlauf: deque = deque(maxlen=12)   # Wake-Word-Scores der letzten Sekunde
        self.letzte_frage = ""
        self.letzte_antwort = ""
        self.letzte_zeit = 0.0
        bt = cfg.get("bluetooth", {})
        self._musik_pausieren = bool(bt.get("empfaenger") and bt.get("musik_pausieren", True))

    # ------------------------------------------------------------ Hilfen

    def _ton(self, erzeuger):
        self.lautsprecher.abspielen(erzeuger(self.tts.rate), sprache=False)

    def ansage(self, text: str):
        """Für Timer: Alarm spielen und Text sprechen (auch aus anderen Threads)."""
        self._ton(audio.ton_alarm)
        self.stimme.sagen(text)

    def _zuhoeren(self, nachfrage: bool, vorlauf: list | None = None):
        self.wakeword.zuruecksetzen()
        if nachfrage:
            self.mikro.leeren()
            self._ton(audio.ton_nachfrage)
            timeout, ignorieren, mindest = self.cfg["aufnahme"]["nachfrage_s"], 2, 3
        else:
            self._ton(audio.ton_zuhoeren)
            timeout, ignorieren, mindest = self.cfg["aufnahme"]["start_timeout_s"], 4, 1
        # Im Nachfrage-Fenster strenger: erst 3 Sprach-Blöcke am Stück (240 ms) starten die Aufnahme,
        # damit Geräusche (Fernseher, Klappern) nicht ständig ein neues Gespräch auslösen
        self.aufnahme.starten(timeout, ignorieren=ignorieren, mindest_start=mindest, vorlauf=vorlauf)
        self.zustand = "zuhoeren"
        self.leds.setzen("zuhoeren")

    def _bereit(self, ton: bool = False):
        """Zurück zum Warten aufs Wake Word. ton=True: hörbar machen, dass das Mikro wieder zu ist."""
        if ton and self.zustand == "zuhoeren":
            self._ton(audio.ton_ende)
        self.zustand = "bereit"
        self.leds.setzen("bereit")
        if self._musik_pausieren:
            self._im_hintergrund(self.werkzeuge.bt.musik_fortsetzen, verzoegerung=0.6)

    def _nachlauf(self) -> float:
        a = self.cfg["audio"]
        weg = getattr(self, "audioweg", None)
        if weg is not None and weg.ist_bluetooth():
            return float(a.get("halbduplex_nachlauf_bt_s", 0.6))
        return float(a.get("halbduplex_nachlauf_s", 0.2))

    @staticmethod
    def _im_hintergrund(funktion, verzoegerung: float = 0.0):
        def lauf():
            if verzoegerung:
                time.sleep(verzoegerung)
            try:
                funktion()
            except Exception:  # noqa: BLE001
                log.warning("Bluetooth-Steuerung fehlgeschlagen", exc_info=True)
        threading.Thread(target=lauf, daemon=True).start()

    def _unterbrechen(self):
        self.abbruch.set()
        self.stimme.abbrechen()

    # ------------------------------------------------------------ Ein Durchgang

    def _durchgang(self, pcm: np.ndarray, abbruch: threading.Event):
        from .sprechen import SatzSplitter

        self.nachfrage_erlaubt = False
        self.leds.setzen("denken")
        try:
            text = self.stt.transkribieren(pcm)
        except Exception:  # noqa: BLE001
            log.exception("Spracherkennung fehlgeschlagen")
            self.leds.setzen("fehler")
            self.stimme.sagen("Ich konnte dich gerade nicht verstehen, die Spracherkennung ist nicht erreichbar.")
            return
        if abbruch.is_set():
            return
        if not text:
            self._ton(audio.ton_ende)
            return
        text = wakeword_entfernen(text, self.cfg["wakeword"]["modell"])
        if not text:
            self._ton(audio.ton_ende)
            return
        log.info("Du: %s", text)
        self.letzte_frage, self.letzte_antwort, self.letzte_zeit = text, "", time.time()
        if STOPPWOERTER.match(text.strip()):
            self._ton(audio.ton_ende)
            return

        splitter = SatzSplitter(self.stimme.sagen)
        werkzeuge = getattr(self, "werkzeuge", None)
        if werkzeuge is not None:
            werkzeuge.aktion_ausgefuehrt = False
        try:
            antwort = self.gehirn.fragen(text, splitter.feed, abbruch)
            if not abbruch.is_set():
                splitter.flush()
            log.info("%s: %s", self.cfg["assistent"]["name"], antwort.strip())
            self.letzte_antwort = antwort.strip()
            self.nachfrage_erlaubt = nachfrage_noetig(
                antwort, self.cfg["aufnahme"].get("nachfrage_modus", "aus"),
                bool(werkzeuge is not None and werkzeuge.aktion_ausgefuehrt))
        except Exception as e:  # noqa: BLE001
            log.exception("Claude-Anfrage fehlgeschlagen")
            self.leds.setzen("fehler")
            if not abbruch.is_set():
                self.stimme.sagen(self._fehlertext(e))

    @staticmethod
    def _fehlertext(e: Exception) -> str:
        import anthropic
        import httpx

        if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (401, 403):
            return "Mein KI-Server lehnt den Schlüssel ab. Bitte prüfe LOKAL_API_KEY in der Datei punkt e n v."
        if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
            return "Ich erreiche meinen KI-Server gerade nicht."
        if isinstance(e, httpx.ReadTimeout):
            return "Mein KI-Server antwortet gerade nicht rechtzeitig."

        if isinstance(e, anthropic.AuthenticationError):
            return "Mein API-Schlüssel für Claude funktioniert nicht. Bitte prüfe die Datei punkt e n v."
        if isinstance(e, anthropic.RateLimitError):
            return "Ich habe gerade zu viele Anfragen gestellt. Versuch es gleich nochmal."
        if isinstance(e, (anthropic.APIConnectionError, anthropic.APITimeoutError)):
            return "Ich erreiche gerade das Internet nicht."
        return "Da ist etwas schiefgegangen. Versuch es bitte nochmal."

    # ------------------------------------------------------------ Hauptschleife

    def starten(self):
        name = self.cfg["assistent"]["name"]
        from .audioweg import starten_falls_pipewire

        self.audioweg = starten_falls_pipewire(self.cfg)
        port = int(self.cfg.get("steuerung", {}).get("port", 0) or 0)
        if port:
            from .steuerung import steuerung_starten

            try:
                steuerung_starten(self, port)
            except OSError as e:
                log.warning("Steuer-Schnittstelle auf Port %d nicht gestartet: %s", port, e)
        self.mikro.start()
        log.info("%s ist bereit. Wake Word: %s", name, self.cfg["wakeword"]["modell"])
        self._ton(audio.ton_nachfrage)
        unterbrechen = self.cfg["wakeword"]["unterbrechen"]
        halbduplex = self.cfg["audio"].get("halbduplex", False)
        if halbduplex:
            log.info("Halbduplex: Mikrofon ist taub, solange der Lautsprecher spielt")

        # Das Wake Word wird erst ein paar hundert ms nach dem Wort erkannt. Wer in einem Atemzug
        # weiterredet ("Alexa wann wurde …"), hat dann schon angefangen: diese Frames mitnehmen.
        # Das Wake Word selbst landet so mit in der Aufnahme und wird nach der Erkennung entfernt.
        letzte = deque(maxlen=VORLAUF_FRAMES)
        while self.laeuft:
            frame = self.mikro.lesen(timeout=0.3)
            if halbduplex and frame is not None:
                # Mikrofon ohne Echounterdrückung: eigene Sprache nicht hören (Signaltöne schon)
                if self.stimme.spricht():
                    self._stumm_bis = time.monotonic() + self._nachlauf()
                    frame = None
                elif time.monotonic() < self._stumm_bis:
                    frame = None

            if self.zustand == "zuhoeren":
                if frame is None:
                    if self.aufnahme.abgelaufen():
                        self._bereit(ton=True)
                    continue
                status = self.aufnahme.feed(frame)
                if status == "fertig":
                    self.zustand = "arbeiten"
                    self.abbruch = threading.Event()
                    self.arbeiter = threading.Thread(
                        target=self._durchgang, args=(self.aufnahme.audio, self.abbruch), daemon=True)
                    self.arbeiter.start()
                elif status in ("timeout", "leer"):
                    if status == "leer":
                        log.info("Nur Geräusch, keine Sprache – verworfen")
                    self._bereit(ton=True)
                continue

            if frame is not None:
                letzte.append(frame)
                rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) + 1e-9
                self.pegel_db = 0.7 * self.pegel_db + 0.3 * (20 * np.log10(rms / 32768))
                wake = self.wakeword.erkannt(frame)
                self.score_verlauf.append(float(getattr(self.wakeword, "letzter_score", 0.0)))
                if wake and (self.zustand == "bereit" or unterbrechen):
                    if self.zustand == "arbeiten" or self.stimme.beschaeftigt():
                        log.info("Unterbrochen")
                        self._unterbrechen()
                    if self._musik_pausieren:
                        self._im_hintergrund(self.werkzeuge.bt.musik_pausieren)
                    self._zuhoeren(nachfrage=False, vorlauf=list(letzte))
                    letzte.clear()
                    continue

            if self.zustand == "arbeiten":
                fertig = self.arbeiter is None or not self.arbeiter.is_alive()
                if fertig and not self.stimme.beschaeftigt():
                    if self.nachfrage_erlaubt and self.cfg["aufnahme"]["nachfrage_s"] > 0 \
                            and not self.abbruch.is_set():
                        self._zuhoeren(nachfrage=True)
                    else:
                        self._bereit()

    def beenden(self, *_):
        self.laeuft = False
        self._unterbrechen()
        self.leds.setzen("bereit")


# ---------------------------------------------------------------- Testmodi

def textmodus(cfg: dict, laut: bool):
    from .gehirn import gehirn_erstellen
    from .sprechen import SatzSplitter
    from .werkzeuge import Werkzeuge

    stimme = None
    if laut:
        from .sprechen import Piper, Stimme

        tts = Piper(cfg["stimmen_ordner"], cfg["tts"]["stimme"], cfg["tts"]["tempo"])
        ls = audio.Lautsprecher(cfg["audio"]["ausgang"], tts.rate, cfg["audio"]["ausgangskanaele"],
                                cfg["audio"]["lautstaerke"], cfg["audio"].get("wachhalten", False))
        stimme = Stimme(tts, ls)

    def ansage(text):
        print(f"\n⏰ {text}")
        if stimme:
            stimme.sagen(text)

    werkzeuge = Werkzeuge(cfg, ansage=ansage, lautsprecher=stimme.lautsprecher if stimme else None,
                          zwischendurch=(stimme.sagen if stimme else print))
    gehirn = gehirn_erstellen(cfg, werkzeuge)
    print(f"Textmodus – schreib eine Frage an {cfg['assistent']['name']} (leere Zeile beendet).")
    while True:
        try:
            frage = input("\nDu: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not frage:
            break
        print(f"{cfg['assistent']['name']}: ", end="", flush=True)
        splitter = SatzSplitter(stimme.sagen) if stimme else None

        def ausgabe(t):
            print(t, end="", flush=True)
            if splitter:
                splitter.feed(t)

        gehirn.fragen(frage, ausgabe)
        if splitter:
            splitter.flush()
        print()
        while stimme and stimme.beschaeftigt():
            time.sleep(0.1)


def test_mikro(cfg: dict):
    from .hoeren import WakeWord

    w = cfg["wakeword"]
    ww = WakeWord(w["modell"], w["schwelle"], w.get("vad_schwelle", 0))
    mikro = audio.Mikrofon(cfg["audio"]["eingang"], cfg["audio"]["eingangskanaele"], cfg["audio"]["kanal"],
                           cfg["audio"].get("mikro_verstaerkung", 1.0))
    mikro.start()
    print("Sprich ins Mikrofon und sag das Wake Word. Strg+C beendet.")
    try:
        while True:
            frame = mikro.lesen(1.0)
            if frame is None:
                print("Keine Audiodaten – Gerät/Kanal prüfen.")
                continue
            pegel = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
            score = ww.pruefen(frame)
            balken = "█" * int(min(40, pegel / 250))
            print(f"\rPegel {pegel:6.0f} {balken:<40} Wake {score:4.2f}{'  <<< ERKANNT' if score >= w['schwelle'] else '':14}",
                  end="", flush=True)
    except KeyboardInterrupt:
        print()
    finally:
        mikro.stop()


def test_sprache(cfg: dict, text: str):
    from .sprechen import Piper, Stimme

    tts = Piper(cfg["stimmen_ordner"], cfg["tts"]["stimme"], cfg["tts"]["tempo"])
    ls = audio.Lautsprecher(cfg["audio"]["ausgang"], tts.rate, cfg["audio"]["ausgangskanaele"],
                            cfg["audio"]["lautstaerke"], cfg["audio"].get("wachhalten", False))
    ls.abspielen(audio.ton_zuhoeren(tts.rate))
    stimme = Stimme(tts, ls)
    stimme.sagen(text)
    time.sleep(0.2)
    while stimme.beschaeftigt():
        time.sleep(0.1)
    time.sleep(0.3)


def systemprompt_befehl(cfg: dict, anlegen: bool):
    from pathlib import Path

    from .gehirn import PLATZHALTER, SYSTEM_VORLAGE, GehirnBasis, vorlage_laden
    from .werkzeuge import Werkzeuge

    if anlegen:
        pfad = Path(cfg["assistent"].get("systemprompt_datei") or "systemprompt.txt")
        if not pfad.is_absolute():
            pfad = Path(cfg["basis_ordner"]) / pfad
        if pfad.exists():
            print(f"{pfad} gibt es schon – nicht überschrieben. Zum Neuanlegen erst löschen.")
            return
        kopf = ("# Eigene Vorlage für den Systemprompt. Wird bei jeder Frage neu gelesen – kein Neustart nötig.\n"
                "# Platzhalter, die das Programm füllt: " + ", ".join("{" + k + "}" for k in PLATZHALTER) + "\n"
                "# Zurück zur eingebauten Vorlage: diese Datei löschen.\n\n")
        pfad.write_text(kopf + SYSTEM_VORLAGE, encoding="utf-8")
        print(f"Angelegt: {pfad}\nBearbeiten mit:  nano {pfad}")
        return
    w = Werkzeuge(cfg, ansage=print)
    g = GehirnBasis(cfg, w, cfg["lokal"] if cfg.get("gehirn") == "lokal" else cfg["claude"],
                    websuche=w.web_aktiv or (cfg.get("gehirn") == "claude" and bool(cfg["claude"].get("websuche"))))
    fest, kontext = g._system_texte()
    _, quelle = vorlage_laden(cfg)
    print(f"# Vorlage: {quelle or 'eingebaut'}\n")
    print(fest)
    print("\n# Wird bei jeder Frage ergänzt:\n" + kontext)


def main():
    p = argparse.ArgumentParser(description="Wohnzimmer-Assistent mit Claude als Gehirn")
    p.add_argument("--config", help="Pfad zur config.yaml")
    p.add_argument("--text", action="store_true", help="Chat im Terminal")
    p.add_argument("--laut", action="store_true", help="im Textmodus Antworten sprechen")
    p.add_argument("--geraete", action="store_true", help="Audiogeräte auflisten")
    p.add_argument("--test-mikro", action="store_true")
    p.add_argument("--test-sprache", metavar="TEXT")
    p.add_argument("--test-ha", action="store_true", help="Home-Assistant-Verbindung prüfen")
    p.add_argument("--systemprompt", action="store_true", help="fertigen Systemprompt anzeigen")
    p.add_argument("--systemprompt-anlegen", action="store_true",
                   help="eingebaute Vorlage nach systemprompt.txt kopieren, um sie zu bearbeiten")
    p.add_argument("--debug", action="store_true")
    args = p.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    for laut in ("httpx", "httpcore", "anthropic", "urllib3", "primp", "ddgs"):
        logging.getLogger(laut).setLevel(logging.WARNING)

    cfg = laden(args.config)
    from .sprechen import woerterbuch_setzen

    woerterbuch_setzen(cfg["tts"].get("aussprache"))

    if args.systemprompt or args.systemprompt_anlegen:
        systemprompt_befehl(cfg, anlegen=args.systemprompt_anlegen)
        return
    if args.geraete:
        import sounddevice as sd

        print(sd.query_devices())
        return
    if args.text:
        if not args.debug:
            logging.getLogger().setLevel(logging.WARNING)
        textmodus(cfg, args.laut)
        return
    if args.test_mikro:
        test_mikro(cfg)
        return
    if args.test_ha:
        from .werkzeuge import Werkzeuge

        w = Werkzeuge(cfg, ansage=print)
        if not w.ha_aktiv:
            print("Home Assistant nicht eingerichtet: url in config.yaml und HA_TOKEN in .env setzen.")
            return
        print(w.ha_testen())
        return
    if args.test_sprache:
        test_sprache(cfg, args.test_sprache)
        return

    assistent = Assistent(cfg)
    signal.signal(signal.SIGTERM, assistent.beenden)
    signal.signal(signal.SIGINT, assistent.beenden)
    assistent.starten()
    time.sleep(0.3)
    sys.exit(0)


if __name__ == "__main__":
    main()
