"""Sprachausgabe mit Piper, Phonon (auf dem Pi oder einem Server im Heimnetz) oder den Clouds Gradium und ElevenLabs: Text aufbereiten, in Sätze teilen, synthetisieren."""
from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from pathlib import Path
from typing import Callable, Iterator

import numpy as np

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- Text aufbereiten

# Emojis und Bildzeichen samt Leerzeichen davor („klar ☀️.“ → „klar.“); dazu Hautton-, Verbinde- und Tastenzeichen
EMOJIS = re.compile("\\s*(?:[\U0001F000-\U0001FAFF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF\u200D\u20E3\uFE0E\uFE0F"
                    "\U000E0020-\U000E007F]\\s*)*[\U0001F000-\U0001FAFF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF\u200D\u20E3"
                    "\uFE0E\uFE0F\U000E0020-\U000E007F]")

_ERSETZUNGEN = [
    (EMOJIS, ""),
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
    # Nur noch Satzzeichen übrig („😅“, „…!“): nichts zu sprechen. Bens Sprachserver meldete dafür „the text is empty“,
    # und der Assistent wechselte deshalb für eine Minute auf die Ersatzstimme (Log 22.12.2026, 1:59).
    return text.strip() if re.search(r"\w", text) else ""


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
                 lang_max: int = 90, erster_satz_min: int = 6):
        self.ausgabe = ausgabe
        self.min_laenge = min_laenge
        self.erster_satz_min = erster_satz_min  # "51 Euro." soll gleich raus, nicht erst mit dem nächsten Satz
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
        if len(kandidat) < (self.erster_satz_min if self.erster else self.min_laenge):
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
        self.beschreibung = f"Piper auf dem Pi, Stimme {stimme}"
        log.info("Stimme geladen: %s (%d Hz)", stimme, self.rate)

    def synthetisieren(self, text: str) -> np.ndarray:
        teile = [c.audio_float_array for c in self.stimme.synthesize(text, syn_config=self.syn)]
        if not teile:
            return np.zeros(0, dtype=np.float32)
        pause = np.zeros(int(self.rate * 0.12), dtype=np.float32)
        return np.concatenate(teile + [pause]).astype(np.float32)


# ---------------------------------------------------------------- Phonon

class Phonon:
    """Gradium Phonon über das Paket ptts. Das deutsche Modell ist nur nicht-kommerziell nutzbar (CC BY-NC 4.0)
    und braucht beim ersten Laden ein HF_TOKEN in der .env."""

    def __init__(self, modell: str, stimme: str, threads: int = 2):
        import ptts   # lazy: nur laden, wenn Phonon auch benutzt wird

        if threads:
            ptts.set_num_threads(int(threads))   # muss vor dem Laden des Modells passieren
        self.modell = ptts.TTS(modell, lang="de", quant="q8")
        self.stimme = stimme
        self.rate = int(self.modell.sample_rate)
        self.beschreibung = f"Phonon auf dem Pi, Stimme {stimme}"
        self.synthetisieren("Hallo.")            # Stimme gleich laden, nicht erst bei der ersten Antwort
        log.info("Phonon geladen: %s, Stimme %s (%d Hz)", modell, stimme, self.rate)

    def synthetisieren(self, text: str) -> np.ndarray:
        try:
            ton = self.modell.synth(text, voice=self.stimme)
        except (KeyboardInterrupt, SystemExit, Exception):
            raise
        except BaseException as e:   # Abstürze in der Rust-Bibliothek sind keine Exception
            raise RuntimeError(f"Phonon ist abgestürzt: {e}") from e
        ton = np.asarray(ton, dtype=np.float32).reshape(-1)
        if not len(ton):
            return ton
        return np.concatenate([ton, np.zeros(int(self.rate * 0.12), dtype=np.float32)])


# ---------------------------------------------------------------- Gradium (Cloud)

def _umrechnen(ton: np.ndarray, von: int, nach: int) -> np.ndarray:
    if von == nach or not len(ton):
        return ton
    n = int(round(len(ton) * nach / von))
    return np.interp(np.arange(n) * von / nach, np.arange(len(ton)), ton).astype(np.float32)


class _MitReserve:
    """Sprachausgabe über das Netz. Antwortet die Gegenstelle nicht, spricht Piper – und für eine Weile gleich
    Piper, statt bei jedem Satz erneut zu warten."""

    rate = 24000
    NAME = ""
    PAUSE_NACH_FEHLER_S = 60
    beschreibung = ""

    def __init__(self, reserve: Callable[[], object]):
        self._reserve_bauen = reserve
        self._reserve = None
        self._gesperrt_bis = 0.0
        self.zuletzt = ""          # wer den letzten Satz wirklich gesprochen hat (fürs Log)

    def _anfragen(self, text: str) -> np.ndarray:
        raise NotImplementedError

    def synthetisieren(self, text: str) -> np.ndarray:
        if time.monotonic() >= self._gesperrt_bis:
            try:
                ton = self._anfragen(text)
                self.zuletzt = self.beschreibung
                return np.concatenate([ton, np.zeros(int(self.rate * 0.12), dtype=np.float32)])
            except Exception as e:  # noqa: BLE001
                self._ausfall(e)
        return self._reserve_sprechen(text)

    def _reserve_sprechen(self, text: str) -> np.ndarray:
        if self._reserve is None:
            self._reserve = self._reserve_bauen()   # erst bei Bedarf, spart Speicher
        self.zuletzt = f"{getattr(self._reserve, 'beschreibung', 'Piper')} (Reserve für {self.NAME})"
        return _umrechnen(self._reserve.synthetisieren(text), self._reserve.rate, self.rate)

    def _ausfall(self, e: Exception):
        log.warning("%s nicht nutzbar (%s) – nehme Piper, nächster Versuch in %d s", self.beschreibung or self.NAME,
                    e, self.PAUSE_NACH_FEHLER_S)
        self._gesperrt_bis = time.monotonic() + self.PAUSE_NACH_FEHLER_S


class Gradium(_MitReserve):
    """Sprachausgabe über die Gradium-Cloud. Der vorzulesende Text geht dafür an Gradium.
    Antwortet die Cloud nicht (kein Internet, Guthaben leer …), spricht Piper."""

    NAME = "Gradium"

    def __init__(self, url: str, stimme: str, schluessel: str, reserve: Callable[[], object], http=None):
        if not schluessel:
            raise RuntimeError("GRADIUM_API_KEY fehlt in der .env")
        import httpx

        super().__init__(reserve)
        from .protokoll import ziel

        self.url = url.rstrip("/") + "/speech/tts"
        self.stimme = stimme
        self.http = http or httpx.Client(timeout=httpx.Timeout(15.0, connect=4.0), headers={"x-api-key": schluessel})
        self.beschreibung = f"Gradium Cloud → {ziel(self.url)}, Stimme {stimme}"

    def _anfragen(self, text: str) -> np.ndarray:
        r = self.http.post(self.url, json={"text": text, "voice_id": self.stimme,
                                           "output_format": "pcm_24000", "only_audio": True})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        roh = r.content[: len(r.content) // 2 * 2]
        if not roh:
            raise RuntimeError("leere Antwort")
        return np.frombuffer(roh, dtype="<i2").astype(np.float32) / 32768


# ---------------------------------------------------------------- ElevenLabs (Cloud)

class ElevenLabs(_MitReserve):
    """Sprachausgabe über ElevenLabs. Der vorzulesende Text geht dafür an ElevenLabs und kostet Credits (beim
    Modell eleven_flash_v2_5 0,5 je Zeichen). Antwortet die Cloud nicht (kein Internet, Credits leer …),
    spricht Piper."""

    NAME = "ElevenLabs"

    def __init__(self, url: str, stimme: str, modell: str, schluessel: str, reserve: Callable[[], object], http=None):
        if not schluessel:
            raise RuntimeError("ELEVENLABS_API_KEY fehlt in der .env")
        import httpx

        super().__init__(reserve)
        from .protokoll import ziel

        self.url = f"{url.rstrip('/')}/v1/text-to-speech/{stimme}"
        self.stimme, self.modell = stimme, modell
        self.http = http or httpx.Client(timeout=httpx.Timeout(15.0, connect=4.0), headers={"xi-api-key": schluessel})
        self.beschreibung = f"ElevenLabs → {ziel(self.url)}, Modell {modell}"

    def _anfragen(self, text: str) -> np.ndarray:
        daten = {"text": text, "model_id": self.modell}
        if "multilingual_v2" not in self.modell:      # dort nicht vorgesehen; bei den anderen legt es die Sprache fest
            daten["language_code"] = "de"
        r = self.http.post(self.url, params={"output_format": "pcm_24000"}, json=daten)
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        roh = r.content[: len(r.content) // 2 * 2]
        if not roh:
            raise RuntimeError("leere Antwort")
        kosten = r.headers.get("character-cost")
        if kosten:
            log.info("ElevenLabs: %s Credits für %d Zeichen", kosten, len(text))
        return np.frombuffer(roh, dtype="<i2").astype(np.float32) / 32768


# ---------------------------------------------------------------- Phonon auf einem Server im Heimnetz

def wav_zu_ton(daten: bytes) -> tuple[np.ndarray, int]:
    """WAV (16 Bit) → (Mono, float32 zwischen -1 und 1, Abtastrate)"""
    import io
    import wave

    with wave.open(io.BytesIO(daten)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("nur 16-Bit-WAV")
        rate, kanaele = w.getframerate(), w.getnchannels()
        ton = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    if kanaele > 1:
        ton = ton.reshape(-1, kanaele).mean(axis=1)
    return ton.astype(np.float32), rate


class SprachServer(_MitReserve):
    """Phonon auf einem eigenen Rechner im Heimnetz (stt_server/tts_server.py). Der Text verlässt das Heimnetz
    nicht. Ist der Server aus, spricht Piper auf dem Pi."""

    NAME = "Sprachserver"

    def __init__(self, url: str, stimme: str, schluessel: str, reserve: Callable[[], object], http=None,
                 strom: bool = True):
        from .config import tts_server_adresse

        self.strom = strom
        self.url = tts_server_adresse(url)
        if not self.url:
            raise RuntimeError("Für tts.engine: server muss in config.yaml unter tts.server_url die Adresse stehen.")
        import httpx

        from .protokoll import ziel

        super().__init__(reserve)
        self.stimme = stimme
        kopf = {"Authorization": f"Bearer {schluessel}"} if schluessel else {}
        self.http = http or httpx.Client(timeout=httpx.Timeout(20.0, connect=3.0), headers=kopf)
        self.beschreibung = f"Eigener Server → {ziel(self.url)}, Stimme {stimme}"

    def _anfragen(self, text: str) -> np.ndarray:
        r = self.http.post(self.url, json={"input": text, "voice": self.stimme, "response_format": "wav"})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        ton, rate = wav_zu_ton(r.content)
        if not len(ton):
            raise RuntimeError("leere Antwort")
        return _umrechnen(ton, rate, self.rate)

    def synthetisieren_strom(self, text: str) -> Iterator[np.ndarray]:
        """Ton in Stücken, sobald der Server sie rechnet – der Anfang spielt, während der Rest noch entsteht.
        Kann der Server noch keinen Strom (alte Fassung), kommt der ganze Satz auf einmal."""
        if not self.strom or time.monotonic() < self._gesperrt_bis:
            yield self.synthetisieren(text)
            return
        geliefert = False
        try:
            with self.http.stream("POST", self.url, json={"input": text, "voice": self.stimme,
                                                          "response_format": "pcm", "stream": True}) as r:
                if r.status_code >= 400:
                    r.read()
                    raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
                if "wav" in r.headers.get("content-type", ""):   # Server ohne Strom
                    ton, rate = wav_zu_ton(r.read())
                    if not len(ton):
                        raise RuntimeError("leere Antwort")
                    geliefert = True
                    self.zuletzt = self.beschreibung
                    yield _umrechnen(ton, rate, self.rate)
                else:
                    rate = int(r.headers.get("x-sample-rate") or self.rate)
                    rest = b""
                    for roh in r.iter_bytes():
                        roh = rest + roh
                        gerade = len(roh) // 2 * 2
                        rest = roh[gerade:]
                        if not gerade:
                            continue
                        geliefert = True
                        self.zuletzt = self.beschreibung + " (Strom)"
                        yield _umrechnen(np.frombuffer(roh[:gerade], dtype="<i2").astype(np.float32) / 32768,
                                         rate, self.rate)
            if not geliefert:
                raise RuntimeError("leere Antwort")
        except Exception as e:  # noqa: BLE001
            self._ausfall(e)
            if geliefert:
                return   # mitten im Satz: den Rest nicht doppelt mit Piper sprechen
            yield self._reserve_sprechen(text)
        yield np.zeros(int(self.rate * 0.12), dtype=np.float32)


def tts_erstellen(cfg: dict):
    """Die eingestellte Sprachausgabe. Geht Phonon nicht (kein Zugang, kein Netz …), spricht Piper."""
    t = cfg["tts"]
    if t.get("engine") == "phonon":
        try:
            from .config import BASIS, phonon_modell

            return Phonon(phonon_modell(t, cfg.get("basis_ordner", BASIS)), t["phonon_stimme"],
                          t.get("phonon_threads", 2))
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException:  # noqa: BLE001
            log.exception("Phonon lässt sich nicht laden – nehme Piper")
    if t.get("engine") == "server":
        try:
            return SprachServer(t.get("server_url", ""), t["phonon_stimme"], os.environ.get("TTS_API_KEY", ""),
                                lambda: Piper(cfg["stimmen_ordner"], t["stimme"], t["tempo"]),
                                strom=bool(t.get("server_strom", True)))
        except Exception:  # noqa: BLE001
            log.exception("Sprachserver lässt sich nicht einrichten – nehme Piper")
    if t.get("engine") == "gradium":
        try:
            return Gradium(t["gradium_url"], t["gradium_stimme"], os.environ.get("GRADIUM_API_KEY", ""),
                           lambda: Piper(cfg["stimmen_ordner"], t["stimme"], t["tempo"]))
        except Exception:  # noqa: BLE001
            log.exception("Gradium lässt sich nicht einrichten – nehme Piper")
    if t.get("engine") == "elevenlabs":
        try:
            return ElevenLabs(t["elevenlabs_url"], t["elevenlabs_stimme"], t["elevenlabs_modell"],
                              os.environ.get("ELEVENLABS_API_KEY", ""),
                              lambda: Piper(cfg["stimmen_ordner"], t["stimme"], t["tempo"]))
        except Exception:  # noqa: BLE001
            log.exception("ElevenLabs lässt sich nicht einrichten – nehme Piper")
    return Piper(cfg["stimmen_ordner"], t["stimme"], t["tempo"])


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
        self._messung: dict | None = None
        self._fertig: dict[str, np.ndarray] = {}   # vorab gerechnete Sätze
        threading.Thread(target=self._lauf, name="stimme", daemon=True).start()

    def messung_starten(self, messung: dict):
        """Zeitpunkte eines Durchgangs (siehe Assistent._durchgang); beim ersten Ton steht die Aufschlüsselung im Log."""
        self._messung = messung

    def _messung_melden(self, bis_ton_s: float, gestreamt: bool = False):
        m, self._messung = self._messung, None
        if not m or "start" not in m:
            return
        jetzt = time.monotonic()
        teile = []
        if "stt_ende" in m:
            stt = f"Spracherkennung {m['stt_ende'] - m['start']:.1f}s"
            teile.append(stt + (" (vorab in der Sprechpause gestartet)" if m.get("stt_vorab") else ""))
            if "erstes_wort" in m:
                teile.append(f"Gehirn bis zum ersten Wort {m['erstes_wort'] - m['stt_ende']:.1f}s")
                if "erster_satz" in m:
                    teile.append(f"bis der erste Satz komplett war {m['erster_satz'] - m['erstes_wort']:.1f}s")
        teile.append(f"Sprachausgabe bis zum ersten Ton {bis_ton_s:.1f}s" if gestreamt
                     else f"Sprachausgabe gerechnet {bis_ton_s:.1f}s")
        if m.get("stille_s"):
            teile.append(f"davor {m['stille_s']:.1f}s Stille abgewartet (aufnahme.stille_ende_ms)")
        log.info("Zeiten: erster Ton %.1fs nach Ende der Aufnahme – %s", jetzt - m["start"], ", ".join(teile))

    def sagen(self, text: str):
        text = fuer_sprache(text)
        if text:
            with self._lock:
                self._offen += 1
                self._q.put((self._generation, text, None))

    def vorrechnen(self, text: str):
        """Einen festen Satz (z. B. „Moment, ich schau nach.“) einmal im Voraus rechnen – später ohne Wartezeit."""
        text = fuer_sprache(text)
        if text:
            self._q.put((None, text, "vorrechnen"))

    def vorgerechnet_sagen(self, text: str) -> bool:
        """Spielt einen vorab gerechneten Satz sofort. False, wenn er (noch) nicht bereitliegt."""
        audio = self._fertig.get(fuer_sprache(text))
        if audio is None:
            return False
        with self._lock:
            self._offen += 1
            self._q.put((self._generation, text, audio))
        return True

    def abbrechen(self):
        with self._lock:
            self._generation += 1
            behalten = []
            while True:
                try:
                    eintrag = self._q.get_nowait()
                except queue.Empty:
                    break
                if eintrag[0] is None:     # Vorrechnen gehört zu keiner Antwort
                    behalten.append(eintrag)
                else:
                    self._offen -= 1
            for eintrag in behalten:
                self._q.put(eintrag)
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

    def _wer(self) -> str:
        return getattr(self.tts, "zuletzt", "") or getattr(self.tts, "beschreibung", "") or type(self.tts).__name__

    def _lauf(self):
        while True:
            generation, text, zusatz = self._q.get()
            if generation is None:            # vorrechnen
                try:
                    self._fertig[text] = self.tts.synthetisieren(text)
                except Exception:  # noqa: BLE001
                    log.warning("Satz %r ließ sich nicht vorab rechnen", text, exc_info=True)
                continue
            try:
                if generation != self._generation:
                    continue
                if zusatz is not None:        # vorab gerechnet: sofort spielen
                    if self.beim_sprechen:
                        self.beim_sprechen()
                    self.lautsprecher.abspielen(zusatz)
                    log.info("Füllsatz gespielt: %r", text)
                    continue
                strom = getattr(self.tts, "synthetisieren_strom", None)
                if strom is not None:
                    self._strom_spielen(generation, text, strom)
                    continue
                t = time.monotonic()
                audio = self.tts.synthetisieren(text)
                dauer = time.monotonic() - t
                rate = getattr(self.tts, "rate", 0)
                if rate:
                    log.info("Sprachausgabe %s: %.1fs gerechnet für %.1fs Ton (%d Zeichen)",
                             self._wer(), dauer, len(audio) / rate, len(text))
                if generation == self._generation:
                    self._messung_melden(dauer)
                    if self.beim_sprechen:
                        self.beim_sprechen()
                    self.lautsprecher.abspielen(audio)
            except Exception:  # noqa: BLE001
                log.exception("Sprachsynthese fehlgeschlagen")
            finally:
                with self._lock:
                    self._offen = max(0, self._offen - 1)

    def _strom_spielen(self, generation: int, text: str, strom):
        """Jedes Stück sofort an den Lautsprecher: der Satz beginnt, bevor er fertig gerechnet ist."""
        t = time.monotonic()
        erstes, proben = None, 0
        quelle = strom(text)
        try:
            for stueck in quelle:
                if generation != self._generation:   # unterbrochen: nicht weiter rechnen lassen
                    break
                if not len(stueck):
                    continue
                if erstes is None:
                    erstes = time.monotonic() - t
                    self._messung_melden(erstes, gestreamt=True)
                    if self.beim_sprechen:
                        self.beim_sprechen()
                self.lautsprecher.abspielen(stueck)
                proben += len(stueck)
        finally:
            quelle.close()
        rate = getattr(self.tts, "rate", 0)
        if rate:
            log.info("Sprachausgabe %s: erster Ton nach %.1fs, fertig nach %.1fs für %.1fs Ton (%d Zeichen)",
                     self._wer(), erstes or 0, time.monotonic() - t, proben / rate, len(text))
