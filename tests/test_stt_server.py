"""Eigene Spracherkennung: der kleine Server für den PC und die Umstellung auf dem Pi."""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import wave
import zipfile
from http.server import ThreadingHTTPServer

import httpx
import numpy as np
import pytest

from assistent.config import STANDARD, VOSK_URL, _mischen, laden, stt_server_adresse
from assistent.hoeren import stt_erstellen
from stt_server.server import handler_fuer, wav_lesen
from tests.test_modelle import Antwort, _modelle, _warten
from tests.test_web import web  # noqa: F401  (Fixture)


def _wav(rate=16000, kanaele=1, sekunden=0.5):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.full(int(rate * sekunden) * kanaele, 8192, dtype="<i2").tobytes())
    return b.getvalue()


@pytest.fixture
def stt():
    gesehen = []

    def erkennen(ton, prompt):
        gesehen.append((len(ton), prompt))
        return " Mach das Licht an. "

    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_fuer(erkennen, "test", "geheim"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", gesehen
    server.shutdown()


def _cfg(tmp_path, url):
    (tmp_path / "config.yaml").write_text(f"stt:\n  anbieter: server\n  server_url: {url}\n  prompt: Jarvis\n",
                                          encoding="utf-8")
    return laden(tmp_path / "config.yaml")


def test_pi_spricht_mit_eigenem_server(stt, tmp_path, monkeypatch):
    url, gesehen = stt
    monkeypatch.setenv("STT_API_KEY", "geheim")
    monkeypatch.setenv("GROQ_API_KEY", "groq-geheim")
    cfg = _cfg(tmp_path, url)
    assert cfg["stt"]["url"] == url + "/audio/transcriptions" and cfg["stt"]["api_key"] == "geheim"
    assert stt_erstellen(cfg).transkribieren(np.zeros(16000, dtype=np.int16)) == "Mach das Licht an."
    assert gesehen == [(16000, "Jarvis")]


def test_eigener_server_bekommt_keinen_groq_schluessel(tmp_path, monkeypatch):
    monkeypatch.delenv("STT_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "groq-geheim")
    s = stt_erstellen(_cfg(tmp_path, "http://pc:8090/v1"))
    assert "Authorization" not in s.client.headers
    with pytest.raises(RuntimeError, match="server_url"):
        stt_erstellen(_cfg(tmp_path, '""'))


def test_server_prueft_schluessel_und_datei(stt):
    url, _ = stt
    ziel = url + "/audio/transcriptions"
    assert httpx.post(ziel, files={"file": ("a.wav", _wav())}).status_code == 401
    kopf = {"Authorization": "Bearer geheim"}
    assert httpx.post(ziel, headers=kopf, files={"file": ("a.wav", b"kein wav")}).status_code == 400
    assert httpx.get(url + "/models", headers=kopf).json()["data"][0]["id"] == "test"


def test_wav_wird_mono_und_16_khz():
    ton = wav_lesen(_wav(rate=48000, kanaele=2, sekunden=1))
    assert len(ton) == 16000 and ton.dtype == np.float32 and abs(float(ton[100]) - 0.25) < 1e-6


def test_adresse():
    assert stt_server_adresse("http://pc:8090/v1/") == "http://pc:8090/v1/audio/transcriptions"
    assert stt_server_adresse("http://pc:8080/inference") == "http://pc:8080/inference"


def test_webinterface_umstellen(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    anfragen, online = [], [False]

    def netz(req, timeout=0):
        anfragen.append(req)
        if not online[0]:
            raise OSError("aus")
        return Antwort(json.dumps({"text": ""}).encode())

    text = "stt:\n  anbieter: groq   # Anbieter\n"
    m, neustarts = _modelle(tmp_path, netz, text)
    assert m.spracherkennung() == {"aktiv": "groq", "url": ""}
    assert "fehler" in m.spracherkennung_anwenden("server", "file:///x")
    assert "fehler" in m.spracherkennung_anwenden("server", "http://pc:8090/v1")     # Server aus
    assert (tmp_path / "config.yaml").read_text(encoding="utf-8") == text and not neustarts
    online[0] = True
    assert m.spracherkennung_anwenden("server", "http://pc:8090/v1")["ok"] and neustarts == [1]
    assert anfragen[-1].full_url == "http://pc:8090/v1/audio/transcriptions" and b"RIFF" in anfragen[-1].data
    assert m.spracherkennung() == {"aktiv": "server", "url": "http://pc:8090/v1"}
    assert "# Anbieter" in (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert "GROQ_API_KEY" in m.spracherkennung_anwenden("groq")["fehler"]
    m._env = lambda: {"GROQ_API_KEY": "k"}
    assert m.spracherkennung_anwenden("groq")["ok"]
    assert laden(tmp_path / "config.yaml")["stt"]["url"].startswith("https://api.groq.com")


def test_webinterface_schnittstelle(web):  # noqa: F811
    c, app, _, _ = web
    assert c("/api/spracherkennung")[0] == 401
    c.anmelden()
    assert c("/api/spracherkennung")[1]["aktiv"] == "groq"
    assert c("/api/spracherkennung", {"anbieter": "nix"})[0] == 400


# ---------------------------------------------------------------- Vosk (auf dem Pi)

class FakeVosk:
    """Attrappe für das Paket vosk: meldet nach dem ersten Block eine Sprechpause."""

    def __init__(self):
        self.bloecke, aussen = [], self

        class KaldiRecognizer:
            def __init__(self, modell, rate):
                assert rate == 16000
                self.n = 0

            def AcceptWaveform(self, roh):
                aussen.bloecke.append(len(roh))
                self.n += 1
                return self.n == 1

            def Result(self):
                return json.dumps({"text": "alexa mach"})

            def FinalResult(self):
                return json.dumps({"text": "das licht an"})

        self.KaldiRecognizer = KaldiRecognizer
        self.Model = lambda ordner: ordner
        self.SetLogLevel = lambda n: None


def _vosk_zip():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("vosk-model-small-de-0.15/am/final.mdl", "m")
        z.writestr("vosk-model-small-de-0.15/conf/model.conf", "c")
    return b.getvalue()


def test_vosk_holt_auch_den_teil_vor_der_sprechpause(tmp_path, monkeypatch):
    vosk = FakeVosk()
    monkeypatch.setitem(sys.modules, "vosk", vosk)
    cfg = _mischen(STANDARD, {"stt": {"anbieter": "vosk"}, "basis_ordner": tmp_path})
    with pytest.raises(RuntimeError, match="Vosk-Modell fehlt"):
        stt_erstellen(cfg)
    am = tmp_path / "modelle" / "vosk-de" / "am"
    am.mkdir(parents=True)
    (am / "final.mdl").write_text("m")
    assert stt_erstellen(cfg).transkribieren(np.ones(10000, dtype=np.int16)) == "alexa mach das licht an"
    assert vosk.bloecke == [8000, 8000, 4000]


def test_vosk_laden_testen_umstellen(tmp_path):
    urls = []

    def netz(req, timeout=0):
        urls.append(req.full_url)
        return Antwort(_vosk_zip())

    m, neustarts = _modelle(tmp_path, netz, "stt:\n  anbieter: groq   # Anbieter\n")
    m._vosk_lauf = lambda ordner, wav: ("wie warm ist es", "", 1.25)
    assert m.spracherkennung_anwenden("vosk") == {"ok": True, "laeuft": True}
    f = _warten(m)
    assert "fehler" not in f and neustarts == [1] and urls == [VOSK_URL]
    ordner = tmp_path / "modelle" / "vosk-de"
    assert (ordner / "am" / "final.mdl").is_file() and not list((tmp_path / "modelle").glob("*.zip*"))
    assert laden(tmp_path / "config.yaml")["stt"]["anbieter"] == "vosk"
    # Zweites Mal: liegt schon da, nichts wird geladen
    m.spracherkennung_anwenden("vosk")
    _warten(m)
    assert len(urls) == 1


def test_vosk_test_scheitert_bleibt_bei_groq(tmp_path):
    text = "stt:\n  anbieter: groq\n"
    m, neustarts = _modelle(tmp_path, lambda req, timeout=0: Antwort(_vosk_zip()), text)
    m._vosk_lauf = lambda ordner, wav: (None, "kein Speicher", 0.0)
    m.spracherkennung_anwenden("vosk")
    assert _warten(m)["fehler"] == "kein Speicher"
    assert not neustarts and (tmp_path / "config.yaml").read_text(encoding="utf-8") == text


# ---------------------------------------------------------------- Vosk auf dem Server

def test_server_vosk_laedt_modell_und_erkennt(tmp_path, monkeypatch):
    from stt_server import server as srv

    vosk = FakeVosk()
    monkeypatch.setitem(sys.modules, "vosk", vosk)
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path / "zustand"))
    urls = []

    def oeffnen(url, timeout=0):
        urls.append(url)
        return Antwort(_vosk_zip())

    monkeypatch.setattr(srv.urllib.request, "urlopen", oeffnen)
    erkennen = srv.MOTOREN["vosk"]("", 2)
    ordner = tmp_path / "zustand" / "vosk-de"
    assert urls == [srv.VOSK_URL] and (ordner / "am" / "final.mdl").is_file()
    assert [p.name for p in (tmp_path / "zustand").iterdir()] == ["vosk-de"]      # nichts Halbes liegt herum
    # dieselbe Auswertung wie auf dem Pi: auch das Stück vor der Sprechpause zählt
    assert erkennen(np.full(10000, 0.5, dtype=np.float32), "") == "alexa mach das licht an"
    assert vosk.bloecke == [8000, 8000, 4000]
    srv.MOTOREN["vosk"]("", 2)                                                     # liegt schon da
    assert len(urls) == 1
    assert srv.VOSK_URL == VOSK_URL                                                # dasselbe Modell wie auf dem Pi


def test_server_vosk_eigener_ordner_fehlt(tmp_path, monkeypatch):
    from stt_server import server as srv

    monkeypatch.setitem(sys.modules, "vosk", FakeVosk())
    with pytest.raises(RuntimeError, match="Vosk-Modell fehlt"):
        srv.MOTOREN["vosk"](str(tmp_path / "nix"), 2)


def test_server_vosk_lehnt_unsicheres_archiv_ab(tmp_path):
    from stt_server import server as srv

    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("../boese/am/final.mdl", "m")
    with pytest.raises(ValueError, match="unsicher"):
        srv.vosk_laden(tmp_path / "vosk-de", oeffnen=lambda url, timeout=0: Antwort(b.getvalue()))
    assert not (tmp_path / "vosk-de").exists() and not (tmp_path.parent / "boese").exists()


def test_einrichtungsskript_erkenner_waehlbar():
    from pathlib import Path

    s = (Path(__file__).resolve().parent.parent / "stt_server" / "einrichten_debian.sh").read_text(encoding="utf-8")
    assert "--motor \\${STT_MOTOR}" in s and '"vosk>=' in s
    # Neuer Schlüssel wird nur ergänzt, wenn er fehlt – eigene Werte bleiben
    assert "if ! grep -q '^STT_MOTOR=' \"$EINSTELLUNGEN\"; then" in s


def test_vosk_ordner_mit_laufwerk_und_mehreren_zustandsordnern(tmp_path, monkeypatch):
    """Regression: "C:\\..." wurde am Doppelpunkt zerschnitten, das Modell landete in einem Ordner "C"."""
    from stt_server import server as srv

    monkeypatch.setenv("STATE_DIRECTORY", f"{tmp_path / 'a'}{os.pathsep}{tmp_path / 'b'}")
    assert srv.vosk_ordner() == tmp_path / "a" / "vosk-de"
    monkeypatch.delenv("STATE_DIRECTORY")
    assert srv.vosk_ordner().parent.name == "modelle"
