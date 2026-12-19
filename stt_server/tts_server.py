"""Sprachausgabe-Server mit Phonon für einen Rechner im Heimnetz (z. B. eine Debian-VM). Läuft NICHT auf dem Pi.

    python tts_server.py                        # Port 8091, Modell hf://gradium/phonon-40m-de (HF_TOKEN nötig)
    python tts_server.py --modell /pfad/ordner  # Modell aus einem Ordner, dann ohne HF_TOKEN

POST /v1/audio/speech  {"input": "Text", "voice": "Henrik"}  → WAV (16 Bit, Mono)
POST /v1/audio/speech  {"input": "Text", "voice": "Henrik", "stream": true}
                       → Strom: rohes PCM (16 Bit, Mono, Abtastrate im Kopf X-Sample-Rate), Stück für Stück,
                         sobald Phonon es rechnet – der Pi spielt den Anfang, während der Rest noch entsteht
GET  /v1/models
Die Texte werden weder gespeichert noch geloggt."""
from __future__ import annotations

import argparse
import io
import itertools
import json
import logging
import os
import re
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

log = logging.getLogger("tts")
MAX_BYTES = 100_000
MAX_ZEICHEN = 2000
STIMME = re.compile(r"^[A-Za-z]{1,30}$")
STANDARD_MODELL = "hf://gradium/phonon-40m-de"


def pcm16(ton: np.ndarray) -> bytes:
    """float32 zwischen -1 und 1 → 16 Bit, little endian."""
    return (np.clip(np.asarray(ton, dtype=np.float32).reshape(-1), -1, 1) * 32767).astype("<i2").tobytes()


def wav_bauen(ton: np.ndarray, rate: int) -> bytes:
    """float32 zwischen -1 und 1 → WAV, 16 Bit, Mono."""
    roh = pcm16(ton)
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(roh)
    return puffer.getvalue()


def phonon(modell: str, threads: int):
    """→ (sprechen(text, stimme) → float32, Abtastrate, strom(text, stimme) → Stücke float32)"""
    import ptts

    if threads:
        ptts.set_num_threads(int(threads))   # muss vor dem Laden des Modells passieren
    m = ptts.TTS(modell or STANDARD_MODELL, lang="de", quant="q8")

    def sprechen(text: str, stimme: str) -> np.ndarray:
        try:
            return np.asarray(m.synth(text, voice=stimme), dtype=np.float32).reshape(-1)
        except (KeyboardInterrupt, SystemExit, Exception):
            raise
        except BaseException as e:   # Abstürze in der Rust-Bibliothek sind keine Exception
            raise RuntimeError(f"Phonon ist abgestürzt: {e}") from e

    def strom(text: str, stimme: str):
        quelle = m.stream(text, voice=stimme)
        try:
            for stueck in quelle:
                yield np.asarray(stueck, dtype=np.float32).reshape(-1)
        except (KeyboardInterrupt, SystemExit, Exception, GeneratorExit):
            raise
        except BaseException as e:
            raise RuntimeError(f"Phonon ist abgestürzt: {e}") from e
        finally:
            quelle.close()

    return sprechen, int(m.sample_rate), strom


def handler_fuer(sprechen, rate: int, name: str, schluessel: str = "", strom=None):
    sperre = threading.Lock()   # ein Satz nach dem anderen, jeder nutzt schon mehrere Kerne

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _senden(self, code: int, roh: bytes, art: str):
            self.send_response(code)
            self.send_header("Content-Type", art)
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def _json(self, code: int, daten: dict):
            self._senden(code, json.dumps(daten, ensure_ascii=False).encode(), "application/json; charset=utf-8")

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
            if self.path.rstrip("/") != "/v1/audio/speech":
                return self._json(404, {"error": {"message": "nicht gefunden"}})
            laenge = int(self.headers.get("Content-Length") or 0)
            if not 0 < laenge <= MAX_BYTES:
                return self._json(413, {"error": {"message": "leer oder zu groß"}})
            koerper = self.rfile.read(laenge)   # erst lesen, sonst bricht die Verbindung vor der Antwort ab
            if not self._darf():
                return
            try:
                daten = json.loads(koerper)
                text, stimme = str(daten.get("input") or "").strip(), str(daten.get("voice") or "")
            except (ValueError, AttributeError):
                return self._json(400, {"error": {"message": "kein gültiges JSON"}})
            if not text or len(text) > MAX_ZEICHEN:
                return self._json(400, {"error": {"message": f"input fehlt oder ist länger als {MAX_ZEICHEN} Zeichen"}})
            if not STIMME.match(stimme):
                return self._json(400, {"error": {"message": "unbekannte Stimme"}})
            if daten.get("stream") and strom is not None:
                return self._strom_senden(text, stimme)
            start = time.monotonic()
            try:
                with sperre:
                    ton = sprechen(text, stimme)
            except Exception as e:  # noqa: BLE001
                log.exception("%s: Sprachausgabe fehlgeschlagen", self.client_address[0])
                return self._json(500, {"error": {"message": str(e)}})
            log.info("%s: Stimme %s, %d Zeichen → %.1f s Ton in %.2f s gerechnet", self.client_address[0], stimme,
                     len(text), len(ton) / rate, time.monotonic() - start)
            self._senden(200, wav_bauen(ton, rate), "audio/wav")

        def _strom_senden(self, text: str, stimme: str):
            """Ohne Content-Length, Ende = Verbindung zu: so geht jedes Stück sofort raus."""
            start, erstes, proben = time.monotonic(), None, 0
            with sperre:
                quelle = strom(text, stimme)
                try:
                    anfang = next(quelle, None)   # Fehler vor dem ersten Stück → saubere Fehlermeldung
                except Exception as e:  # noqa: BLE001
                    quelle.close()
                    log.exception("%s: Sprachausgabe fehlgeschlagen", self.client_address[0])
                    return self._json(500, {"error": {"message": str(e)}})
                self.send_response(200)
                self.send_header("Content-Type", "audio/pcm")
                self.send_header("X-Sample-Rate", str(rate))
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                try:
                    for stueck in itertools.chain([] if anfang is None else [anfang], quelle):
                        if not len(stueck):
                            continue
                        if erstes is None:
                            erstes = time.monotonic() - start
                        self.wfile.write(pcm16(stueck))
                        self.wfile.flush()
                        proben += len(stueck)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    log.info("%s: Strom abgebrochen (Pi hat aufgelegt)", self.client_address[0])
                except Exception:  # noqa: BLE001
                    log.exception("%s: Sprachausgabe mitten im Strom fehlgeschlagen", self.client_address[0])
                finally:
                    quelle.close()
            log.info("%s: Stimme %s, %d Zeichen → %.1f s Ton, erstes Stück nach %.2f s, fertig nach %.2f s (Strom)",
                     self.client_address[0], stimme, len(text), proben / rate, erstes or 0, time.monotonic() - start)

    return Handler


def main():
    p = argparse.ArgumentParser(description="Lokale Sprachausgabe (Phonon) mit OpenAI-ähnlicher Schnittstelle")
    p.add_argument("--modell", default=os.environ.get("PHONON_MODELL", ""), help="Ordner oder hf://…")
    p.add_argument("--port", type=int, default=8091)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    log.info("Lade Phonon …")
    sprechen, rate, strom = phonon(a.modell, a.threads)
    sprechen("Hallo.", "Henrik")   # einmal warmlaufen, lädt dabei auch die Stimme
    server = ThreadingHTTPServer((a.host, a.port), handler_fuer(sprechen, rate, "phonon",
                                                                os.environ.get("TTS_API_KEY", ""), strom=strom))
    log.info("Bereit: http://%s:%d/v1 (%d Hz)", a.host, a.port, rate)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
