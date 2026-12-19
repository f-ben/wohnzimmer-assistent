"""Schneller antworten: Sprachausgabe als Strom (A), Spracherkennung schon in der Sprechpause (B),
„Verstanden“-Ton (F) und vorab gerechneter Füllsatz bei Websuchen (G)."""
from __future__ import annotations

import logging
import threading
import time
from http.server import ThreadingHTTPServer

import httpx
import numpy as np
import pytest

from assistent import audio
from assistent.config import STANDARD, _mischen
from assistent.hoeren import Aufnahme
from assistent.sprechen import SprachServer, Stimme
from assistent.werkzeuge import Werkzeuge
from stt_server.tts_server import handler_fuer
from tests.test_ablauf import FakeLautsprecher, FakeSTT, FakeTTS, baue, laufen_lassen
from tests.test_logik import _frames, _vokal
from tests.test_modelle import FakePiper

RATE = 24000


def _server(strom=None, rate=RATE):
    def sprechen(text, stimme):
        return np.full(4800, 0.25, dtype=np.float32)

    s = ThreadingHTTPServer(("127.0.0.1", 0), handler_fuer(sprechen, rate, "phonon", "", strom=strom))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}/v1"


def langsamer_strom(stuecke=3, pause=0.3):
    """Wie Phonon: Stücke kommen nacheinander, während noch gerechnet wird."""
    def strom(text, stimme):
        for i in range(stuecke):
            if i:
                time.sleep(pause)
            yield np.full(2400, 0.5, dtype=np.float32)
    return strom


# ---------------------------------------------------------------- A: Server

def test_server_liefert_strom_als_pcm():
    s, url = _server(langsamer_strom(pause=0.0))
    try:
        r = httpx.post(url + "/audio/speech", json={"input": "Hallo Welt.", "voice": "Anton", "stream": True})
        assert r.status_code == 200 and r.headers["content-type"] == "audio/pcm"
        assert r.headers["x-sample-rate"] == str(RATE)
        assert len(r.content) == 3 * 2400 * 2
        assert int.from_bytes(r.content[:2], "little", signed=True) == int(0.5 * 32767)
        # ohne "stream" wie bisher ein WAV
        assert httpx.post(url + "/audio/speech", json={"input": "Hallo.", "voice": "Anton"}).content[:4] == b"RIFF"
    finally:
        s.shutdown()


def test_server_fehler_vor_dem_ersten_stueck_ist_sauber():
    def kaputt(text, stimme):
        raise RuntimeError("Stimme fehlt")
        yield  # noqa

    s, url = _server(kaputt)
    try:
        r = httpx.post(url + "/audio/speech", json={"input": "Hallo.", "voice": "Anton", "stream": True})
        assert r.status_code == 500 and "Stimme fehlt" in r.text
    finally:
        s.shutdown()


# ---------------------------------------------------------------- A: Pi

def test_pi_bekommt_den_anfang_bevor_der_satz_fertig_ist():
    s, url = _server(langsamer_strom(pause=0.3))
    try:
        tts = SprachServer(url, "Anton", "", FakePiper)
        t = time.monotonic()
        quelle = tts.synthetisieren_strom("Ein langer Satz.")
        erstes = next(quelle)
        bis_erstes = time.monotonic() - t
        rest = list(quelle)
        gesamt = time.monotonic() - t
        assert len(erstes) > 0 and bis_erstes < 0.25 and gesamt >= 0.6      # Anfang lange vor dem Ende
        assert sum(map(len, [erstes] + rest)) == 3 * 2400 + int(RATE * 0.12)   # samt Pause nach dem Satz
        assert tts.zuletzt.endswith("(Strom)")
    finally:
        s.shutdown()


def test_alter_server_ohne_strom_geht_weiter():
    s, url = _server(strom=None)
    try:
        stuecke = list(SprachServer(url, "Anton", "", FakePiper).synthetisieren_strom("Hallo."))
        assert sum(map(len, stuecke)) == 4800 + int(RATE * 0.12)
    finally:
        s.shutdown()


def test_strom_server_aus_spricht_piper():
    tts = SprachServer("http://127.0.0.1:9/v1", "Anton", "", FakePiper)
    stuecke = list(tts.synthetisieren_strom("Hallo."))
    assert sum(map(len, stuecke)) == RATE + int(RATE * 0.12) and "Reserve" in tts.zuletzt
    assert len(list(tts.synthetisieren_strom("Noch mal."))) == 1      # gesperrt: gleich Piper, kein Warten


def test_strom_abschaltbar():
    s, url = _server(langsamer_strom(pause=0.0))
    try:
        stuecke = list(SprachServer(url, "Anton", "", FakePiper, strom=False).synthetisieren_strom("Hallo."))
        assert len(stuecke) == 1                                            # ganzer Satz als WAV
    finally:
        s.shutdown()


class StromTTS:
    rate = RATE
    beschreibung = "Eigener Server → test"

    def __init__(self, stuecke=3, pause=0.15):
        self.stuecke, self.pause, self.geschlossen = stuecke, pause, 0

    def synthetisieren(self, text):
        return np.zeros(100, dtype=np.float32)

    def synthetisieren_strom(self, text):
        try:
            for i in range(self.stuecke):
                if i:
                    time.sleep(self.pause)
                yield np.full(2400, 0.1, dtype=np.float32)
        finally:
            self.geschlossen += 1


def _warten(bedingung, sekunden=3.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende and not bedingung():
        time.sleep(0.02)
    return bedingung()


def test_stimme_spielt_jedes_stueck_sofort(caplog):
    caplog.set_level(logging.INFO)
    ls = FakeLautsprecher()
    s = Stimme(StromTTS(), ls)
    start = time.monotonic()
    s.messung_starten({"start": start, "stt_ende": start + 0.1})
    s.sagen("Hallo Welt, das ist ein Test.")
    assert _warten(lambda: len(ls.gespielt) >= 1, 1.0)
    erster_ton = time.monotonic() - start
    assert erster_ton < 0.15 and len(ls.gespielt) == 1          # erstes Stück spielt, der Rest rechnet noch
    assert _warten(lambda: len(ls.gespielt) == 3)
    assert "Sprachausgabe bis zum ersten Ton" in caplog.text and "erster Ton nach" in caplog.text


def test_unterbrechen_stoppt_den_strom():
    ls = FakeLautsprecher()
    tts = StromTTS(stuecke=20, pause=0.05)
    s = Stimme(tts, ls)
    s.sagen("Ein sehr langer Satz, der gleich unterbrochen wird.")
    assert _warten(lambda: len(ls.gespielt) >= 2)
    s.abbrechen()
    assert _warten(lambda: tts.geschlossen == 1)                  # Server-Verbindung wird zugemacht
    gespielt = len(ls.gespielt)
    time.sleep(0.3)
    assert len(ls.gespielt) == gespielt < 20 and _warten(lambda: not s.beschaeftigt())


# ---------------------------------------------------------------- B: Spracherkennung in der Sprechpause

class VorabSTT(FakeSTT):
    vorab_geeignet = True

    def __init__(self, texte):
        super().__init__(texte)
        self.feste = list(texte)
        self.laengen = []
        self._lock = threading.Lock()

    def transkribieren(self, pcm):
        assert len(pcm) > 16000
        with self._lock:                    # Reihenfolge des Starts, nicht des Fertigwerdens
            nummer = len(self.laengen)
            self.laengen.append(len(pcm))
        time.sleep(0.2)
        return self.feste[min(nummer, len(self.feste) - 1)]


def _assistent(signal, texte, **aufnahme):
    a = baue(_frames(signal), wake_bei=[3], stt_texte=texte, nachfrage_s=0)
    a.cfg["aufnahme"].update(aufnahme)
    a.stt = VorabSTT(texte)
    return a


def test_erkennung_laeuft_schon_in_der_pause(caplog):
    caplog.set_level(logging.INFO)
    stille = np.zeros(1280 * 10, dtype=np.int16)
    a = _assistent(np.concatenate([stille, _vokal(1.6), stille, stille, stille]), ["Wie spät ist es?"])
    laufen_lassen(a, 3.0)
    assert a.gehirn.fragen_liste == ["Wie spät ist es?"]
    assert len(a.stt.laengen) == 1                                  # nur einmal erkannt: das Vorab-Ergebnis
    assert "Ergebnis aus der Sprechpause genutzt" in caplog.text


def test_weitergesprochen_vorab_verworfen():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    kurze_pause = np.zeros(1280 * 8, dtype=np.int16)                # 0,64 s (abzüglich VAD-Nachhall): über 300, unter 800 ms
    signal = np.concatenate([stille, _vokal(1.0), kurze_pause, _vokal(1.0), stille, stille, stille])
    a = _assistent(signal, ["Wie spät", "Wie spät ist es heute?"])
    laufen_lassen(a, 3.5)
    assert a.gehirn.fragen_liste == ["Wie spät ist es heute?"]
    assert len(a.stt.laengen) == 2 and a.stt.laengen[1] > a.stt.laengen[0]


def test_ohne_vorab_wie_bisher():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    a = _assistent(np.concatenate([stille, _vokal(1.6), stille, stille, stille]), ["Wie spät ist es?"],
                   vorab_erkennung_ms=0)
    laufen_lassen(a, 3.0)
    assert a.gehirn.fragen_liste == ["Wie spät ist es?"] and len(a.stt.laengen) == 1


def test_vorab_nicht_waehrend_nur_das_wake_word_lief():
    a = Aufnahme(vad_modus=1, stille_ende_ms=800, max_sekunden=10)
    a.starten(5.0, vorlauf=_frames(_vokal(0.8)))
    stille = np.zeros(1280, dtype=np.int16)
    for _ in range(6):
        a.feed(stille)
    assert not a.vorab_moeglich(300)                                # erst das Wake Word, noch kein Befehl


# ---------------------------------------------------------------- F: „Verstanden“-Ton

def test_verstanden_ton_am_ende_der_aufnahme():
    stille = np.zeros(1280 * 10, dtype=np.int16)
    a = baue(_frames(np.concatenate([stille, _vokal(1.6), stille, stille, stille])), wake_bei=[3],
             stt_texte=["Wie spät ist es?"], nachfrage_s=0)
    laufen_lassen(a, 3.0)
    assert len(audio.ton_verstanden(FakeTTS.rate)) in a.lautsprecher.gespielt
    b = baue(_frames(np.concatenate([stille, _vokal(1.6), stille, stille, stille])), wake_bei=[3],
             stt_texte=["Wie spät ist es?"], nachfrage_s=0)
    b.cfg["aufnahme"]["verstanden_ton"] = False
    laufen_lassen(b, 3.0)
    assert len(audio.ton_verstanden(FakeTTS.rate)) not in b.lautsprecher.gespielt


# ---------------------------------------------------------------- G: Füllsatz

def test_fuellsatz_kommt_vorab_gerechnet_und_nur_einmal(caplog):
    caplog.set_level(logging.INFO)
    a = baue([], [], [])
    satz = STANDARD["tts"]["fuellsatz"]
    a.cfg["tts"]["fuellsatz"] = satz
    a.stimme.vorrechnen(satz)
    assert _warten(lambda: len(a.tts.texte) == 1)                  # beim Start gerechnet
    a._messung = {"start": time.monotonic()}
    a._fuellsatz()
    a._fuellsatz()                                                  # zweite Suche derselben Frage: nichts
    assert _warten(lambda: len(a.lautsprecher.gespielt) == 1)
    assert len(a.tts.texte) == 1                                    # gespielt, ohne neu zu rechnen
    assert "Füllsatz nach" in caplog.text
    a._messung = {"start": time.monotonic(), "erster_satz": time.monotonic()}
    a._fuellsatz()                                                  # Antwort läuft schon: kein Füllsatz
    time.sleep(0.2)
    assert len(a.lautsprecher.gespielt) == 1


def test_fuellsatz_abschaltbar():
    a = baue([], [], [])
    a.cfg["tts"]["fuellsatz"] = ""
    a._messung = {"start": time.monotonic()}
    a._fuellsatz()
    time.sleep(0.1)
    assert a.lautsprecher.gespielt == []


def test_websuche_ruft_den_fuellsatz(tmp_path):
    cfg = _mischen(STANDARD, {"websuche": {"anbieter": "aus"}})
    cfg["daten_ordner"] = tmp_path
    aufrufe = []
    w = Werkzeuge(cfg, ansage=lambda t: None, fuellen=lambda: aufrufe.append(1))
    w._w_websuche("Wetter Berlin")
    w._w_webseite_lesen("http://127.0.0.1:9/")
    assert aufrufe == [1, 1]
