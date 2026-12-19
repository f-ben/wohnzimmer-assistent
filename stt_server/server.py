"""Kleiner Spracherkennungs-Server für einen Rechner im Heimnetz (ersetzt Groq). Läuft NICHT auf dem Pi.

    python server.py                      # Parakeet v3 auf dem Prozessor, Port 8090
    python server.py --motor whisper      # stattdessen Whisper (large-v3-turbo)
    python server.py --motor vosk         # kleines deutsches Vosk-Modell wie auf dem Pi (lädt es beim ersten Start)

Bietet die OpenAI-Schnittstelle POST /v1/audio/transcriptions. Aufnahmen werden weder gespeichert noch geloggt."""
from __future__ import annotations

import argparse
import io
import json
import logging
import os
import shutil
import tempfile
import threading
import time
import urllib.request
import wave
import zipfile
from email.parser import BytesParser
from email.policy import default as regeln
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

log = logging.getLogger("stt")
MAX_BYTES = 10_000_000
RATE = 16000


def wav_lesen(daten: bytes) -> np.ndarray:
    """WAV (16 Bit) → Mono, 16 kHz, float32 zwischen -1 und 1."""
    with wave.open(io.BytesIO(daten)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("nur 16-Bit-WAV")
        rate, kanaele = w.getframerate(), w.getnchannels()
        ton = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    if kanaele > 1:
        ton = ton.reshape(-1, kanaele).mean(axis=1)
    if rate != RATE and len(ton):
        n = int(round(len(ton) * RATE / rate))
        ton = np.interp(np.arange(n) * rate / RATE, np.arange(len(ton)), ton)
    return ton.astype(np.float32)


def formular_lesen(art: str, koerper: bytes) -> dict[str, bytes]:
    """multipart/form-data mit der Standardbibliothek zerlegen."""
    nachricht = BytesParser(policy=regeln).parsebytes(b"Content-Type: " + art.encode() + b"\r\n\r\n" + koerper)
    felder = {}
    for teil in nachricht.iter_parts():
        name = teil.get_param("name", header="content-disposition")
        if name:
            felder[name] = teil.get_payload(decode=True) or b""
    return felder


def parakeet(modell: str, threads: int):
    import onnx_asr
    import onnxruntime

    optionen = onnxruntime.SessionOptions()
    optionen.intra_op_num_threads = threads
    m = onnx_asr.load_model(modell or "nemo-parakeet-tdt-0.6b-v3", quantization="int8", sess_options=optionen,
                            providers=["CPUExecutionProvider"])
    # Parakeet erkennt die Sprache selbst, Wortliste (prompt) kennt es nicht
    return lambda ton, prompt: m.recognize(ton, sample_rate=RATE)


def whisper(modell: str, threads: int):
    from faster_whisper import WhisperModel

    m = WhisperModel(modell or "large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=threads)

    def erkennen(ton, prompt):
        teile, _ = m.transcribe(ton, language="de", beam_size=1, initial_prompt=prompt or None,
                                condition_on_previous_text=False)
        return "".join(t.text for t in teile)

    return erkennen


# Dasselbe Modell wie auf dem Pi (stt.anbieter: vosk), ca. 45 MB, Apache 2.0
VOSK_URL = "https://alphacephei.com/vosk/models/vosk-model-small-de-0.15.zip"
VOSK_BLOCK = 4000   # Abtastwerte je Schritt (0,25 s), wie auf dem Pi


def vosk_ordner() -> Path:
    """Unter systemd der Zustandsordner des Dienstes (/var/lib/sprachserver), sonst neben diesem Skript."""
    basis = os.environ.get("STATE_DIRECTORY", "").split(os.pathsep)[0]   # systemd trennt mehrere mit ":"
    return (Path(basis) if basis else Path(__file__).resolve().parent / "modelle") / "vosk-de"


def vosk_laden(ziel: Path, url: str = VOSK_URL, oeffnen=None):
    """Lädt das Modell und packt es nach ziel aus – erst ganz am Ende umbenannt, ein Abbruch lässt nichts Halbes."""
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ziel.parent) as tmp:
        archiv = Path(tmp) / "vosk.zip"
        log.info("Lade %s …", url)
        with (oeffnen or urllib.request.urlopen)(url, timeout=60) as r, open(archiv, "wb") as f:
            shutil.copyfileobj(r, f)
        ausgepackt = Path(tmp) / "aus"
        with zipfile.ZipFile(archiv) as z:
            for name in z.namelist():
                if name.startswith(("/", "\\")) or ".." in Path(name).parts:
                    raise ValueError(f"unsicherer Pfad im Archiv: {name}")
            z.extractall(ausgepackt)
        oben = [p for p in ausgepackt.iterdir() if p.is_dir()]
        quelle = oben[0] if len(oben) == 1 and not (ausgepackt / "am").exists() else ausgepackt
        if not (quelle / "am" / "final.mdl").is_file():
            raise ValueError("Im Archiv ist kein Vosk-Modell (am/final.mdl fehlt).")
        if ziel.exists():
            shutil.rmtree(ziel)
        quelle.rename(ziel)


def vosk(modell: str, threads: int):
    import vosk as v

    ordner = Path(modell) if modell else vosk_ordner()
    if not (ordner / "am" / "final.mdl").is_file():
        if modell:
            raise RuntimeError(f"Vosk-Modell fehlt in {ordner}")
        vosk_laden(ordner)
    v.SetLogLevel(-1)
    m = v.Model(str(ordner))

    def erkennen(ton, prompt):
        erkenner = v.KaldiRecognizer(m, RATE)
        roh = (np.clip(ton, -1, 1) * 32767).astype("<i2")
        teile = []
        for i in range(0, len(roh), VOSK_BLOCK):
            # True = Sprechpause erkannt: dieses Stück sofort abholen, sonst fehlt es am Ende
            if erkenner.AcceptWaveform(roh[i:i + VOSK_BLOCK].tobytes()):
                teile.append(json.loads(erkenner.Result()).get("text", ""))
        teile.append(json.loads(erkenner.FinalResult()).get("text", ""))
        return " ".join(t for t in teile if t)

    return erkennen


MOTOREN = {"parakeet": parakeet, "whisper": whisper, "vosk": vosk}


def handler_fuer(erkennen, name: str, schluessel: str = ""):
    sperre = threading.Lock()   # eine Erkennung nach der anderen, jede nutzt schon mehrere Kerne

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _json(self, code: int, daten: dict):
            roh = json.dumps(daten, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def _darf(self) -> bool:
            if not schluessel or self.headers.get("Authorization") == f"Bearer {schluessel}":
                return True
            self._json(401, {"error": {"message": "Schlüssel fehlt oder ist falsch"}})
            return False

        def do_GET(self):
            if not self._darf():
                return
            if self.path.rstrip("/") == "/v1/models":
                return self._json(200, {"object": "list", "data": [{"id": name, "object": "model"}]})
            self._json(404, {"error": {"message": "nicht gefunden"}})

        def do_POST(self):
            if self.path.rstrip("/") != "/v1/audio/transcriptions":
                return self._json(404, {"error": {"message": "nicht gefunden"}})
            laenge = int(self.headers.get("Content-Length") or 0)
            if not 0 < laenge <= MAX_BYTES:
                return self._json(413, {"error": {"message": "leer oder zu groß"}})
            koerper = self.rfile.read(laenge)   # erst lesen, sonst bricht die Verbindung vor der Antwort ab
            if not self._darf():
                return
            try:
                felder = formular_lesen(self.headers.get("Content-Type", ""), koerper)
                ton = wav_lesen(felder["file"])
            except Exception as e:  # noqa: BLE001
                return self._json(400, {"error": {"message": f"keine lesbare WAV-Datei: {e}"}})
            start = time.monotonic()
            try:
                with sperre:
                    text = erkennen(ton, felder.get("prompt", b"").decode("utf-8", "replace")) if len(ton) else ""
            except Exception as e:  # noqa: BLE001
                log.exception("%s: Erkennung fehlgeschlagen", self.client_address[0])
                return self._json(500, {"error": {"message": str(e)}})
            log.info("%s: %.1f s Ton in %.2f s erkannt (%s): %r", self.client_address[0], len(ton) / RATE,
                     time.monotonic() - start, name, str(text).strip()[:120])
            self._json(200, {"text": str(text).strip()})

    return Handler


def main():
    p = argparse.ArgumentParser(description="Lokale Spracherkennung mit OpenAI-Schnittstelle")
    p.add_argument("--motor", choices=sorted(MOTOREN), default="parakeet")
    p.add_argument("--modell", default="", help="anderes Modell desselben Motors")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--threads", type=int, default=6)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    log.info("Lade %s …", a.motor)
    erkennen = MOTOREN[a.motor](a.modell, a.threads)
    erkennen(np.zeros(RATE, dtype=np.float32), "")   # einmal warmlaufen
    server = ThreadingHTTPServer((a.host, a.port), handler_fuer(erkennen, a.motor, os.environ.get("STT_API_KEY", "")))
    log.info("Bereit: http://%s:%d/v1", a.host, a.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
