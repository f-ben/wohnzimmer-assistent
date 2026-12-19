"""Mikrofon-Eingang, Lautsprecher-Ausgabe und Signaltöne."""
from __future__ import annotations

import logging
import queue
import threading
import time

import numpy as np

log = logging.getLogger(__name__)

RATE_IN = 16000
FRAME = 1280  # 80 ms bei 16 kHz – passt genau zu openWakeWord
BLOCK_OUT = 1024


class Mikrofon:
    """Liest 16-kHz-Audio in 80-ms-Blöcken (int16, mono) in eine Queue."""

    def __init__(self, geraet: str | int, kanaele: int, kanal: int, verstaerkung: float = 1.0):
        import sounddevice as sd

        self.kanal = kanal
        self.verstaerkung = float(verstaerkung)
        self.q: queue.Queue[np.ndarray] = queue.Queue(maxsize=250)
        self.stumm = False
        self.stream = sd.InputStream(
            device=None if geraet in ("", "default", None) else geraet,
            samplerate=RATE_IN,
            channels=kanaele,
            dtype="int16",
            blocksize=FRAME,
            callback=self._callback,
        )

    def _callback(self, indata, frames, zeit, status):
        if status:
            log.debug("Mikrofon-Status: %s", status)
        if self.stumm:
            return
        block = indata[:, self.kanal].copy()
        if self.verstaerkung != 1.0:
            block = np.clip(block.astype(np.int32) * self.verstaerkung, -32768, 32767).astype(np.int16)
        try:
            self.q.put_nowait(block)
        except queue.Full:
            try:
                self.q.get_nowait()
            except queue.Empty:
                pass
            self.q.put_nowait(block)

    def start(self):
        self.stream.start()

    def stop(self):
        self.stream.stop()
        self.stream.close()

    def lesen(self, timeout: float = 0.5) -> np.ndarray | None:
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def leeren(self):
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break


class Lautsprecher:
    """Spielt float32-Audio nacheinander ab. stop() bricht sofort ab.

    Robust für Bluetooth: Lässt sich das Gerät nicht öffnen oder bricht die Verbindung ab,
    wird es alle paar Sekunden neu geöffnet. Mit wachhalten=True läuft im Leerlauf Stille,
    damit die Bluetooth-Box nicht einschläft und kein Satzanfang verloren geht.
    """

    WIEDERHOLEN_S = 3.0

    def __init__(self, geraet: str | int, samplerate: int, kanaele: int = 1, lautstaerke: int = 70,
                 wachhalten: bool = False):
        self.rate = samplerate
        self.kanaele = kanaele
        self.geraet = None if geraet in ("", "default", None) else geraet
        self.lautstaerke = max(0, min(100, lautstaerke))
        self.wachhalten = wachhalten
        self._q: queue.Queue = queue.Queue()
        self._abbruch = threading.Event()
        self._lock = threading.Lock()
        self._offen = 0
        self._offen_sprache = 0
        self._stille = np.zeros((BLOCK_OUT, kanaele), dtype=np.float32)
        self._thread = threading.Thread(target=self._lauf, name="lautsprecher", daemon=True)
        self._thread.start()

    def abspielen(self, audio: np.ndarray, sprache: bool = True):
        """sprache=False für kurze Signaltöne: Die machen im Halbduplex das Mikro nicht taub."""
        if audio is None or len(audio) == 0:
            return
        with self._lock:
            self._offen += 1
            self._offen_sprache += int(sprache)
        self._q.put((audio.astype(np.float32), sprache))

    def stop(self):
        self._abbruch.set()
        with self._lock:
            while True:
                try:
                    _, sprache = self._q.get_nowait()
                    self._offen -= 1
                    self._offen_sprache -= int(sprache)
                except queue.Empty:
                    break

    def beschaeftigt(self) -> bool:
        with self._lock:
            return self._offen > 0

    def spricht(self) -> bool:
        """Läuft gerade Sprache (nicht nur ein Signalton)?"""
        with self._lock:
            return self._offen_sprache > 0

    def _erledigt(self, sprache: bool = True):
        with self._lock:
            self._offen = max(0, self._offen - 1)
            self._offen_sprache = max(0, self._offen_sprache - int(sprache))

    def _oeffnen(self):
        import sounddevice as sd

        gemeldet = False
        while True:
            try:
                stream = sd.OutputStream(device=self.geraet, samplerate=self.rate,
                                         channels=self.kanaele, dtype="float32")
                stream.start()
                if gemeldet:
                    log.info("Audioausgabe wieder verfügbar")
                return stream
            except Exception as e:  # noqa: BLE001
                if not gemeldet:
                    log.warning("Audioausgabe nicht verfügbar (%s) – versuche es weiter", e)
                    gemeldet = True
                # Was in der Zwischenzeit gespielt werden sollte, verwerfen
                self.stop()
                time.sleep(self.WIEDERHOLEN_S)

    def _schliessen(self, stream):
        try:
            stream.abort()
            stream.close()
        except Exception:  # noqa: BLE001
            pass

    def _lauf(self):
        stream = self._oeffnen()
        while True:
            try:
                if self.wachhalten:
                    try:
                        audio, sprache = self._q.get_nowait()
                    except queue.Empty:
                        stream.write(self._stille)  # blockiert ~46 ms → läuft im Echtzeittakt
                        continue
                else:
                    audio, sprache = self._q.get()
            except Exception as e:  # noqa: BLE001  (Schreiben der Stille fehlgeschlagen)
                log.warning("Audioausgabe unterbrochen (%s) – öffne neu", e)
                self._schliessen(stream)
                stream = self._oeffnen()
                continue

            self._abbruch.clear()
            try:
                faktor = (self.lautstaerke / 100.0) ** 1.6  # wahrnehmungsnähere Kurve
                for i in range(0, len(audio), BLOCK_OUT):
                    if self._abbruch.is_set():
                        break
                    block = np.clip(audio[i : i + BLOCK_OUT] * faktor, -1.0, 1.0)
                    if self.kanaele > 1:
                        block = np.repeat(block[:, None], self.kanaele, axis=1)
                    else:
                        block = block[:, None]
                    stream.write(block)
            except Exception as e:  # noqa: BLE001
                log.warning("Audioausgabe unterbrochen (%s) – öffne neu", e)
                self._erledigt(sprache)
                self._schliessen(stream)
                stream = self._oeffnen()
                continue
            self._erledigt(sprache)


# ---------------------------------------------------------------- Signaltöne

def _ton(rate: int, freq: float, dauer: float, pegel: float = 0.35) -> np.ndarray:
    t = np.arange(int(rate * dauer)) / rate
    welle = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t)
    huelle = np.minimum(1.0, np.minimum(t / 0.01, (dauer - t) / 0.06))
    return (welle * huelle * pegel / 1.25).astype(np.float32)


def _stille(rate: int, dauer: float) -> np.ndarray:
    return np.zeros(int(rate * dauer), dtype=np.float32)


def ton_zuhoeren(rate: int) -> np.ndarray:
    return np.concatenate([_ton(rate, 784, 0.08), _ton(rate, 1175, 0.12)])


def ton_nachfrage(rate: int) -> np.ndarray:
    return _ton(rate, 1047, 0.07, pegel=0.2)


def ton_ende(rate: int) -> np.ndarray:
    return np.concatenate([_ton(rate, 988, 0.08, 0.25), _ton(rate, 659, 0.14, 0.25)])


def ton_verstanden(rate: int) -> np.ndarray:
    """Leiser, kurzer Ton sofort nach dem Ende der Aufnahme: „Hab dich gehört, ich denke.“"""
    return _ton(rate, 880, 0.06, pegel=0.15)


def ton_bestaetigung(rate: int) -> np.ndarray:
    """"Erledigt" nach einer Smart-Home-Aktion, statt eines gesprochenen Satzes."""
    return np.concatenate([_ton(rate, 1047, 0.07, 0.3), _stille(rate, 0.03), _ton(rate, 1568, 0.11, 0.3)])


def ton_fehler(rate: int) -> np.ndarray:
    return np.concatenate([_ton(rate, 330, 0.15), _stille(rate, 0.05), _ton(rate, 262, 0.25)])


def ton_alarm(rate: int, wiederholungen: int = 3) -> np.ndarray:
    teil = np.concatenate(
        [_ton(rate, 1319, 0.12, 0.5), _stille(rate, 0.06), _ton(rate, 1319, 0.12, 0.5), _stille(rate, 0.4)]
    )
    return np.concatenate([teil] * wiederholungen)
