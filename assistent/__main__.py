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

_STOPP = (r"(?:(?:bitte|jetzt)[\s,]+)?"
          r"(?:stopp?|halt|abbrechen|aufhören|hör auf|ruhe|sei still|sei ruhig|nichts|vergiss es|"
          r"danke(?: dir| schön| sehr)?|das wars?|das war's|tschüss)"
          r"(?:[\s,]+(?:bitte|jetzt|mal))?")
# Auch wiederholt ("Stopp, stopp!"), aber nichts mit Ziel: "Stopp die Musik" ist ein Befehl
STOPPWOERTER = re.compile(rf"^{_STOPP}(?:[\s,.!]+{_STOPP})*[\s.!…]*$", re.IGNORECASE)
# Davon die, die laufende Musik anhalten („Alexa, Stopp“) – „nichts“, „danke“, „vergiss es“ lassen sie weiterlaufen
MUSIK_STOPP = re.compile(r"\b(stopp?|halt|abbrechen|aufhören|hör auf|ruhe|sei still|sei ruhig)\b", re.IGNORECASE)


VORLAUF_FRAMES = 15  # 1,2 s vor der Erkennung
KLINGEL_PAUSE_S = 1.5  # Pause zwischen den Piep-Folgen eines abgelaufenen Timers


# So schreiben Spracherkenner (gerade Vosk und Parakeet ohne Wortliste) die englischen Wake Words gern
WAKEWORD_VARIANTEN = {
    "jarvis": [r"jahr\s?bis", r"jar\s?wis", r"jar\s?bis", r"dschar\s?wis", r"tschar\s?wis", r"charvis"],
    "alexa": [r"alexia", r"aleksa", r"elexa"],
    "mycroft": [r"mai\s?kroft", r"my\s?kraft", r"mai\s?kraft"],
    "rhasspy": [r"raspi", r"rasp\s?ie", r"ras\s?pi"],
    "hey:vorne": [r"(?:hey|hei|hay|he|ey)"],
}


UNSCHARF_AB = 0.5   # Ähnlichkeit der ersten Wörter zum Wake Word, ab der sie als Verschreibung gelten


def _unscharf_entfernen(text: str, woerter: list[str]) -> str:
    """"herr jahres wie spät" → "wie spät": die ersten 1–3 Wörter, die dem Wake Word am ähnlichsten sind.
    Nur aufrufen, wenn das Gespräch per Wake Word begann – dann steht es sicher am Anfang der Aufnahme."""
    import difflib

    def buchstaben(s: str) -> str:
        return re.sub(r"[^a-zäöüß]", "", s.lower())

    ziele = {buchstaben("".join(woerter)), buchstaben(woerter[-1])}
    teile = text.split()
    beste, anzahl = 0.0, 0
    for k in range(1, min(3, len(teile) - 1) + 1):   # mindestens ein Wort muss übrig bleiben
        anfang = buchstaben(" ".join(teile[:k]))
        for ziel in ziele:
            wert = difflib.SequenceMatcher(None, anfang, ziel).ratio()
            if wert > beste:
                beste, anzahl = wert, k
    if beste < UNSCHARF_AB:
        return text
    rest = " ".join(teile[anzahl:]).lstrip(" ,.!?:;-")
    log.info("Wake Word als %r erkannt und entfernt (Ähnlichkeit %.2f)", " ".join(teile[:anzahl]), beste)
    return rest


def wakeword_entfernen(text: str, modell: str, unscharf: bool = False) -> str:
    """"Alexa, wann wurde …" → "wann wurde …". Name aus dem Modell: alexa, hey_jarvis, …/hey_claude.onnx.
    unscharf=True (Gespräch per Wake Word gestartet): auch ähnlich klingende Verschreibungen entfernen."""
    from pathlib import Path

    name = Path(str(modell)).stem.lower()
    name = re.sub(r"_v\d+(\.\d+)*$", "", name)
    woerter = [w for w in re.split(r"[_\-\s]+", name) if w]
    if not woerter:
        return text.strip()
    # Hauptwort auch ohne "hey"; ähnliche Schreibweisen der Spracherkennung zulassen
    kern = "(?:" + "|".join([re.escape(woerter[-1])] + WAKEWORD_VARIANTEN.get(woerter[-1], [])) + ")"
    vorne = (r"(?:" + r"[\s,]*".join(WAKEWORD_VARIANTEN.get(w + ":vorne", [re.escape(w)])[0] for w in woerter[:-1])
             + r"[\s,]*)?") if len(woerter) > 1 else ""
    muster = re.compile(r"^\W*" + vorne + kern + r"\w{0,2}\b[\s,.!?:;-]*", re.IGNORECASE)
    rest = muster.sub("", text.strip(), count=1)
    if unscharf and rest == text.strip():
        rest = _unscharf_entfernen(rest, woerter)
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
    _mit_wakeword = False      # begann das laufende Gespräch mit dem Wake Word (nicht Nachfrage, nicht App)?
    _vorab = None              # Spracherkennung, die schon in der Sprechpause läuft (hoeren.VorabErkennung)
    _messung: dict | None = None   # Zeitpunkte des laufenden Durchgangs
    _klingelt = 0                  # so viele abgelaufene Timer piepen gerade
    score_verlauf: deque = deque(maxlen=12)

    def __init__(self, cfg: dict):
        from .gehirn import gehirn_erstellen
        from .hoeren import Aufnahme, WakeWord, stt_erstellen
        from .leds import Leds
        from .sprechen import Stimme, tts_erstellen
        from .werkzeuge import Werkzeuge

        self.cfg = cfg
        a, au, w = cfg["audio"], cfg["aufnahme"], cfg["wakeword"]
        self.leds = Leds(cfg["leds"]["aktiv"], cfg["leds"]["helligkeit"])
        self.tts = tts_erstellen(cfg)
        self.lautsprecher = audio.Lautsprecher(a["ausgang"], self.tts.rate, a["ausgangskanaele"], a["lautstaerke"],
                                              a.get("wachhalten", False))
        self.stimme = Stimme(self.tts, self.lautsprecher, beim_sprechen=lambda: self.leds.setzen("sprechen"))
        self._klingeln_stopp = threading.Event()
        self.werkzeuge = Werkzeuge(cfg, ansage=self.ansage, lautsprecher=self.lautsprecher,
                                    zwischendurch=self.stimme.sagen, fuellen=self._fuellsatz)
        self.werkzeuge.klingeln_stoppen = self.klingeln_stoppen
        self.gehirn = gehirn_erstellen(cfg, self.werkzeuge)
        self.stt = stt_erstellen(cfg)
        self.wakeword = WakeWord(w["modell"], w["schwelle"], w.get("vad_schwelle", 0))
        self.aufnahme = Aufnahme(au["vad_aggressivitaet"], au["stille_ende_ms"], au["max_sekunden"])
        self.mikro = audio.Mikrofon(a["eingang"], a["eingangskanaele"], a["kanal"], a.get("mikro_verstaerkung", 1.0))
        self._einstellungen_loggen()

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
        """Für Timer: Alarm spielen und Text sprechen (auch aus anderen Threads), dann weiter piepen, bis
        timer.klingeldauer_s um ist oder jemand das Wake Word sagt (läuft im Thread des Timers)."""
        self._klingeln_stopp.clear()
        self._klingelt += 1
        self._musik_gespraech(True)
        try:
            self._ton(audio.ton_alarm)
            self.stimme.sagen(text)
            ende = time.monotonic() + float((self.cfg.get("timer") or {}).get("klingeldauer_s", 600) or 0)
            while time.monotonic() < ende and not self._klingeln_stopp.is_set():
                # erst fertig sprechen bzw. piepen, dann eine Pause – in der hört das Mikro das Wake Word gut
                while self.stimme.beschaeftigt() and not self._klingeln_stopp.is_set():
                    self._klingeln_stopp.wait(0.1)
                if self._klingeln_stopp.wait(KLINGEL_PAUSE_S) or time.monotonic() >= ende:
                    break
                self._ton(lambda rate: audio.ton_alarm(rate, 2))
        finally:
            self._klingelt -= 1
        if self._klingelt <= 0 and getattr(self, "zustand", "bereit") == "bereit":
            self._musik_gespraech(False)   # sonst setzt _bereit() sie fort, wenn das Gespräch vorbei ist
        if self._klingeln_stopp.is_set():
            log.info("Klingeln gestoppt")

    def klingeln_stoppen(self) -> bool:
        """Klingelnde Timer stoppen; True = es hat gerade geklingelt."""
        if self._klingelt <= 0:
            return False
        self._klingeln_stopp.set()
        self.lautsprecher.stop()
        return True

    def _fuellsatz(self):
        """„Moment, ich schau nach.“ – sofort und vorab gerechnet, wenn eine Websuche startet. Nur einmal je Frage
        und nur, solange noch nichts gesagt wurde."""
        satz = str(self.cfg["tts"].get("fuellsatz") or "")
        m = self._messung
        if not satz or m is None or m.get("fuellsatz") or "erster_satz" in m:
            return
        m["fuellsatz"] = True
        vorgerechnet = getattr(self.stimme, "vorgerechnet_sagen", None)
        if vorgerechnet is not None and vorgerechnet(satz):
            log.info("Füllsatz nach %.1fs: %r", time.monotonic() - m["start"], satz)

    def _vorab_pruefen(self):
        """Spracherkennung schon in der Sprechpause starten; spricht man weiter, wird sie verworfen."""
        ab_ms = int(self.cfg["aufnahme"].get("vorab_erkennung_ms", 0) or 0)
        if not ab_ms or not getattr(self.stt, "vorab_geeignet", False):
            return
        if self._vorab is not None and self.aufnahme.sprache_ms != self._vorab.sprache_ms:
            self._vorab = None           # weitergesprochen: das alte Ergebnis passt nicht mehr
        if self._vorab is None and self.aufnahme.vorab_moeglich(ab_ms):
            from .hoeren import VorabErkennung

            self._vorab = VorabErkennung(self.stt, self.aufnahme.audio, self.aufnahme.sprache_ms)

    def _zuhoeren(self, nachfrage: bool, vorlauf: list | None = None):
        self.wakeword.zuruecksetzen()
        self._mit_wakeword = not nachfrage
        self._vorab = None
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
        self._musik_gespraech(False)

    def _stoppwort_musik(self, text: str) -> bool:
        """„Alexa, Stopp“ hält laufende Musik an (sonst liefe sie nach dem Gespräch weiter). „Nichts“, „danke“ nicht."""
        musik = getattr(getattr(self, "werkzeuge", None), "_musik", None)
        if musik is None or not MUSIK_STOPP.search(text):
            return False
        return musik.stoppwort()

    def _musik_gespraech(self, beginnt: bool):
        """Musik vom NAS anhalten (bzw. leiser), solange der Assistent zuhört oder spricht. Gibt es noch kein
        Musik-Objekt, lief seit dem Start keine Musik – dann ist nichts zu tun."""
        musik = getattr(getattr(self, "werkzeuge", None), "_musik", None)
        if musik is None:
            return
        try:
            musik.assistent_beginnt() if beginnt else musik.assistent_fertig()
        except Exception:  # noqa: BLE001
            log.warning("Musik %s fehlgeschlagen", "anhalten" if beginnt else "fortsetzen", exc_info=True)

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

    def _einstellungen_loggen(self):
        """Beim Start einmal alles, was eine Antwort bestimmt – damit im Log steht, womit gearbeitet wird."""
        c = self.cfg
        a, w, au = c["audio"], c["wakeword"], c["aufnahme"]
        log.info("Einstellung Wake Word: %s, Schwelle %.2f, Unterbrechen %s", w["modell"], float(w["schwelle"]),
                 "an" if w.get("unterbrechen") else "aus")
        log.info("Einstellung Mikrofon: %s (Kanal %s, Verstärkung %s), Halbduplex %s", a["eingang"], a["kanal"],
                 a.get("mikro_verstaerkung", 1.0), "an" if a.get("halbduplex") else "aus")
        log.info("Einstellung Aufnahme: Ende nach %d ms Stille, höchstens %d s, Nachfrage %s",
                 int(au["stille_ende_ms"]), int(au["max_sekunden"]), au.get("nachfrage_modus", "aus"))
        for teil, obj in (("Spracherkennung", getattr(self, "stt", None)), ("Gehirn", getattr(self, "gehirn", None)),
                          ("Sprachausgabe", getattr(self, "tts", None))):
            log.info("Einstellung %s: %s", teil, getattr(obj, "beschreibung", "") or type(obj).__name__)
        log.info("Einstellung Lautsprecher: %s, Lautstärke %s %%", a["ausgang"], a["lautstaerke"])

    # ------------------------------------------------------------ Ein Durchgang

    def _durchgang(self, pcm: np.ndarray, abbruch: threading.Event, vorab=None):
        from .sprechen import SatzSplitter

        self.nachfrage_erlaubt = False
        self.leds.setzen("denken")
        messung = {"start": time.monotonic(), "stille_s": float(self.cfg["aufnahme"]["stille_ende_ms"]) / 1000}
        self._messung = messung
        if hasattr(self.stimme, "messung_starten"):
            self.stimme.messung_starten(messung)
        try:
            text = vorab.ergebnis() if vorab is not None else None
            if text is not None:
                messung["stt_vorab"] = True
                log.info("Spracherkennung: Ergebnis aus der Sprechpause genutzt (%.1fs vor dem Aufnahme-Ende gestartet)",
                         messung["start"] - vorab.t0)
            else:
                text = self.stt.transkribieren(pcm)
            messung["stt_ende"] = time.monotonic()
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
        text = wakeword_entfernen(text, self.cfg["wakeword"]["modell"], unscharf=self._mit_wakeword)
        if not text:
            self._ton(audio.ton_ende)
            return
        log.info("Du: %s", text)
        self.letzte_frage, self.letzte_antwort, self.letzte_zeit = text, "", time.time()
        if STOPPWOERTER.match(text.strip()):
            self._stoppwort_musik(text)
            self._ton(audio.ton_ende)
            return

        def sagen(satz: str):
            if not abbruch.is_set():     # nach einem Abbruch kommt kein Wort mehr
                messung.setdefault("erster_satz", time.monotonic())
                self.stimme.sagen(satz)

        splitter = SatzSplitter(sagen)

        def weiter(stueck: str):
            if stueck.strip():
                messung.setdefault("erstes_wort", time.monotonic())
            splitter.feed(stueck)
        werkzeuge = getattr(self, "werkzeuge", None)
        if werkzeuge is not None:
            werkzeuge.aktion_ausgefuehrt = False
        try:
            antwort = self.gehirn.fragen(text, weiter, abbruch)
            log.info("%s: %s", self.cfg["assistent"]["name"], antwort.strip())
            if abbruch.is_set():         # nichts mehr sprechen, keine Nachfrage
                return
            splitter.flush()
            modus = self.cfg["aufnahme"].get("nachfrage_modus", "aus")
            if getattr(self.gehirn, "quittung", False):   # Smart-Home-Aktion erledigt: Ton statt Antwort
                self._ton(audio.ton_bestaetigung)
                if "stt_ende" in messung:
                    log.info("Zeiten: Bestätigungston %.1fs nach Ende der Aufnahme – Spracherkennung %.1fs, "
                             "Gehirn mit Aktion %.1fs", time.monotonic() - messung["start"],
                             messung["stt_ende"] - messung["start"], time.monotonic() - messung["stt_ende"])
                self.letzte_antwort = antwort.strip() or "(Bestätigungston)"
                self.nachfrage_erlaubt = modus == "immer"
                return
            self.letzte_antwort = antwort.strip()
            self.nachfrage_erlaubt = nachfrage_noetig(
                antwort, modus, bool(werkzeuge is not None and werkzeuge.aktion_ausgefuehrt))
        except Exception as e:  # noqa: BLE001
            from .gehirn import ServerFehler

            if isinstance(e, ServerFehler):
                log.error("KI-Server meldet einen Fehler: %s", e)
            else:
                log.exception("Anfrage an das Gehirn fehlgeschlagen")
            self.leds.setzen("fehler")
            if not abbruch.is_set():
                self.stimme.sagen(self._fehlertext(e))

    @staticmethod
    def _fehlertext(e: Exception) -> str:
        import anthropic
        import httpx

        from .gehirn import ServerFehler

        if isinstance(e, ServerFehler):
            if re.search(r"\bRAM\b|memory|speicher", str(e), re.IGNORECASE):
                return "Mein KI-Server hat gerade zu wenig Arbeitsspeicher. Versuch es gleich nochmal."
            return "Mein KI-Server meldet gerade einen Fehler. Versuch es gleich nochmal."
        bei_openai = isinstance(e, httpx.HTTPStatusError) and e.request.url.host.endswith("openai.com")
        if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (401, 403):
            if bei_openai:
                return "OpenAI lehnt den Schlüssel ab. Bitte prüfe OPENAI_API_KEY in der Datei punkt e n v."
            return "Mein KI-Server lehnt den Schlüssel ab. Bitte prüfe LOKAL_API_KEY in der Datei punkt e n v."
        if bei_openai and e.response.status_code == 429:
            return "OpenAI nimmt gerade keine Anfragen an: zu viele auf einmal, oder das Guthaben ist aufgebraucht."
        if bei_openai and e.response.status_code == 404:
            return "OpenAI kennt das eingestellte Modell nicht. Bitte wähle im Webinterface ein anderes."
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
        werkzeuge = getattr(self, "werkzeuge", None)
        if getattr(werkzeuge, "musik_moeglich", lambda: False)():
            _ = werkzeuge.musik   # Wachhund starten: liest die Sammlung beim ersten Mal und dann täglich ein
        aufwaermen = getattr(self.gehirn, "aufwaermen", None)
        if aufwaermen:
            threading.Thread(target=aufwaermen, name="aufwaermen", daemon=True).start()
        fuellsatz = str(self.cfg["tts"].get("fuellsatz") or "")
        if fuellsatz and hasattr(self.stimme, "vorrechnen"):
            self.stimme.vorrechnen(fuellsatz)   # im Stimmen-Thread, verzögert den Start nicht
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
                if status == "aufnahme":
                    self._vorab_pruefen()
                if status == "fertig":
                    self.zustand = "arbeiten"
                    if self.cfg["aufnahme"].get("verstanden_ton", True):
                        self._ton(audio.ton_verstanden)
                    vorab, self._vorab = self._vorab, None
                    if vorab is not None and vorab.sprache_ms != self.aufnahme.sprache_ms:
                        vorab = None
                    self.abbruch = threading.Event()
                    self.arbeiter = threading.Thread(
                        target=self._durchgang, args=(self.aufnahme.audio, self.abbruch, vorab), daemon=True)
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
                if wake and self.klingeln_stoppen():
                    log.info("Wake Word: klingelnden Timer gestoppt")
                if wake and (self.zustand == "bereit" or unterbrechen):
                    if self.zustand == "arbeiten" or self.stimme.beschaeftigt():
                        log.info("Unterbrochen")
                        self._unterbrechen()
                    if self._musik_pausieren:
                        self._im_hintergrund(self.werkzeuge.bt.musik_pausieren)
                    self._musik_gespraech(True)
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
        musik = getattr(getattr(self, "werkzeuge", None), "_musik", None)
        if musik is not None:
            musik.beenden()
        self._unterbrechen()
        self.leds.setzen("bereit")


# ---------------------------------------------------------------- Testmodi

def textmodus(cfg: dict, laut: bool):
    from .gehirn import gehirn_erstellen
    from .sprechen import SatzSplitter
    from .werkzeuge import Werkzeuge

    stimme = None
    if laut:
        from .sprechen import Stimme, tts_erstellen

        tts = tts_erstellen(cfg)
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
        if gehirn.quittung:
            print("[Bestätigungston]", end="")
            if stimme:
                stimme.lautsprecher.abspielen(audio.ton_bestaetigung(stimme.tts.rate), sprache=False)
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
    from .sprechen import Stimme, tts_erstellen

    tts = tts_erstellen(cfg)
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
    wahl = cfg.get("gehirn") if cfg.get("gehirn") in ("lokal", "openai") else "claude"
    g = GehirnBasis(cfg, w, cfg[wahl], websuche=w.web_aktiv or (wahl == "claude" and bool(cfg["claude"].get("websuche"))))
    fest, kontext = g._system_texte()
    _, quelle = vorlage_laden(cfg)
    print(f"# Vorlage: {quelle or 'eingebaut'}\n")
    print(fest)
    print("\n# Wird bei jeder Frage ergänzt:\n" + kontext)


def systemprompt_vorlage_json(cfg: dict):
    """Für das Webinterface (System → Systemprompt): eingebaute und eigene Vorlage als eine JSON-Zeile."""
    import json

    from .gehirn import (KOMPAKT_AUFTRAG, PLATZHALTER, PLATZHALTER_KLEIN, SYSTEM_VORLAGE, kleine_vorlage_laden,
                         kompakt_fuer, vorlage_laden)

    text, quelle = vorlage_laden(cfg)
    klein, klein_quelle = kleine_vorlage_laden(cfg)
    # Kleine lokale Modelle laufen im Kompaktmodus mit eigener Kurzvorlage – dort gilt diese Vorlage nicht
    wahl = cfg.get("gehirn", "claude")
    abschnitt = cfg.get(wahl) or {} if wahl in ("lokal", "openai") else {}
    print(json.dumps({"eingebaut": SYSTEM_VORLAGE, "eigen": text if quelle else None, "datei": quelle or "",
                      "platzhalter": list(PLATZHALTER),
                      "klein": {"eingebaut": KOMPAKT_AUFTRAG, "eigen": klein if klein_quelle else None,
                                "datei": klein_quelle or "", "platzhalter": list(PLATZHALTER_KLEIN)},
                      "kompakt": bool(abschnitt) and kompakt_fuer(abschnitt),
                      "modell": str(abschnitt.get("modell") or "")}, ensure_ascii=False))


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
    p.add_argument("--systemprompt-vorlage", action="store_true",
                   help="Vorlage des Systemprompts als JSON (für das Webinterface)")
    p.add_argument("--werkzeuge", action="store_true", help="Werkzeuge der KI als JSON (für das Webinterface)")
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

    if args.werkzeuge:
        import json

        from .werkzeuge import werkzeug_uebersicht

        logging.getLogger().setLevel(logging.WARNING)   # das Webinterface liest stdout und stderr zusammen
        print(json.dumps(werkzeug_uebersicht(cfg), ensure_ascii=False))
        return
    if args.systemprompt_vorlage:
        logging.getLogger().setLevel(logging.WARNING)   # das Webinterface liest stdout und stderr zusammen
        systemprompt_vorlage_json(cfg)
        return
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
