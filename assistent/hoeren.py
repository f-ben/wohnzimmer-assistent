"""Wake Word, Sprachaufnahme mit Pausenerkennung und Spracherkennung (STT)."""
from __future__ import annotations

import io
import logging
import re
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

from .audio import FRAME, RATE_IN

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- Wake Word

class WakeWord:
    def __init__(self, modell: str, schwelle: float = 0.5, vad_schwelle: float = 0.0):
        from openwakeword.model import Model
        from openwakeword.utils import download_models

        ist_datei = Path(modell).suffix in (".onnx", ".tflite") and Path(modell).exists()
        # Lädt die Feature-Modelle (und ggf. das benannte Wake-Word-Modell) nur, wenn sie fehlen.
        # Achtung: eine leere Liste würde ALLE Modelle laden, daher ein Platzhaltername.
        download_models([modell] if not ist_datei else ["__nur_basis__"])
        kwargs = {"wakeword_models": [modell], "inference_framework": "onnx"}
        if vad_schwelle > 0:
            kwargs["vad_threshold"] = vad_schwelle
        self.modell = Model(**kwargs)
        self.schwelle = schwelle
        self._sperre_bis = 0.0
        log.info("Wake Word geladen: %s (Schwelle %.2f)", modell, schwelle)

    def pruefen(self, frame: np.ndarray) -> float:
        """Gibt den höchsten Score zurück (0..1)."""
        werte = self.modell.predict(frame)
        return max(werte.values()) if werte else 0.0

    def erkannt(self, frame: np.ndarray) -> bool:
        score = self.pruefen(frame)
        self.letzter_score = score
        if score >= self.schwelle and time.monotonic() >= self._sperre_bis:
            log.info("Wake Word erkannt (Score %.2f)", score)
            self._sperre_bis = time.monotonic() + 1.5
            return True
        return False

    def zuruecksetzen(self):
        self.modell.reset()


# ---------------------------------------------------------------- Aufnahme

class Aufnahme:
    """Nimmt eine Äußerung auf: startet bei Sprache, endet nach Stille.

    feed() liefert: 'warten', 'aufnahme', 'fertig', 'timeout' oder 'leer' (nur Geräusch, kaum Sprache).
    """

    MIN_SPRACHE_MS = 400
    WAKE_MIT_BEFEHL_MS = 1100  # so viel Sprache im Vorlauf = Wake Word UND Befehl ("Alexa, Licht an")

    def __init__(self, vad_modus: int = 2, stille_ende_ms: int = 800, max_sekunden: float = 15):
        import webrtcvad

        self.vad = webrtcvad.Vad(vad_modus)
        self.stille_ende_ms = stille_ende_ms
        self.max_frames = int(max_sekunden * RATE_IN / FRAME)
        self.starten(5.0)

    def starten(self, start_timeout: float, ignorieren: int = 0, mindest_start: int = 1,
                vorlauf: list[np.ndarray] | None = None):
        """ignorieren: so viele Frames zählen nicht als Sprache (eigener Signalton), bleiben aber in der Aufnahme.
        vorlauf: die Frames bis zur Wake-Word-Erkennung. Dann läuft die Aufnahme sofort – wer in einem Atemzug
        weiterredet ("Alexa wann wurde …"), verliert kein Wort, und wer nach dem Wake Word eine Pause macht,
        hat bis start_timeout Zeit."""
        self.start_timeout = start_timeout
        self.mindest_start = max(1, mindest_start)
        self._folge = 0
        self.t0 = time.monotonic()
        self.vorlauf: deque[np.ndarray] = deque(maxlen=4)
        self.bloecke: list[np.ndarray] = []
        self.gestartet = False
        self.stille_ms = 0
        self.sprache_ms = 0
        self.ignorieren = ignorieren
        self.mit_wake = bool(vorlauf)
        self.nach_sprache_ms = 0   # Sprache nach der Erkennung
        self.vor_sprache_ms = 0    # Sprache im Vorlauf (Wake Word + evtl. schon der Befehl)
        if vorlauf:
            self.gestartet = True
            self.bloecke = list(vorlauf)
            for f in vorlauf:
                if self._ist_sprache(f):
                    self.vor_sprache_ms += 80
                    self.stille_ms = 0
                else:
                    self.stille_ms += 80
            self.sprache_ms = self.vor_sprache_ms

    def _befehl_gehoert(self) -> bool:
        """Mit Wake Word: Wurde schon mehr gesagt als nur das Wake Word?"""
        return self.nach_sprache_ms >= 160 or self.vor_sprache_ms >= self.WAKE_MIT_BEFEHL_MS

    def abgelaufen(self) -> bool:
        wartet = not self.gestartet or (self.mit_wake and not self._befehl_gehoert())
        return wartet and time.monotonic() - self.t0 > self.start_timeout

    def _ist_sprache(self, frame: np.ndarray) -> bool:
        teil = 320  # 20 ms
        treffer = 0
        for i in range(0, FRAME, teil):
            if self.vad.is_speech(frame[i : i + teil].tobytes(), RATE_IN):
                treffer += 1
        return treffer >= 2

    def feed(self, frame: np.ndarray) -> str:
        sprache = self._ist_sprache(frame)
        if self.ignorieren > 0:  # eigener Signalton: zählt nicht, bleibt aber in der Aufnahme
            self.ignorieren -= 1
            if self.gestartet:
                self.bloecke.append(frame)
                return "aufnahme"
            self.vorlauf.append(frame)
            return "warten"
        if not self.gestartet:
            self.vorlauf.append(frame)
            self._folge = self._folge + 1 if sprache else 0
            if self._folge >= self.mindest_start:
                self.gestartet = True
                self.bloecke = list(self.vorlauf)
                self.sprache_ms = 80 * self._folge
                return "aufnahme"
            if time.monotonic() - self.t0 > self.start_timeout:
                return "timeout"
            return "warten"

        self.bloecke.append(frame)
        if sprache:
            self.stille_ms = 0
            self.sprache_ms += 80
            if self.mit_wake:
                self.nach_sprache_ms += 80
        else:
            self.stille_ms += 80
        if len(self.bloecke) >= self.max_frames:
            return "fertig" if self.sprache_ms >= self.MIN_SPRACHE_MS else "leer"
        if self.mit_wake and not self._befehl_gehoert():
            # bisher nur das Wake Word: auf den Befehl warten (Pause nach dem Piep ist erlaubt)
            return "timeout" if time.monotonic() - self.t0 > self.start_timeout else "aufnahme"
        if self.stille_ms >= self.stille_ende_ms:
            return "fertig" if self.sprache_ms >= self.MIN_SPRACHE_MS else "leer"
        return "aufnahme"

    @property
    def audio(self) -> np.ndarray:
        return np.concatenate(self.bloecke) if self.bloecke else np.zeros(0, dtype=np.int16)


# ---------------------------------------------------------------- Spracherkennung

# Typische Whisper-Halluzinationen bei Stille/Rauschen im Deutschen
_HALLUZINATIONEN = re.compile(
    r"untertitel|amara\.org|im auftrag des zdf|fürs zuschauen|für's zuschauen|abonnieren|"
    r"bis zum nächsten mal|swr 20\d\d|copyright",
    re.IGNORECASE,
)


def _als_wav(pcm: np.ndarray) -> bytes:
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE_IN)
        w.writeframes(pcm.astype(np.int16).tobytes())
    return puffer.getvalue()


def bereinigen(text: str) -> str:
    text = (text or "").strip()
    if not text or _HALLUZINATIONEN.search(text):
        return ""
    if len(re.sub(r"\W", "", text)) < 2:
        return ""
    return text


class CloudSTT:
    """OpenAI-kompatibler Transkriptions-Endpunkt (Groq, OpenAI, …)."""

    def __init__(self, url: str, modell: str, api_key: str, prompt: str = ""):
        import httpx

        if not api_key:
            raise RuntimeError("Kein API-Schlüssel für die Spracherkennung in .env gefunden.")
        self.url, self.modell, self.prompt = url, modell, prompt
        self.client = httpx.Client(timeout=30, headers={"Authorization": f"Bearer {api_key}"})

    def transkribieren(self, pcm: np.ndarray) -> str:
        daten = {"model": self.modell, "language": "de", "response_format": "json", "temperature": "0"}
        if self.prompt:
            daten["prompt"] = self.prompt
        t = time.monotonic()
        antwort = self.client.post(
            self.url, data=daten, files={"file": ("sprache.wav", _als_wav(pcm), "audio/wav")}
        )
        antwort.raise_for_status()
        text = antwort.json().get("text", "")
        log.info("STT (%.1fs): %r", time.monotonic() - t, text)
        return bereinigen(text)


class LokalesSTT:
    """faster-whisper direkt auf dem Pi – langsamer, aber offline."""

    def __init__(self, modell: str = "small", prompt: str = ""):
        from faster_whisper import WhisperModel

        self.modell = WhisperModel(modell, device="cpu", compute_type="int8")
        self.prompt = prompt or None

    def transkribieren(self, pcm: np.ndarray) -> str:
        t = time.monotonic()
        audio = pcm.astype(np.float32) / 32768.0
        segmente, _ = self.modell.transcribe(
            audio, language="de", beam_size=1, vad_filter=False, initial_prompt=self.prompt
        )
        text = " ".join(s.text for s in segmente)
        log.info("STT lokal (%.1fs): %r", time.monotonic() - t, text)
        return bereinigen(text)


def stt_erstellen(cfg: dict):
    stt = cfg["stt"]
    if stt["anbieter"] == "lokal":
        return LokalesSTT(stt.get("lokal_modell", "small"), stt.get("prompt", ""))
    return CloudSTT(stt["url"], stt["modell"], stt.get("api_key", ""), stt.get("prompt", ""))
