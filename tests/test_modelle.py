"""Wake Word, Stimme und Sprachmodell übers Webinterface: Katalog, Download mit Fortschritt, Übernehmen, Hochladen."""
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

import numpy as np
import pytest

from assistent.config import PHONON_DATEIEN, STANDARD, _mischen, laden, phonon_modell
from assistent.web.modelle import (ANTHROPIC_MODELLE, HF, OPENAI_MODELLE, OWW, Modelle, yaml_oben_setzen,
                                   phonon_fehlertext, yaml_wert_setzen)
from assistent import sprechen
from assistent.sprechen import ElevenLabs, Gradium, Phonon, tts_erstellen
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


class FakeModellServer:
    """Antwortet auf /models wie Anthropic bzw. ein OpenAI-kompatibler Server."""

    def __init__(self, online=True):
        self.online = online
        self.anfragen = []

    def __call__(self, req, timeout=0):
        self.anfragen.append(req)
        if not self.online:
            raise urllib.error.URLError("kein Netz")
        if req.full_url == ANTHROPIC_MODELLE:
            return Antwort(json.dumps({"data": [{"id": "claude-neu-9", "display_name": "Claude Neu 9"}]}).encode())
        if req.full_url == OPENAI_MODELLE:   # OpenAI meldet alles durcheinander, auch Bild-, Ton- und Einbettungsmodelle
            ids = ["whisper-1", "gpt-4.1-mini", "text-embedding-3-small", "gpt-4o-mini-tts", "o4-mini", "gpt-image-1",
                   "gpt-4o-realtime-preview", "gpt-4.1", "dall-e-3", "gpt-4.1-mini-2025-04-14", "omni-moderation-latest",
                   "gpt-4o-mini-search-preview", "chatgpt-4o-latest", "gpt-4o-transcribe"]
            return Antwort(json.dumps({"data": [{"id": i} for i in ids]}).encode())
        return Antwort(json.dumps({"data": [{"id": "qwen-klein"}, {"id": "qwen-gross"}]}).encode())


SM_CONFIG = ("gehirn: lokal   # claude | lokal\n"
             "lokal:\n  url: \"http://basalt:8080/v1\"   # Server\n  modell: qwen-klein\n"
             "claude:\n  modell: claude-haiku-5-5     # schnell\n")


def _sprachmodell(tmp_path, server=None, text=SM_CONFIG, env=None):
    server = server or FakeModellServer()
    m, neustarts = _modelle(tmp_path, server, text)
    m._env = lambda: env or {}
    return m, neustarts, server


@pytest.fixture(autouse=True)
def _ohne_echte_schluessel(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LOKAL_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


def test_sprachmodell_openai_nur_chat_modelle_und_mit_schluessel(tmp_path):
    m, _, server = _sprachmodell(tmp_path)
    s = m.sprachmodell("openai")                       # ohne Schlüssel: Ersatzliste, keine Anfrage
    assert "OPENAI_API_KEY" in s["hinweis"] and not server.anfragen
    assert [x["id"] for x in s["liste"]] == ["gpt-4.1-mini", "gpt-4.1", "gpt-4o-mini"] and s["modell"] == "gpt-4.1-mini"
    m._env = lambda: {"OPENAI_API_KEY": "sk-test"}
    s = m.sprachmodell("openai")
    assert [x["id"] for x in s["liste"]] == ["chatgpt-4o-latest", "gpt-4.1", "gpt-4.1-mini", "o4-mini"]
    assert server.anfragen[-1].full_url == OPENAI_MODELLE
    assert server.anfragen[-1].get_header("Authorization") == "Bearer sk-test"
    assert s["aktiv"]["gehirn"] == "lokal" and s["gehirn"] == "openai"


def test_sprachmodell_openai_umstellen_und_zurueck(tmp_path):
    m, neustarts, _ = _sprachmodell(tmp_path)
    assert "OPENAI_API_KEY" in m.sprachmodell_anwenden("openai", "gpt-4.1-mini")["fehler"]
    assert not neustarts and (tmp_path / "config.yaml").read_text(encoding="utf-8") == SM_CONFIG
    m._env = lambda: {"OPENAI_API_KEY": "sk-test"}
    assert m.sprachmodell_anwenden("openai", "gpt-4.1")["ok"]
    text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert 'gehirn: "openai"   # claude | lokal\n' in text and "# Server" in text    # Kommentare bleiben
    cfg = laden(tmp_path / "config.yaml")
    assert cfg["gehirn"] == "openai" and cfg["openai"]["modell"] == "gpt-4.1" and neustarts == [1]
    assert cfg["openai"]["url"] == "https://api.openai.com/v1"                      # Standard bleibt
    assert cfg["lokal"]["modell"] == "qwen-klein"                                    # bleibt für den Rückweg erhalten
    s = m.sprachmodell()                                                             # jetzt ist OpenAI aktiv
    assert s["gehirn"] == "openai" and s["aktiv"] == {"gehirn": "openai", "modell": "gpt-4.1", "url": "http://basalt:8080/v1"}
    assert m.sprachmodell_anwenden("lokal", "qwen-gross")["ok"] and laden(tmp_path / "config.yaml")["gehirn"] == "lokal"


def test_sprachmodell_liste_vom_eigenen_server(tmp_path):
    m, _, server = _sprachmodell(tmp_path, env={"LOKAL_API_KEY": "geheim"})
    s = m.sprachmodell()
    assert s["gehirn"] == "lokal" and s["modell"] == "qwen-klein" and not s["hinweis"]
    assert [x["id"] for x in s["liste"]] == ["qwen-klein", "qwen-gross"]
    assert server.anfragen[-1].full_url == "http://basalt:8080/v1/models"
    assert server.anfragen[-1].get_header("Authorization") == "Bearer geheim"
    # Anderer Server: dessen erstes Modell, das bisherige wird nicht hineingemischt
    s = m.sprachmodell("lokal", "http://anderer:11434/v1/")
    assert s["url"] == "http://anderer:11434/v1" and s["modell"] == "qwen-klein"
    assert s["aktiv"]["url"] == "http://basalt:8080/v1"


def test_sprachmodell_liste_nur_ueber_http(tmp_path):
    m, _, server = _sprachmodell(tmp_path)
    s = m.sprachmodell("lokal", "file:///etc")
    assert s["hinweis"] and not server.anfragen


def test_sprachmodell_claude_mit_und_ohne_schluessel(tmp_path):
    m, neustarts, server = _sprachmodell(tmp_path)
    s = m.sprachmodell("claude")
    assert "ANTHROPIC_API_KEY" in s["hinweis"] and not server.anfragen
    assert "claude-sonnet-5-5" in [x["id"] for x in s["liste"]]
    assert "ANTHROPIC_API_KEY" in m.sprachmodell_anwenden("claude", "claude-sonnet-5-5")["fehler"]
    assert not neustarts and (tmp_path / "config.yaml").read_text(encoding="utf-8") == SM_CONFIG
    m._env = lambda: {"ANTHROPIC_API_KEY": "sk-test"}
    s = m.sprachmodell("claude")
    assert [x["id"] for x in s["liste"]] == ["claude-haiku-5-5", "claude-neu-9"]
    assert server.anfragen[-1].get_header("X-api-key") == "sk-test"


def test_sprachmodell_umstellen_und_zurueck(tmp_path):
    m, neustarts, _ = _sprachmodell(tmp_path, env={"ANTHROPIC_API_KEY": "sk-test"})
    assert m.sprachmodell_anwenden("claude", "claude-sonnet-5-5")["ok"]
    text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert 'gehirn: "claude"   # claude | lokal\n' in text and "# schnell" in text
    cfg = laden(tmp_path / "config.yaml")
    assert cfg["gehirn"] == "claude" and cfg["claude"]["modell"] == "claude-sonnet-5-5"
    assert cfg["lokal"]["modell"] == "qwen-klein"                    # bleibt für den Rückweg erhalten
    assert m.sprachmodell_anwenden("lokal", "qwen-gross", "http://neu:8080/v1")["ok"]
    cfg = laden(tmp_path / "config.yaml")
    assert cfg["gehirn"] == "lokal" and cfg["lokal"] == dict(cfg["lokal"], modell="qwen-gross", url="http://neu:8080/v1")
    assert "# Server" in (tmp_path / "config.yaml").read_text(encoding="utf-8") and neustarts == [1, 1]


def test_sprachmodell_ungueltige_eingaben(tmp_path):
    m, neustarts, _ = _sprachmodell(tmp_path, text="assistent:\n  name: Alexa\n")
    for gehirn, modell, url in [("gpt", "x", ""), ("lokal", "", "http://a/v1"), ("lokal", 'x"\ny: 1', "http://a/v1"),
                                ("lokal", "x", ""), ("lokal", "x", "file:///etc/passwd")]:
        assert "fehler" in m.sprachmodell_anwenden(gehirn, modell, url), (gehirn, modell, url)
    assert not neustarts


def test_sprachmodell_server_aus_warnt_aber_speichert(tmp_path):
    m, neustarts, _ = _sprachmodell(tmp_path, FakeModellServer(online=False), "assistent:\n  name: Alexa\n")
    e = m.sprachmodell_anwenden("lokal", "qwen", "http://basalt:8080/v1")
    assert e["ok"] and "Achtung" in e["hinweis"] and neustarts == [1]
    cfg = laden(tmp_path / "config.yaml")
    assert cfg["gehirn"] == "lokal" and cfg["lokal"]["url"] == "http://basalt:8080/v1"


def test_neue_serveradresse_ohne_modellliste_behaelt_das_modell(tmp_path):
    """Regression: Antwortete der neue Server (noch) nicht, war kein Modell gewählt – das Webinterface hielt dann
    nichts für geändert, und die neue Adresse war nach dem Speichern und Neustart wieder die alte."""
    server = FakeModellServer(online=False)
    m, neustarts, _ = _sprachmodell(tmp_path, server)
    s = m.sprachmodell("lokal", "http://neu:8080/v1")
    assert s["url"] == "http://neu:8080/v1" and s["modell"] == "qwen-klein" and "nicht abrufbar" in s["hinweis"]
    assert [x["id"] for x in s["liste"]] == ["qwen-klein"]           # wählbar, sonst bleibt die Auswahl leer
    assert m.sprachmodell_anwenden("lokal", s["modell"], s["url"], neustart=False)["ok"] and not neustarts
    assert laden(tmp_path / "config.yaml")["lokal"]["url"] == "http://neu:8080/v1"
    # Bietet der neue Server das bisherige Modell nicht an, wird sein erstes vorgeschlagen
    server.online = True
    m.sprachmodell_anwenden("lokal", "anderes", "http://basalt:8080/v1")
    assert m.sprachmodell("lokal", "http://dritter:8080/v1")["modell"] == "qwen-klein"


def test_sprachmodell_prueft_nach(tmp_path):
    m, neustarts, _ = _sprachmodell(tmp_path)
    m._config_speichern = lambda text: {"ok": True}           # meldet Erfolg, schreibt aber nichts
    e = m.sprachmodell_anwenden("lokal", "qwen-gross", "http://neu:8080/v1")
    assert "Nachlesen" in e["fehler"] and "lokal.url" in e["fehler"] and not neustarts


def test_yaml_setzen_bei_leerem_wert_behaelt_zeilenumbruch():
    # Regression: "url:" ohne Wert verschluckte den Zeilenumbruch und klebte die nächste Zeile an
    t = yaml_wert_setzen("lokal:\n  url:\n  modell: x\n", "lokal", "url", "http://a/v1")
    assert t == 'lokal:\n  url:"http://a/v1"\n  modell: x\n'.replace('url:"', 'url: "')
    assert yaml_oben_setzen("gehirn:\nlokal: {}\n", "gehirn", "lokal") == 'gehirn: "lokal"\nlokal: {}\n'


def test_webinterface_sprachmodell(web):  # noqa: F811
    c, app, _, tmp_path = web
    app.modelle = Modelle(tmp_path, app.config_lesen, app.config_speichern, lambda: (0, ""),
                          oeffnen=FakeModellServer(), ww_ordner=tmp_path / "oww")
    assert c("/api/sprachmodell")[0] == 401
    c.anmelden()
    code, j = c("/api/sprachmodell?gehirn=lokal&url=http%3A%2F%2Fbasalt%3A8080%2Fv1")
    assert code == 200 and [x["id"] for x in j["liste"]] == ["qwen-klein", "qwen-gross"]
    code, j = c("/api/sprachmodell", {"gehirn": "lokal", "modell": "qwen-gross", "url": "http://basalt:8080/v1"})
    assert code == 200 and j["ok"]
    assert laden(tmp_path / "config.yaml")["lokal"]["modell"] == "qwen-gross"
    assert c("/api/sprachmodell", {"gehirn": "lokal", "modell": ""})[0] == 400


# ---------------------------------------------------------------- Phonon

class FakePtts:
    """Attrappe für das Paket ptts."""

    def __init__(self, fehler=None):
        self.threads, self.fehler, self.texte = None, fehler, []
        aussen = self

        class TTS:
            sample_rate = 24000

            def __init__(self, modell, lang, quant):
                if aussen.fehler:
                    raise aussen.fehler
                aussen.modell = (modell, lang, quant)

            def synth(self, text, voice):
                aussen.texte.append((text, voice))
                return np.full(2400, 0.5, dtype=np.float32)

        self.TTS = TTS

    def set_num_threads(self, n):
        self.threads = n


def test_phonon_sprachausgabe(monkeypatch):
    ptts = FakePtts()
    monkeypatch.setitem(sys.modules, "ptts", ptts)
    tts = tts_erstellen(_mischen(STANDARD, {"tts": {"engine": "phonon", "phonon_stimme": "Nele"}}))
    assert isinstance(tts, Phonon) and tts.rate == 24000 and ptts.threads == 2
    assert ptts.modell == ("hf://gradium/phonon-40m-de", "de", "q8")
    ton = tts.synthetisieren("Guten Tag.")
    assert ton.dtype == np.float32 and len(ton) == 2400 + int(24000 * 0.12)
    assert ptts.texte[-1] == ("Guten Tag.", "Nele")


def test_phonon_ausfall_spricht_piper(monkeypatch):
    monkeypatch.setitem(sys.modules, "ptts", FakePtts(fehler=OSError("403 gated")))
    monkeypatch.setattr(sprechen, "Piper", lambda ordner, stimme, tempo: ("piper", stimme))
    cfg = _mischen(STANDARD, {"tts": {"engine": "phonon"}, "stimmen_ordner": "x"})
    assert tts_erstellen(cfg) == ("piper", "de_DE-thorsten-medium")


def test_phonon_testen_dann_umstellen(tmp_path):
    m, neustarts = _modelle(tmp_path, text="tts:\n  stimme: de_DE-thorsten-medium   # Piper\n  tempo: 0.95\n")
    m._phonon_lauf = lambda name, text: (b"RIFF", "", (3.0, 2.0))
    s = m.stimmen()
    assert s["engine"] == "piper" and "phonon:Henrik" in [x["id"] for x in s["phonon"]["liste"]]
    assert m.laden_starten("stimme", "phonon:Nele", anwenden=True) == {"ok": True}
    f = _warten(m)
    assert "3,0 s" in f["hinweis"] and "langsamer als Echtzeit" in f["hinweis"] and neustarts == [1]
    cfg = laden(tmp_path / "config.yaml")["tts"]
    assert cfg["engine"] == "phonon" and cfg["phonon_stimme"] == "Nele" and cfg["stimme"] == "de_DE-thorsten-medium"
    assert "# Piper" in (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert m.stimmen()["engine"] == "phonon" and m.stimmen()["phonon"]["aktiv"] == "phonon:Nele"
    # Zurück zu Piper stellt auch den Motor um
    (tmp_path / "stimmen").mkdir()
    (tmp_path / "stimmen" / "de_DE-kerstin-low.onnx").write_bytes(b"x")
    assert m.anwenden("stimme", "de_DE-kerstin-low")["ok"]
    assert laden(tmp_path / "config.yaml")["tts"]["engine"] == "piper"


def test_phonon_test_scheitert_nichts_wird_umgestellt(tmp_path):
    text = "tts:\n  stimme: de_DE-thorsten-medium\n"
    m, neustarts = _modelle(tmp_path, text=text)
    m._phonon_lauf = lambda name, t: (None, "geht nicht", None)
    m.laden_starten("stimme", "phonon:Henrik", anwenden=True)
    assert _warten(m)["fehler"] == "geht nicht"
    assert not neustarts and (tmp_path / "config.yaml").read_text(encoding="utf-8") == text
    assert "fehler" in m.laden_starten("stimme", "phonon:Unbekannt", anwenden=True)
    assert m.probe("phonon:Unbekannt", "")[0] is None
    assert m.probe("phonon:Henrik", "") == (None, "geht nicht")


def test_phonon_fehlertexte():
    assert "Prozessor" in phonon_fehlertext(-4, "", True)
    assert "Speicher" in phonon_fehlertext(-9, "", True)
    assert "requirements" in phonon_fehlertext(1, "ModuleNotFoundError: No module named 'ptts'", True)
    assert "HF_TOKEN" in phonon_fehlertext(1, "HTTP status 401 Unauthorized", True)
    assert "HF_TOKEN" in phonon_fehlertext(1, "irgendwas", False)
    assert "huggingface.co/settings/tokens" in phonon_fehlertext(1, "401", True)   # Konto, nicht Modellseite
    assert "irgendwas" in phonon_fehlertext(1, "irgendwas", True)


def test_phonon_testprozess_bekommt_token_aus_env(tmp_path, monkeypatch):
    m, _ = _modelle(tmp_path)
    m._env = lambda: {"HF_TOKEN": "hf_neu"}
    aufrufe = []

    def run(befehl, **k):
        aufrufe.append((befehl, k))
        return subprocess.CompletedProcess(befehl, 0, b"RIFFdaten", b"ZEIT 1.50 2.00\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert m._phonon_subprozess("Henrik", "Hallo") == (b"RIFFdaten", "", (1.5, 2.0))
    befehl, k = aufrufe[0]
    assert befehl[3:] == ["--phonon", "hf://gradium/phonon-40m-de", "Henrik", "2"] and k["env"]["HF_TOKEN"] == "hf_neu"


# ---------------------------------------------------------------- Gradium-Cloud

class FakeHttp:
    def __init__(self, status=200, inhalt=np.full(2400, 16384, dtype="<i2").tobytes()):
        self.status, self.inhalt, self.anfragen = status, inhalt, []

    def post(self, url, json):
        self.anfragen.append((url, json))
        return type("R", (), {"status_code": self.status, "content": self.inhalt, "text": "nein"})()


class FakePiper:
    rate = 22050

    def synthetisieren(self, text):
        return np.ones(22050, dtype=np.float32)


def test_gradium_sprachausgabe():
    http = FakeHttp()
    g = Gradium("https://api.example/api/", "stimme1", "schluessel", lambda: pytest.fail("Piper unnötig"), http=http)
    ton = g.synthetisieren("Hallo")
    assert g.rate == 24000 and len(ton) == 2400 + int(24000 * 0.12) and ton[0] == 0.5
    assert http.anfragen == [("https://api.example/api/speech/tts",
                              {"text": "Hallo", "voice_id": "stimme1", "output_format": "pcm_24000", "only_audio": True})]


def test_gradium_fehler_spricht_piper_und_wartet():
    http = FakeHttp(status=401)
    g = Gradium("https://api.example/api", "s", "k", FakePiper, http=http)
    assert len(g.synthetisieren("eins")) == 24000          # auf die Rate der Ausgabe umgerechnet
    g.synthetisieren("zwei")
    assert len(http.anfragen) == 1                          # erst nach der Pause wieder versuchen


def test_gradium_ohne_schluessel_piper(monkeypatch):
    monkeypatch.delenv("GRADIUM_API_KEY", raising=False)
    monkeypatch.setattr(sprechen, "Piper", lambda ordner, stimme, tempo: "piper")
    assert tts_erstellen(_mischen(STANDARD, {"tts": {"engine": "gradium"}, "stimmen_ordner": "x"})) == "piper"


def test_gradium_stimmen_testen_und_umstellen(tmp_path, monkeypatch):
    monkeypatch.delenv("GRADIUM_API_KEY", raising=False)
    anfragen = []

    def netz(req, timeout=0):
        anfragen.append(req)
        if "/voices/" in req.full_url:
            return Antwort(json.dumps([{"uid": "abc123XYZ", "name": "Testa"}]).encode())
        if req.full_url.endswith("/speech/tts"):
            return Antwort(b"RIFFdaten")
        raise urllib.error.URLError("kein Netz")

    m, neustarts = _modelle(tmp_path, netz, "tts:\n  stimme: de_DE-thorsten-medium\n")
    s = m.stimmen()["gradium"]
    assert "GRADIUM_API_KEY" in s["hinweis"] and not any("/voices/" in r.full_url for r in anfragen)
    assert m.probe("gradium:abc123XYZ", "")[0] is None
    m._env = lambda: {"GRADIUM_API_KEY": "gsk"}
    s = m.stimmen()["gradium"]
    assert [x["titel"] for x in s["liste"]][0] == "Testa" and not s["hinweis"]
    assert m.probe("gradium:abc123XYZ", "Hallo") == (b"RIFFdaten", "")
    assert anfragen[-1].get_header("X-api-key") == "gsk"
    assert m.laden_starten("stimme", "gradium:abc123XYZ", anwenden=True) == {"ok": True}
    assert "fehler" not in _warten(m) and neustarts == [1]
    cfg = laden(tmp_path / "config.yaml")["tts"]
    assert cfg["engine"] == "gradium" and cfg["gradium_stimme"] == "abc123XYZ"
    assert "fehler" in m.laden_starten("stimme", "gradium:../x", anwenden=True)


# ---------------------------------------------------------------- ElevenLabs-Cloud

class FakeHttpEL:
    def __init__(self, status=200, inhalt=np.full(2400, 16384, dtype="<i2").tobytes(), kosten="12.5"):
        self.status, self.inhalt, self.kosten, self.anfragen = status, inhalt, kosten, []

    def post(self, url, params=None, json=None):
        self.anfragen.append((url, params, json))
        kopf = {"character-cost": self.kosten} if self.kosten else {}
        return type("R", (), {"status_code": self.status, "content": self.inhalt, "text": "quota_exceeded",
                              "headers": kopf})()


def test_elevenlabs_sprachausgabe(caplog):
    import logging

    caplog.set_level(logging.INFO)
    http = FakeHttpEL()
    e = ElevenLabs("https://api.example/", "Stimme123456", "eleven_flash_v2_5", "xi-key",
                   lambda: pytest.fail("Piper unnötig"), http=http)
    ton = e.synthetisieren("Hallo")
    assert e.rate == 24000 and len(ton) == 2400 + int(24000 * 0.12) and ton[0] == 0.5
    assert http.anfragen == [("https://api.example/v1/text-to-speech/Stimme123456", {"output_format": "pcm_24000"},
                              {"text": "Hallo", "model_id": "eleven_flash_v2_5", "language_code": "de"})]
    assert "12.5 Credits für 5 Zeichen" in caplog.text
    # Das Modell multilingual_v2 kennt language_code nicht
    http2 = FakeHttpEL()
    ElevenLabs("https://api.example", "S", "eleven_multilingual_v2", "k", FakePiper, http=http2).synthetisieren("x")
    assert http2.anfragen[0][2] == {"text": "x", "model_id": "eleven_multilingual_v2"}


def test_elevenlabs_credits_leer_spricht_piper_und_wartet():
    http = FakeHttpEL(status=401)
    e = ElevenLabs("https://api.example", "S", "eleven_flash_v2_5", "k", FakePiper, http=http)
    assert len(e.synthetisieren("eins")) == 24000          # Piper, auf die Rate der Ausgabe umgerechnet
    e.synthetisieren("zwei")
    assert len(http.anfragen) == 1                          # erst nach der Pause wieder versuchen


def test_elevenlabs_ohne_schluessel_piper(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setattr(sprechen, "Piper", lambda ordner, stimme, tempo: "piper")
    assert tts_erstellen(_mischen(STANDARD, {"tts": {"engine": "elevenlabs"}, "stimmen_ordner": "x"})) == "piper"


def test_elevenlabs_mit_schluessel_wird_gebaut(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "xi-key")
    monkeypatch.setattr(sprechen, "Piper", lambda ordner, stimme, tempo: "piper")
    t = tts_erstellen(_mischen(STANDARD, {"tts": {"engine": "elevenlabs", "elevenlabs_stimme": "AbCdEf1234"},
                                          "stimmen_ordner": "x"}))
    assert isinstance(t, ElevenLabs) and t.url == "https://api.elevenlabs.io/v1/text-to-speech/AbCdEf1234"
    assert t.http.headers["xi-api-key"] == "xi-key" and t.modell == "eleven_flash_v2_5"


def test_elevenlabs_stimmen_testen_und_umstellen(tmp_path, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    anfragen = []

    def netz(req, timeout=0):
        anfragen.append(req)
        if "/v2/voices" in req.full_url:
            return Antwort(json.dumps({"voices": [
                {"voice_id": "zzzzzzzzzz01", "name": "Zora", "labels": {"gender": "female", "accent": "german"}},
                {"voice_id": "aaaaaaaaaa02", "name": "Anton", "labels": {}},
                {"voice_id": "../kaputt", "name": "Böse"}]}).encode())
        if "/v1/text-to-speech/" in req.full_url:
            return Antwort(b"RIFFdaten")
        raise urllib.error.URLError("kein Netz")

    m, neustarts = _modelle(tmp_path, netz, "tts:\n  stimme: de_DE-thorsten-medium\n")
    s = m.stimmen()["elevenlabs"]
    assert "ELEVENLABS_API_KEY" in s["hinweis"] and not any("/v2/voices" in r.full_url for r in anfragen)
    assert m.probe("elevenlabs:aaaaaaaaaa02", "")[0] is None
    m._env = lambda: {"ELEVENLABS_API_KEY": "xi-key"}
    s = m.stimmen()["elevenlabs"]
    assert [x["titel"] for x in s["liste"]][:2] == ["Anton", "Zora (female, german)"] and not s["hinweis"]
    assert not any("kaputt" in x["id"] for x in s["liste"]) and s["modell"] == "eleven_flash_v2_5"
    assert anfragen[-1].get_header("Xi-api-key") == "xi-key"
    assert m.probe("elevenlabs:aaaaaaaaaa02", "Hallo") == (b"RIFFdaten", "")
    probe = anfragen[-1]
    assert probe.full_url.endswith("/v1/text-to-speech/aaaaaaaaaa02?output_format=wav_24000")
    assert json.loads(probe.data) == {"text": "Hallo", "model_id": "eleven_flash_v2_5", "language_code": "de"}
    assert m.laden_starten("stimme", "elevenlabs:aaaaaaaaaa02", anwenden=True) == {"ok": True}
    assert "fehler" not in _warten(m) and neustarts == [1]
    cfg = laden(tmp_path / "config.yaml")["tts"]
    assert cfg["engine"] == "elevenlabs" and cfg["elevenlabs_stimme"] == "aaaaaaaaaa02"
    assert "fehler" in m.laden_starten("stimme", "elevenlabs:../x", anwenden=True)
    assert m.stimmen()["engine"] == "elevenlabs"


def test_elevenlabs_fehler_im_test_wird_gemeldet(tmp_path):
    def netz(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 402, "Payment Required", {},
                                     io.BytesIO(b'{"detail":{"status":"paid_plan_required"}}'))

    m, neustarts = _modelle(tmp_path, netz, "tts:\n  stimme: de_DE-thorsten-medium\n")
    m._env = lambda: {"ELEVENLABS_API_KEY": "xi-key"}
    wav, fehler = m.probe("elevenlabs:aaaaaaaaaa02", "Hallo")
    assert wav is None and "402" in fehler and "paid_plan_required" in fehler
    m.laden_starten("stimme", "elevenlabs:aaaaaaaaaa02", anwenden=True)
    assert "paid_plan_required" in _warten(m)["fehler"] and not neustarts


def test_einstellungen_kacheln_untereinander_in_fester_reihenfolge():
    seite = (Path(sprechen.__file__).parent / "web" / "seite.html").read_text(encoding="utf-8")
    einstellungen = seite.split('<section id="einstellungen">')[1].split("</section>")[0]
    assert re.findall(r"<h2>(.*?)</h2>", einstellungen) == [
        "Wake Word", "Spracherkennung", "KI-Agent", "Stimme", "Musik vom NAS"]
    assert 'class="raster"' not in einstellungen     # sonst stünden sie nebeneinander
    # config.yaml und Schlüssel stehen unter System, ein Knopf speichert alle Einstellungen
    system = seite.split('<section id="system">')[1].split("</section>")[0]
    assert "<h2>config.yaml</h2>" in system and "<h2>Schlüssel (.env)</h2>" in system
    assert "<h2>Systemprompt</h2>" in system     # bearbeitbar, steht deshalb bei den Dateien (Ben, 21.12.2026)
    assert "config.yaml" not in re.findall(r"<h2>(.*?)</h2>", einstellungen)
    assert "uebernehmen" not in seite
    assert '<option value="server">Eigener Server</option>' in einstellungen and "Phonon (eigener" not in seite
    # Logs brechen nicht um, sondern scrollen seitwärts
    assert re.search(r"#logtext \{[^}]*white-space: pre;[^}]*overflow-x: auto", seite)


def test_phonon_lokales_modell_verlangt_kein_token(tmp_path, monkeypatch):
    # Regression: bei selbst abgelegtem Modell hieß jeder Fehler "Kein Zugriff, HF_TOKEN eintragen"
    monkeypatch.delenv("HF_TOKEN", raising=False)
    m, _ = _modelle(tmp_path, text="tts:\n  phonon_modell: /home/ben/modelle/phonon-de\n")
    monkeypatch.setattr(subprocess, "run",
                        lambda befehl, **k: subprocess.CompletedProcess(befehl, 1, b"", b"config.json fehlt"))
    fehler = m._phonon_subprozess("Henrik", "Hallo")[1]
    assert "config.json fehlt" in fehler and "HF_TOKEN" not in fehler


def test_phonon_meldung_nennt_beide_wege(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    m, _ = _modelle(tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda b, **k: subprocess.CompletedProcess(b, 1, b"", b"401"))
    fehler = m._phonon_subprozess("Henrik", "Hallo")[1]
    assert "HF_TOKEN" in fehler and "default-voice.safetensors" in fehler
    assert str(tmp_path / "modelle" / "phonon-de") in fehler


def test_phonon_abgelegter_ordner_wird_genommen(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    m, _ = _modelle(tmp_path)
    aufrufe = []
    monkeypatch.setattr(subprocess, "run",
                        lambda b, **k: aufrufe.append(b) or subprocess.CompletedProcess(b, 0, b"RIFF", b""))
    ordner = tmp_path / "modelle" / "phonon-de"
    ordner.mkdir(parents=True)
    (ordner / "config.json").write_text("{}")
    fehler = m._phonon_subprozess("Henrik", "Hallo")[1]
    assert "model.q8.gguf" in fehler and "config.json" not in fehler and not aufrufe   # unvollständig
    for name in PHONON_DATEIEN:
        (ordner / name).write_text("x")
    assert m._phonon_subprozess("Henrik", "Hallo")[0] == b"RIFF"
    assert str(ordner) in aufrufe[0]
    assert phonon_modell({"phonon_modell": "hf://anderes/modell"}, tmp_path) == "hf://anderes/modell"
    # Der Assistent selbst nimmt denselben Ordner
    ptts = FakePtts()
    monkeypatch.setitem(sys.modules, "ptts", ptts)
    tts_erstellen(_mischen(STANDARD, {"tts": {"engine": "phonon"}, "basis_ordner": tmp_path}))
    assert ptts.modell[0] == str(ordner)


def test_aktives_gehirn(tmp_path):
    """Die Handy-App darf nur das Modell dieses Anbieters umstellen."""
    for wert, erwartet in (("lokal", "lokal"), ("openai", "openai"), ("claude", "claude"), ("quatsch", "claude")):
        m = Modelle(tmp_path, lambda w=wert: {"text": f"gehirn: {w}\n"}, lambda t: {}, lambda: (0, ""))
        assert m.aktives_gehirn() == erwartet
