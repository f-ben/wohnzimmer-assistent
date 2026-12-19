"""Probehören: python -m assistent.web.probe <stimmen_ordner> <stimme> < text  →  WAV auf stdout.
          oder: python -m assistent.web.probe --phonon <modell> <stimme> <threads> < text
          oder: python -m assistent.web.probe --vosk <modellordner> < WAV  →  JSON mit dem erkannten Text

Läuft als eigener kurzer Prozess, damit das Webinterface die Stimme nicht dauerhaft im Speicher hält."""
from __future__ import annotations

import io
import sys
import time
import wave

import numpy as np


def vosk_testen(ordner: str):
    import json

    from ..hoeren import VoskSTT

    with wave.open(io.BytesIO(sys.stdin.buffer.read())) as w:
        rate = w.getframerate()
        ton = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    if rate != 16000 and len(ton):
        n = int(round(len(ton) * 16000 / rate))
        ton = np.interp(np.arange(n) * rate / 16000, np.arange(len(ton)), ton).astype("<i2")
    stt = VoskSTT(ordner)
    start = time.monotonic()
    text = stt.transkribieren(ton)
    print(json.dumps({"text": text, "sekunden": time.monotonic() - start}))


def main():
    if sys.argv[1] == "--vosk":
        return vosk_testen(sys.argv[2])
    from ..sprechen import Phonon, Piper, fuer_sprache

    text = fuer_sprache(sys.stdin.buffer.read().decode("utf-8"))
    if sys.argv[1] == "--phonon":
        modell, stimme, threads = sys.argv[2:5]
        p = Phonon(modell, stimme, int(threads))
    else:
        p = Piper(sys.argv[1], sys.argv[2])
    start = time.monotonic()
    audio = np.clip(p.synthetisieren(text), -1, 1)
    print(f"ZEIT {time.monotonic() - start:.2f} {len(audio) / p.rate:.2f}", file=sys.stderr)
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(p.rate)
        w.writeframes((audio * 32767).astype("<i2").tobytes())
    sys.stdout.buffer.write(puffer.getvalue())


if __name__ == "__main__":
    main()
