"""Probehören: python -m assistent.web.probe <stimmen_ordner> <stimme> < text  →  WAV auf stdout.

Läuft als eigener kurzer Prozess, damit das Webinterface die Stimme nicht dauerhaft im Speicher hält."""
from __future__ import annotations

import io
import sys
import wave

import numpy as np


def main():
    from ..sprechen import Piper, fuer_sprache

    ordner, stimme = sys.argv[1], sys.argv[2]
    text = fuer_sprache(sys.stdin.read())
    p = Piper(ordner, stimme)
    audio = np.clip(p.synthetisieren(text), -1, 1)
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(p.rate)
        w.writeframes((audio * 32767).astype("<i2").tobytes())
    sys.stdout.buffer.write(puffer.getvalue())


if __name__ == "__main__":
    main()
