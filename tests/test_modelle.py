"""Wake Word und Stimme übers Webinterface: Katalog, Download mit Fortschritt, Übernehmen, Hochladen."""
from __future__ import annotations

import io
import json
import time
import urllib.error

import pytest

from assistent.config import STANDARD, _mischen, laden
from assistent.web.modelle import HF, OWW, Modelle, yaml_wert_setzen
from tests.test_web import web  # noqa: F401  (Fixture)

KATALOG = {
    "de_DE-thorsten-medium": {"num_speakers": 1, "files": {
        "de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx": {"size_bytes": 63_000_000},
        "de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx.json": {"size_bytes": 5000}}},
    "de_DE-kerstin-low": {"num_speakers": 1, "files": {
        "de/de_DE/kerstin/low/de_DE-kerstin-low.onnx": {"size_bytes": 63_000_000}}},
    "en_US-lessac-medium": {"num_speakers": 1, "files": {}},
}


class Antwort(io.BytesIO):
    def __init__(self, daten: bytes):
        super().__init__(daten)
        self.headers = {"Content-Length": str(len(daten))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeNetz:
    def __init__(self, online=True):
        self.online = online
        self.urls = []

    def __call__(self, req, timeout=0):
        url = req.full_url
        self.urls.append(url)
        if not self.online:
            raise urllib.error.URLError("kein Netz")
        if url.endswith("voices.json"):
            return Antwort(json.dumps(KATALOG).encode())
        if url.endswith(".onnx.json"):
            return Antwort(b'{"audio": {"sample_rate": 22050}}')
        return Antwort(b"M" * 900_000)


def _modelle(tmp_path, netz=None, text="assistent:\n  name: Alexa\n"):
    (tmp_path / "config.yaml").write_text(text, encoding="utf-8")
    neustarts = []

    def speichern(t):
        (tmp_path / "config.yaml").write_text(t, encoding="utf-8")
        return {"ok": True}
    m = Modelle(tmp_path, lambda: {"text": (tmp_path / "config.yaml").read_text(encoding="utf-8")}, speichern,
                lambda: neustarts.append(1) or (0, ""), oeffnen=netz or FakeNetz(), ww_ordner=tmp_path / "oww",
                probe_lauf=lambda s, t: (b"RIFF....WAVE", ""))
    return m, neustarts


def _warten(m):
    for _ in range(200):
        if m.fortschritt().get("fertig"):
            return m.fortschritt()
        time.sleep(0.02)
    raise AssertionError("Download wurde nicht fertig")


def test_yaml_wert_setzen_behaelt_kommentare():
    text = ("assistent:\n  name: Alexa   # Name\n\n"
            "wakeword:\n  modell: hey_jarvis           # Vorinstalliert: …\n  schwelle: 0.5\n"
            "tts:\n  tempo: 1.05\n")
    t = yaml_wert_setzen(text, "wakeword", "modell", "alexa")
    assert '  modell: "alexa"           # Vorinstalliert: …\n' in t
    t = yaml_wert_setzen(t, "wakeword", "schwelle", 0.8)
    assert "  schwelle: 0.8\n" in t
    t = yaml_wert_setzen(t, "tts", "stimme", "de_DE-kerstin-low")   # fehlt noch → eingefügt
    t = yaml_wert_setzen(t, "leds", "aktiv", False)                  # Abschnitt fehlt → angehängt
    from assistent.config import yaml_laden

    d = yaml_laden(t, "x")
    assert d["wakeword"] == {"modell": "alexa", "schwelle": 0.8}
    assert d["tts"] == {"tempo": 1.05, "stimme": "de_DE-kerstin-low"} and d["leds"]["aktiv"] is False
    assert "# Name" in t


def test_stimmen_katalog_online_und_offline(tmp_path):
    m, _ = _modelle(tmp_path)
    s = m.stimmen()
    ids = [x["id"] for x in s["liste"]]
    assert s["online"] and "de_DE-kerstin-low" in ids and "en_US-lessac-medium" not in ids
    assert s["aktiv"] == "de_DE-thorsten-medium"
    assert next(x for x in s["liste"] if x["id"] == "de_DE-thorsten-medium")["mb"] == 63
    # Ohne Internet und ohne Zwischenspeicher: eingebaute Liste
    (tmp_path / "b").mkdir()
    m2, _ = _modelle(tmp_path / "b", FakeNetz(online=False))
    s2 = m2.stimmen()
    assert not s2["online"] and "de_DE-ramona-low" in [x["id"] for x in s2["liste"]]


def test_stimme_laden_mit_fortschritt_und_uebernehmen(tmp_path):
    netz = FakeNetz()
    m, neustarts = _modelle(tmp_path, netz, "tts:\n  stimme: de_DE-thorsten-medium   # Stimme\n  tempo: 1.05\n")
    assert "fehler" in m.anwenden("stimme", "de_DE-kerstin-low")          # noch nicht geladen
    assert m.laden_starten("stimme", "de_DE-kerstin-low", anwenden=True) == {"ok": True}
    f = _warten(m)
    assert "fehler" not in f and f["geladen"] == f["gesamt"] > 900_000
    assert HF + "de/de_DE/kerstin/low/de_DE-kerstin-low.onnx" in netz.urls
    assert (tmp_path / "stimmen" / "de_DE-kerstin-low.onnx").exists()
    assert not list((tmp_path / "stimmen").glob("*.part"))
    cfg = laden(tmp_path / "config.yaml")
    assert cfg["tts"]["stimme"] == "de_DE-kerstin-low" and cfg["tts"]["tempo"] == 1.05
    assert "# Stimme" in (tmp_path / "config.yaml").read_text() and neustarts == [1]
    assert next(x for x in m.stimmen()["liste"] if x["id"] == "de_DE-kerstin-low")["installiert"]


def test_download_fehler_und_ungueltige_namen(tmp_path):
    m, neustarts = _modelle(tmp_path, FakeNetz(online=False))
    assert "fehler" in m.laden_starten("stimme", "../../etc/passwd")
    assert "fehler" in m.laden_starten("wakeword", "hey_claude")
    m.laden_starten("stimme", "de_DE-kerstin-low", anwenden=True)
    f = _warten(m)
    assert "Internet" in f["fehler"] and not neustarts
    assert not (tmp_path / "stimmen" / "de_DE-kerstin-low.onnx").exists()


def test_wakeword_laden_hochladen_und_uebernehmen(tmp_path):
    netz = FakeNetz()
    m, neustarts = _modelle(tmp_path, netz, "wakeword:\n  modell: hey_jarvis\n  schwelle: 0.5\n")
    ww = m.wakewords()
    assert ww["aktiv"] == "hey_jarvis" and not any(x["installiert"] for x in ww["liste"])
    m.laden_starten("wakeword", "alexa", anwenden=True, schwelle=0.8)
    assert "fehler" not in _warten(m)
    assert OWW + "alexa_v0.1.onnx" in netz.urls and OWW + "melspectrogram.onnx" in netz.urls
    cfg = laden(tmp_path / "config.yaml")
    assert cfg["wakeword"]["modell"] == "alexa" and cfg["wakeword"]["schwelle"] == 0.8 and neustarts == [1]
    # Eigenes Modell
    assert "fehler" in m.wakeword_hochladen("../böse.onnx", b"x" * 5000)
    assert "fehler" in m.wakeword_hochladen("hey_claude.tflite", b"x" * 5000)
    e = m.wakeword_hochladen("hey_claude.onnx", b"x" * 5000)
    assert e["ok"] and any(x["id"] == e["id"] and x["eigen"] for x in m.wakewords()["liste"])
    assert m.anwenden("wakeword", e["id"])["ok"]
    assert laden(tmp_path / "config.yaml")["wakeword"]["modell"] == e["id"]
    assert "fehler" in m.anwenden("wakeword", "/etc/passwd")


def test_webinterface_modelle(web):  # noqa: F811
    c, app, _, tmp_path = web
    app.modelle = Modelle(tmp_path, app.config_lesen, app.config_speichern, lambda: (0, ""),
                          oeffnen=FakeNetz(), ww_ordner=tmp_path / "oww", probe_lauf=lambda s, t: (b"RIFFxxxxWAVE", ""))
    c.anmelden()
    code, j = c("/api/modelle")
    assert code == 200 and j["stimme"]["aktiv"] == "de_DE-thorsten-medium" and j["wakeword"]["liste"]
    assert c("/api/modelle", {"aktion": "laden", "art": "stimme", "id": "de_DE-kerstin-low", "anwenden": True})[0] == 200
    _warten(app.modelle)
    assert c("/api/modelle/fortschritt")[1]["fertig"]
    assert laden(tmp_path / "config.yaml")["tts"]["stimme"] == "de_DE-kerstin-low"
    assert (tmp_path / "config.yaml.vorher").exists()
    code, wav = c("/api/modelle/probe?stimme=de_DE-kerstin-low")
    assert code == 200 and wav.startswith("RIFF")
    assert c("/api/modelle/probe?stimme=de_DE-ramona-low")[0] == 400
    code, j = c("/api/modelle/hochladen?name=hey_claude.onnx", roh=b"o" * 3000)
    assert code == 200 and j["id"].endswith("hey_claude.onnx")
    assert c("/api/modelle", {"aktion": "anwenden", "art": "wakeword", "id": j["id"], "schwelle": "x"})[0] == 400
    assert c("/api/modelle", {"aktion": "anwenden", "art": "wakeword", "id": j["id"], "schwelle": 0.6})[0] == 200
    assert laden(tmp_path / "config.yaml")["wakeword"]["schwelle"] == 0.6
