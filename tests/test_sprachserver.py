"""Phonon auf einem eigenen Server im Heimnetz: der Server, die Sprachausgabe auf dem Pi und das Webinterface."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import numpy as np
import pytest

from assistent import sprechen
from assistent.config import STANDARD, _mischen, laden, tts_server_adresse
from assistent.sprechen import SprachServer, tts_erstellen, wav_zu_ton
from stt_server.tts_server import handler_fuer, wav_bauen
from tests.test_modelle import Antwort, FakeNetz, FakePiper, _modelle, _warten
from tests.test_web import web  # noqa: F401  (Fixture)

WURZEL = Path(__file__).resolve().parent.parent


@pytest.fixture
def tts():
    gesehen = []

    def phonon(text, stimme):
        gesehen.append((text, stimme))
        return np.full(4800, 0.5, dtype=np.float32)

    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_fuer(phonon, 48000, "phonon", "geheim"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", gesehen
    server.shutdown()


def test_adresse():
    assert tts_server_adresse("http://vm:8091/v1/") == "http://vm:8091/v1/audio/speech"
    assert tts_server_adresse("http://vm:8091/v1/audio/speech") == "http://vm:8091/v1/audio/speech"
    assert tts_server_adresse("") == ""


def test_wav_hin_und_zurueck():
    ton, rate = wav_zu_ton(wav_bauen(np.array([0.5, -2.0, 0.0], dtype=np.float32), 24000))
    assert rate == 24000 and abs(float(ton[0]) - 0.5) < 1e-3 and float(ton[1]) < -0.99


def test_server_prueft_schluessel_text_und_stimme(tts):
    url, gesehen = tts
    ziel = url + "/audio/speech"
    assert httpx.post(ziel, json={"input": "Hallo", "voice": "Henrik"}).status_code == 401
    kopf = {"Authorization": "Bearer geheim"}
    assert httpx.post(ziel, headers=kopf, json={"input": "", "voice": "Henrik"}).status_code == 400
    assert httpx.post(ziel, headers=kopf, json={"input": "x" * 2001, "voice": "Henrik"}).status_code == 400
    assert httpx.post(ziel, headers=kopf, json={"input": "Hallo", "voice": "../etc"}).status_code == 400
    assert httpx.post(ziel, headers=kopf, content=b"kein json").status_code == 400
    assert httpx.get(url + "/models", headers=kopf).json()["data"][0]["id"] == "phonon"
    assert not gesehen
    r = httpx.post(ziel, headers=kopf, json={"input": " Hallo ", "voice": "Nele"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert wav_zu_ton(r.content)[1] == 48000 and gesehen == [("Hallo", "Nele")]


def _cfg(tmp_path, url):
    (tmp_path / "config.yaml").write_text(f"tts:\n  engine: server\n  server_url: {url}\n  phonon_stimme: Jule\n",
                                          encoding="utf-8")
    return laden(tmp_path / "config.yaml")


def test_pi_spricht_ueber_den_server(tts, tmp_path, monkeypatch):
    url, gesehen = tts
    monkeypatch.setenv("TTS_API_KEY", "geheim")
    s = tts_erstellen(_cfg(tmp_path, url))
    assert isinstance(s, SprachServer)
    ton = s.synthetisieren("Mach das Licht an.")
    # 4800 Werte bei 48 kHz → 2400 bei 24 kHz, dazu die Pause nach dem Satz
    assert s.rate == 24000 and len(ton) == 2400 + int(24000 * 0.12)
    assert gesehen == [("Mach das Licht an.", "Jule")]


def test_server_aus_spricht_piper_und_wartet():
    class Aus:
        anfragen = 0

        def post(self, url, json):
            Aus.anfragen += 1
            raise httpx.ConnectError("Verbindung abgelehnt")

    s = SprachServer("http://vm:8091/v1", "Henrik", "", FakePiper, http=Aus())
    assert len(s.synthetisieren("eins")) == 24000          # Piper, auf 24 kHz umgerechnet
    s.synthetisieren("zwei")
    assert Aus.anfragen == 1                                # erst nach der Pause wieder versuchen


def test_server_fehler_spricht_piper():
    class Fehler:
        def post(self, url, json):
            return type("R", (), {"status_code": 401, "content": b"", "text": "nein"})()

    assert len(SprachServer("http://vm:8091/v1", "Henrik", "", FakePiper, http=Fehler()).synthetisieren("x")) == 24000


def test_ohne_adresse_piper(monkeypatch):
    monkeypatch.setattr(sprechen, "Piper", lambda ordner, stimme, tempo: "piper")
    cfg = _mischen(STANDARD, {"tts": {"engine": "server"}, "stimmen_ordner": "x"})
    assert tts_erstellen(cfg) == "piper"


def test_schluessel_geht_nur_mit_wenn_gesetzt():
    assert "Authorization" not in SprachServer("http://vm:8091/v1", "Henrik", "", FakePiper).http.headers
    s = SprachServer("http://vm:8091/v1", "Henrik", "k", FakePiper)
    assert s.http.headers["Authorization"] == "Bearer k" and s.url == "http://vm:8091/v1/audio/speech"


# ---------------------------------------------------------------- Webinterface

def test_webinterface_testen_und_umstellen(tmp_path):
    anfragen, online = [], [False]

    def netz(req, timeout=0):
        anfragen.append(req)
        if not online[0]:
            raise urllib.error.URLError("aus")
        return Antwort(b"RIFFdaten")

    text = "tts:\n  engine: piper   # Stimme\n  stimme: de_DE-thorsten-medium\n"
    m, neustarts = _modelle(tmp_path, netz, text)
    s = m.stimmen()
    assert s["engine"] == "piper" and s["server"]["url"] == ""
    assert "server:Henrik" in [x["id"] for x in s["server"]["liste"]]
    assert "fehler" in m.laden_starten("stimme", "server:Henrik", anwenden=True)                  # keine Adresse
    assert "fehler" in m.laden_starten("stimme", "server:Nix", url="http://vm:8091/v1", anwenden=True)
    assert m.laden_starten("stimme", "server:Nele", url="http://vm:8091/v1/", anwenden=True) == {"ok": True}
    assert "antwortet nicht" in _warten(m)["fehler"]                                               # Server aus
    assert (tmp_path / "config.yaml").read_text(encoding="utf-8") == text and not neustarts
    online[0] = True
    m.laden_starten("stimme", "server:Nele", url="http://vm:8091/v1/", anwenden=True)
    assert "fehler" not in _warten(m) and neustarts == [1]
    assert anfragen[-1].full_url == "http://vm:8091/v1/audio/speech"
    assert json.loads(anfragen[-1].data)["voice"] == "Nele"
    cfg = laden(tmp_path / "config.yaml")["tts"]
    assert (cfg["engine"], cfg["server_url"], cfg["phonon_stimme"]) == ("server", "http://vm:8091/v1", "Nele")
    s = m.stimmen()
    assert s["engine"] == "server" and s["server"]["aktiv"] == "server:Nele" and s["server"]["url"] == "http://vm:8091/v1"
    assert "# Stimme" in (tmp_path / "config.yaml").read_text(encoding="utf-8")
    # Probe hören nimmt die eingestellte Adresse, wenn keine mitkommt
    assert m.probe("server:Henrik", "Hallo") == (b"RIFFdaten", "")
    assert m.probe("server:../x", "Hallo")[0] is None


def test_webinterface_schickt_schluessel_und_erkennt_falsche_antwort(tmp_path):
    anfragen = []

    def netz(req, timeout=0):
        anfragen.append(req)
        return Antwort(b"<html>SearXNG</html>")

    m, _ = _modelle(tmp_path, netz)
    m._env = lambda: {"TTS_API_KEY": "k"}
    wav, fehler = m.probe("server:Henrik", "", url="http://vm:8080")
    assert wav is None and "Port 8091" in fehler
    assert anfragen[-1].get_header("Authorization") == "Bearer k"


def test_gradium_aktiv_wird_im_webinterface_angezeigt(tmp_path):
    """Regression: bei tts.engine: gradium stand im Auswahlfeld Piper."""
    m, _ = _modelle(tmp_path, FakeNetz(online=False), "tts:\n  engine: gradium\n")
    assert m.stimmen()["engine"] == "gradium"


def test_webinterface_reicht_adresse_durch(web):  # noqa: F811
    c, app, _, _ = web
    c.anmelden()
    code, j = c("/api/modelle", {"aktion": "laden", "art": "stimme", "id": "server:Henrik", "anwenden": True})
    assert code == 400 and "Serveradresse" in j["fehler"]
    assert "Serveradresse" in c("/api/modelle/probe?stimme=server%3AHenrik")[1]["fehler"]


def test_einrichtungsskript_ist_gueltig():
    skript = WURZEL / "stt_server" / "einrichten_debian.sh"
    assert b"\r\n" not in skript.read_bytes()
    # Regression: beide Dienste teilen /var/lib/sprachserver – mit verschiedenen Nutzern würde systemd den Ordner
    # beim Start des zweiten Dienstes umschreiben, und der erste dürfte nicht mehr hinein
    assert skript.read_text(encoding="utf-8").count("User=sprachserver\nStateDirectory=sprachserver") == 2
    if sys.platform == "win32" or not shutil.which("bash"):
        pytest.skip("braucht bash (unter Windows ist das oft nur der WSL-Platzhalter)")
    r = subprocess.run(["bash", "-n", str(skript)], capture_output=True)
    assert r.returncode == 0, r.stderr
