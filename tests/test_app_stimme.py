"""Sprachausgabe „Remote“ der App: Der Ton kommt in Stücken, der Anfang lange vor dem Ende des Satzes."""
from __future__ import annotations

import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_app_api import koppeln, pi  # noqa: E402,F401  (pi ist eine Fixture)
from test_tempo import StromTTS, _warten  # noqa: E402


def sprechen(basis, token, text="Ein langer Satz."):
    return urllib.request.urlopen(urllib.request.Request(
        basis + "/api/app/sprechen", data=json.dumps({"text": text, "strom": True}).encode(),
        headers={"X-Assistent": "1", "Authorization": f"Bearer {token}"}), timeout=10)


def test_erster_ton_kommt_vor_dem_satzende(pi):  # noqa: F811
    # Regression 22.12.2026: Die App bekam erst das fertige WAV, bei langen Sätzen nach gut 3 s
    basis, admin, _, a = pi
    a.tts = StromTTS(stuecke=3, pause=0.4)
    t = time.monotonic()
    with sprechen(basis, koppeln(basis, admin)) as r:
        assert r.headers["Content-Type"] == "audio/pcm" and int(r.headers["X-Sample-Rate"]) == a.tts.rate
        anfang = r.read1(65536)
        bis_anfang = time.monotonic() - t
        rest = r.read()
        gesamt = time.monotonic() - t
    assert anfang and bis_anfang < 0.4 <= 0.8 <= gesamt
    ton = np.frombuffer(anfang + rest, dtype="<i2")
    assert len(ton) == 3 * 2400 and abs(ton[0] / 32767 - 0.1) < 0.001


def test_stimme_ohne_strom_und_nur_emojis(pi):  # noqa: F811
    basis, admin, _, a = pi
    token = koppeln(basis, admin)

    class Piper:
        rate = 22050

        def synthetisieren(self, text):
            assert text, "leerer Text bringt manche Sprachserver aus dem Tritt"
            return np.zeros(500, dtype=np.float32)

    a.tts = Piper()
    with sprechen(basis, token) as r:
        assert r.headers["X-Sample-Rate"] == "22050" and len(r.read()) == 1000
    with sprechen(basis, token, "😅") as r:
        assert 0 < len(r.read()) < 5000


def test_fehler_vor_und_mitten_im_ton(pi):  # noqa: F811
    basis, admin, _, a = pi
    token = koppeln(basis, admin)

    class Kaputt:
        rate = 16000

        def __init__(self, vorher):
            self.vorher = vorher

        def synthetisieren_strom(self, text):
            yield from [np.zeros(100, dtype=np.float32)] * self.vorher
            raise RuntimeError("Stimme weg")

    a.tts = Kaputt(0)
    with pytest.raises(urllib.error.HTTPError) as e:
        sprechen(basis, token)
    assert e.value.code == 502 and "Sprachausgabe" in json.loads(e.value.read())["fehler"]
    a.tts = Kaputt(1)                       # die App muss merken, dass der Satz nicht vollständig ist
    with sprechen(basis, token) as r, pytest.raises((http.client.HTTPException, OSError)):
        r.read()


def test_auflegen_beendet_das_rechnen(pi):  # noqa: F811
    basis, admin, _, a = pi
    a.tts = StromTTS(stuecke=200, pause=0.02)
    r = sprechen(basis, koppeln(basis, admin))
    r.read1(100)
    r.close()
    t = time.monotonic()
    assert _warten(lambda: a.tts.geschlossen == 1) is not False
    assert a.tts.geschlossen == 1 and time.monotonic() - t < 3
