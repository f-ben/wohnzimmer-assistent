"""Sprachausgabe mit Piper: Text aufbereiten, in Sätze teilen, synthetisieren."""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- Text aufbereiten

_ERSETZUNGEN = [
    (re.compile(r"https?://\S+"), ""),
    (re.compile(r"\[(\d+|[a-z])\]"), ""),            # Fußnoten wie [1]
    (re.compile(r"\*\*|__|`|#+ ?|^\s*[-*•]\s+", re.MULTILINE), ""),
    (re.compile(r"(\d)\s?°C"), r"\1 Grad"),
    (re.compile(r"°"), " Grad"),
    (re.compile(r"(\d)\s?%"), r"\1 Prozent"),
    (re.compile(r"km/h"), "Kilometer pro Stunde"),
    (re.compile(r"(\d)\s?€"), r"\1 Euro"),
    (re.compile(r"€\s?(\d[\d.,]*)"), r"\1 Euro"),
    (re.compile(r"\bz\.\s?B\."), "zum Beispiel"),
    (re.compile(r"\bd\.\s?h\."), "das heißt"),
    (re.compile(r"\bbzw\."), "beziehungsweise"),
    (re.compile(r"\bca\."), "circa"),
    (re.compile(r"\busw\."), "und so weiter"),
    (re.compile(r"\bggf\."), "gegebenenfalls"),
    (re.compile(r"\s&\s"), " und "),
    (re.compile(r"[*_~]"), ""),
    (re.compile(r"\s+"), " "),
]


_WOERTERBUCH: list[tuple[re.Pattern, str]] = []


def woerterbuch_setzen(eintraege: dict | None):
    """Wörter vor der Sprachausgabe ersetzen (ganze Wörter, Groß/klein egal): {"Showbiz": "Showgeschäft"}.

    Taugt für beides: unschöne Wörter durch deutsche ersetzen oder die Aussprache per Lautschrift
    erzwingen ("Toyota": "Tojota"). Längere Einträge zuerst, damit "Showbiz-Welt" vor "Show" greift.
    """
    _WOERTERBUCH.clear()
    for wort, ersatz in sorted((eintraege or {}).items(), key=lambda x: -len(str(x[0]))):
        wort = str(wort).strip()
        if wort:
            _WOERTERBUCH.append((re.compile(r"(?<!\w)" + re.escape(wort) + r"(?!\w)", re.IGNORECASE), str(ersatz)))


_EINER = ["", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun"]
_ZEHNER = ["", "zehn", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]
_TEENS = {11: "elf", 12: "zwölf", 13: "dreizehn", 14: "vierzehn", 15: "fünfzehn", 16: "sechzehn",
          17: "siebzehn", 18: "achtzehn", 19: "neunzehn"}


def _bis_99(n: int, am_ende: bool = True) -> str:
    if n == 0:
        return ""
    if n == 1:
        return "eins" if am_ende else "ein"
    if n in _TEENS:
        return _TEENS[n]
    if n < 10:
        return _EINER[n]
    z, e = divmod(n, 10)
    return (_EINER[e] + "und" if e else "") + _ZEHNER[z]


def jahreszahl(n: int) -> str:
    """1995 → neunzehnhundertfünfundneunzig (so spricht man Jahreszahlen von 1100 bis 1999)."""
    h, r = divmod(n, 100)
    return _bis_99(h, am_ende=False) + "hundert" + _bis_99(r)


# 1100–1999 als eigene Zahl (nicht Teil von 12.345, 1,5 oder 01995)
_JAHR = re.compile(r"(?<![\d.,])(1[1-9]\d\d)(?![\d]|[.,]\d)")


# 18:25 Uhr → achtzehn Uhr fünfundzwanzig (Spielstände wie 2:1 bleiben, Minuten brauchen zwei Ziffern)
# Mit "Uhr" dahinter immer; ohne nur nach "um/ab/bis/gegen …" – sonst wäre "endete 10:12" eine Uhrzeit
_UHRZEIT_MIT_UHR = re.compile(r"(?<![\d:.,])([01]?\d|2[0-4])[:.]([0-5]\d)\s*Uhr\b")
_UHRZEIT_OHNE_UHR = re.compile(r"\b(um|ab|bis|gegen|von|seit|und|zwischen) ([01]?\d|2[0-4]):([0-5]\d)(?![\d:])",
                               re.IGNORECASE)


def uhrzeit(h: int, m: int) -> str:
    stunde = "null" if h == 0 else _bis_99(h, am_ende=False)
    return f"{stunde} Uhr" + (f" {_bis_99(m)}" if m else "")


def _uhr_ersetzen(m: re.Match) -> str:
    return uhrzeit(int(m.group(1)), int(m.group(2)))


MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]
_MONAT_RE = "|".join(MONATE + ["Jänner"])
# 03.01.1969 / 3.1. → 3. Januar 1969 (nur mit plausiblen Werten, damit Versionen wie 1.2.3 bleiben)
_DATUM_ZIFFERN = re.compile(r"(?<![\d.,])(0?[1-9]|[12]\d|3[01])\.(0?[1-9]|1[0-2])\.((?:1[1-9]|20)\d\d)?(?!\d|\.\d)")
# "am 3. Januar" → "am dritten Januar"; das Wort davor bestimmt die Endung
_DATUM = re.compile(r"(?:\b(am|vom|zum|im|beim|dem|den|des|ab|bis|seit|der|die|das)\s+)?"
                    r"(?<![\d.,])(0?[1-9]|[12]\d|3[01])\.\s*(" + _MONAT_RE + r")\b", re.IGNORECASE)
_ORDNUNG = {1: "erst", 3: "dritt", 7: "siebt", 8: "acht"}


def ordnungszahl(n: int, endung: str = "e") -> str:
    """3 → dritte/dritten/dritter, 21 → einundzwanzigste …"""
    stamm = _ORDNUNG.get(n) or (_bis_99(n) + ("t" if n < 20 else "st"))
    return stamm + endung


_AUFZAEHLUNG = re.compile(r"^(\s*,\s*|\s+(und|oder|sowie)\s+|\s*,\s*(und|oder)\s+)$")


def _daten_vorlesen(text: str) -> str:
    """Wie _DATUM, aber Aufzählungen übernehmen die Endung: "am 7. und 8. Mai" → "am siebten und achten Mai"."""
    teile, pos, letzte_endung = [], 0, None
    for m in _DATUM.finditer(text):
        wort = m.group(1) or ""
        w = wort.lower()
        if w:
            endung = "e" if w in ("der", "die", "das") else "en"
        elif letzte_endung and _AUFZAEHLUNG.match(text[pos:m.start()]):
            endung = letzte_endung
        else:
            endung = "er"
        teile.append(text[pos:m.start()])
        teile.append((wort + " " if wort else "") + ordnungszahl(int(m.group(2)), endung) + " " + m.group(3))
        pos, letzte_endung = m.end(), endung
    teile.append(text[pos:])
    return "".join(teile)


def fuer_sprache(text: str) -> str:
    for muster, ersatz in _ERSETZUNGEN:
        text = muster.sub(ersatz, text)
    # "18:25 Uhr" / "um 18:25" / "18.25 Uhr" – "Uhr" dahinter wird mitgeschluckt, damit es nicht doppelt kommt
    text = _DATUM_ZIFFERN.sub(lambda m: f"{int(m.group(1))}. {MONATE[int(m.group(2)) - 1]}"
                             + (f" {m.group(3)}" if m.group(3) else ""), text)
    text = _daten_vorlesen(text)
    text = _UHRZEIT_MIT_UHR.sub(_uhr_ersetzen, text)
    text = _UHRZEIT_OHNE_UHR.sub(lambda m: f"{m.group(1)} {uhrzeit(int(m.group(2)), int(m.group(3)))}", text)
    text = _JAHR.sub(lambda m: jahreszahl(int(m.group(1))), text)
    for muster, ersatz in _WOERTERBUCH:
        text = muster.sub(lambda m, e=ersatz: e, text)
    return text.strip()


# ---------------------------------------------------------------- Satz-Splitter

_ABKUERZUNGEN = {
    "z.", "b.", "d.", "h.", "bzw.", "ca.", "usw.", "ggf.", "dr.", "nr.", "str.", "st.",
    "prof.", "inkl.", "evtl.", "vgl.", "u.", "a.", "jh.", "mio.", "mrd.", "min.", "max.", "etc.",
}
_GRENZE = re.compile(r"[.!?…]+[\"»«“”')]*\s+|\n+")


# Teilsatz-Grenzen: Komma, Semikolon, Doppelpunkt, Gedankenstrich (nicht 1,5 oder Bindestrich-Wörter)
_KLAUSEL = re.compile(r"[,;:](?=\s)\s*|\s[–—-]\s+")


class SatzSplitter:
    """Sammelt gestreamten Text und gibt fertige Sätze so früh wie möglich aus.

    Der erste Teil einer Antwort darf schon an einem Komma oder Gedankenstrich enden (ab erster_min Zeichen):
    Die Sprachausgabe braucht auf dem Pi für einen langen Satz mehrere Sekunden, ein kurzer Anfang ist
    schnell hörbar, und den Rest erzeugt sie, während der Anfang schon läuft. Später werden lange Sätze
    (ab lang_max Zeichen) an Kommas geteilt: Rechnet der CM4 fast in Echtzeit, entsteht sonst vor einem
    langen Satz eine Pause, weil er länger rechnet, als der vorige Satz zum Abspielen braucht.
    """

    def __init__(self, ausgabe: Callable[[str], None], min_laenge: int = 12, erster_min: int = 25,
                 lang_max: int = 90):
        self.ausgabe = ausgabe
        self.min_laenge = min_laenge
        self.erster_min = erster_min
        self.lang_max = lang_max
        self.puffer = ""
        self.erster = True

    def _satzgrenze(self):
        for m in _GRENZE.finditer(self.puffer):
            kandidat = self.puffer[: m.end()].strip()
            if self._gueltige_grenze(self.puffer[: m.start() + 1], kandidat, m.group()):
                return m
        return None

    def _teilsatzgrenze(self, bis: int):
        mindest = self.erster_min if self.erster else self.lang_max
        for m in _KLAUSEL.finditer(self.puffer, 0, bis):
            if len(self.puffer[: m.start()].strip()) >= mindest:
                return m
        return None

    def feed(self, text: str):
        self.puffer += text
        while True:
            satz = self._satzgrenze()
            teil = self._teilsatzgrenze(satz.start() if satz else len(self.puffer))
            if teil is not None:
                stueck = self.puffer[: teil.start()].rstrip() + ("," if teil.group().strip() == "," else "")
                self.puffer = self.puffer[teil.end():]
            elif satz is not None:
                stueck = self.puffer[: satz.end()].strip()
                self.puffer = self.puffer[satz.end():]
            else:
                return
            stueck = stueck.strip()
            if stueck:
                self.erster = False
                self.ausgabe(stueck)

    def _gueltige_grenze(self, bis_zeichen: str, kandidat: str, trenner: str) -> bool:
        if "\n" in trenner:
            return len(kandidat) > 0
        if len(kandidat) < self.min_laenge:
            return False
        vor = bis_zeichen.rstrip()
        if vor.endswith(".") and len(vor) >= 2 and vor[-2].isdigit():
            return False  # "am 5. Dezember", "3.000"
        letztes_wort = vor.split()[-1].lower() if vor.split() else ""
        return letztes_wort not in _ABKUERZUNGEN

    def flush(self):
        rest = self.puffer.strip()
        self.puffer = ""
        if rest:
            self.ausgabe(rest)


# ---------------------------------------------------------------- Piper

class Piper:
    def __init__(self, stimmen_ordner: Path, stimme: str, tempo: float = 1.0):
        try:
            from piper_tts import PiperVoice, SynthesisConfig
        except ImportError:  # ältere piper-tts-Versionen
            from piper import PiperVoice, SynthesisConfig

        pfad = Path(stimmen_ordner) / f"{stimme}.onnx"
        if not pfad.exists():
            raise FileNotFoundError(f"Stimme fehlt: {pfad} – install.sh lädt sie herunter.")
        self.stimme = PiperVoice.load(str(pfad))
        self.rate = self.stimme.config.sample_rate
        self.syn = SynthesisConfig(length_scale=1.0 / max(0.5, tempo))
        log.info("Stimme geladen: %s (%d Hz)", stimme, self.rate)

    def synthetisieren(self, text: str) -> np.ndarray:
        teile = [c.audio_float_array for c in self.stimme.synthesize(text, syn_config=self.syn)]
        if not teile:
            return np.zeros(0, dtype=np.float32)
        pause = np.zeros(int(self.rate * 0.12), dtype=np.float32)
        return np.concatenate(teile + [pause]).astype(np.float32)


class Stimme:
    """Eigener Thread: nimmt Sätze an, synthetisiert sie und reicht sie an den Lautsprecher."""

    def __init__(self, tts: Piper, lautsprecher, beim_sprechen: Callable[[], None] | None = None):
        self.tts = tts
        self.lautsprecher = lautsprecher
        self.beim_sprechen = beim_sprechen
        self._q: queue.Queue = queue.Queue()
        self._offen = 0
        self._generation = 0
        self._lock = threading.Lock()
        threading.Thread(target=self._lauf, name="stimme", daemon=True).start()

    def sagen(self, text: str):
        text = fuer_sprache(text)
        if text:
            with self._lock:
                self._offen += 1
                self._q.put((self._generation, text))

    def abbrechen(self):
        with self._lock:
            self._generation += 1
            while True:
                try:
                    self._q.get_nowait()
                    self._offen -= 1
                except queue.Empty:
                    break
        self.lautsprecher.stop()

    def beschaeftigt(self) -> bool:
        with self._lock:
            offen = self._offen > 0
        return offen or self.lautsprecher.beschaeftigt()

    def spricht(self) -> bool:
        """Wie beschaeftigt(), aber ohne Signaltöne – dafür muss das Mikro im Halbduplex nicht taub sein."""
        with self._lock:
            offen = self._offen > 0
        spricht = getattr(self.lautsprecher, "spricht", self.lautsprecher.beschaeftigt)
        return offen or spricht()

    def _lauf(self):
        while True:
            generation, text = self._q.get()
            try:
                if generation != self._generation:
                    continue
                t = time.monotonic()
                audio = self.tts.synthetisieren(text)
                dauer = time.monotonic() - t
                rate = getattr(self.tts, "rate", 0)
                if rate:
                    log.info("Sprachausgabe: %.1fs gerechnet für %.1fs Ton (%d Zeichen)",
                             dauer, len(audio) / rate, len(text))
                if generation == self._generation:
                    if self.beim_sprechen:
                        self.beim_sprechen()
                    self.lautsprecher.abspielen(audio)
            except Exception:  # noqa: BLE001
                log.exception("Sprachsynthese fehlgeschlagen")
            finally:
                with self._lock:
                    self._offen = max(0, self._offen - 1)
