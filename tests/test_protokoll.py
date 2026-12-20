"""Ausführliches Log, Regler und gemeinsames Speichern im Webinterface."""
from __future__ import annotations

import logging
import threading
import time

import numpy as np
import pytest

from assistent import protokoll
from assistent.config import STANDARD, _mischen, laden
from assistent.sprechen import Stimme
from assistent.web import regler
from assistent.web.server import aktion_beschreiben
from assistent.web.system import System
from tests.test_ablauf import FakeLautsprecher, FakeSTT, baue
from tests.test_modelle import Antwort, _modelle
from tests.test_web import web  # noqa: F401  (Fixture)


# ---------------------------------------------------------------- Ziele und Unterschiede

def test_ziel_zeigt_rechner_port_und_ip():
    gefragt = []

    def aufloesen(host, port, proto=0):
        gefragt.append(host)
        return [(2, 1, 6, "", ("192.168.100.30", 0))]

    assert protokoll.ziel("http://192.168.100.20:8091/v1", aufloesen) == "192.168.100.20:8091"
    assert protokoll.ziel("http://sprachserver.test:8090/v1", aufloesen) == "sprachserver.test:8090 (192.168.100.30)"
    assert protokoll.ziel("https://api.beispiel.test/v1", aufloesen) == "api.beispiel.test:443 (192.168.100.30)"
    protokoll.ziel("http://sprachserver.test:9999", aufloesen)
    assert gefragt == ["sprachserver.test", "api.beispiel.test"]            # einmal nachschlagen reicht
    assert protokoll.ziel("", aufloesen) == "–"


def test_ziel_ohne_netz_wird_nicht_gemerkt():
    def kaputt(host, port, proto=0):
        raise OSError("kein Netz")

    assert protokoll.ziel("http://offline.test:1/v1", kaputt) == "offline.test:1 (nicht auflösbar)"
    ok = lambda host, port, proto=0: [(2, 1, 6, "", ("10.0.0.9", 0))]   # noqa: E731
    assert protokoll.ziel("http://offline.test:1/v1", ok) == "offline.test:1 (10.0.0.9)"


def test_unterschiede():
    alt = {"tts": {"engine": "piper", "tempo": 1.0}, "gehirn": "claude", "alt": 1}
    neu = {"tts": {"engine": "server", "tempo": 1.0, "server_url": "http://vm:8091/v1"}, "gehirn": "lokal"}
    assert protokoll.unterschiede(alt, neu) == [
        "alt: 1 → (entfernt)", "gehirn: claude → lokal", "tts.engine: piper → server",
        "tts.server_url: (neu) http://vm:8091/v1"]
    assert protokoll.unterschiede(neu, neu) == []


# ---------------------------------------------------------------- Log im Webinterface

def test_aktionen_ohne_geheimnisse():
    assert aktion_beschreiben("/api/env", {"name": "HF_TOKEN", "wert": "hf_geheim"}) == "Schlüssel HF_TOKEN setzen"
    assert "geheim" not in aktion_beschreiben("/api/wlan", {"ssid": "Zuhause", "passwort": "geheim"})
    assert "geheim" not in aktion_beschreiben("/api/neu", {"passwort": "geheim", "a": 1})
    assert aktion_beschreiben("/api/modelle", {"art": "stimme", "aktion": "laden", "id": "server:Nele",
                                               "url": "http://vm:8091/v1", "neustart": False}) \
        == "stimme laden: server:Nele, http://vm:8091/v1, (Neustart später)"


def test_webinterface_loggt_ip_aktion_und_aenderungen(web, caplog):  # noqa: F811
    c, app, _, tmp = web
    c.anmelden()
    caplog.set_level(logging.INFO)
    c("/api/config", {"text": "assistent:\n  name: Jarvis\naudio:\n  lautstaerke: 40\n"})
    text = caplog.text
    assert "Web 127.0.0.1: config.yaml speichern" in text
    assert "assistent.name: Alexa → Jarvis" in text and "audio.lautstaerke: (neu) 40" in text
    caplog.clear()
    c("/api/env", {"name": "HF_TOKEN", "wert": "hf_sehrgeheim"})
    assert "Schlüssel HF_TOKEN setzen" in caplog.text and "hf_sehrgeheim" not in caplog.text
    caplog.clear()
    c("/api/regler", {"werte": {"audio.lautstaerke": 500}})
    assert "Regler speichern" in caplog.text and "→ Fehler: Lautstärke: erlaubt sind 0 bis 100" in caplog.text


def test_logs_zeigen_auch_das_webinterface():
    befehle = []
    s = System(".", run=lambda b, t=0: (befehle.append(b), (0, ""))[1])
    s._journal_sudo = False
    s.logs(10)
    assert befehle[-1][:5] == ["journalctl", "-u", "assistent", "-u", "assistent-web"]


# ---------------------------------------------------------------- Ablauf: Engine und Zeiten im Log

def test_zeiten_bis_zum_ersten_ton(caplog):
    caplog.set_level(logging.INFO)

    class TTS:
        rate = 22050
        beschreibung = "Eigener Server → vm:8091 (192.168.100.30), Stimme Nele"

        def synthetisieren(self, text):
            time.sleep(0.05)
            return np.zeros(2205, dtype=np.float32)

    s = Stimme(TTS(), FakeLautsprecher())
    start = time.monotonic()
    s.messung_starten({"start": start, "stille_s": 0.8, "stt_ende": start + 0.4, "erstes_wort": start + 1.0,
                       "erster_satz": start + 1.2})
    s.sagen("Hallo Welt, das ist ein Test.")
    for _ in range(100):
        if "Zeiten:" in caplog.text:
            break
        time.sleep(0.02)
    text = caplog.text
    assert "Sprachausgabe Eigener Server → vm:8091 (192.168.100.30), Stimme Nele:" in text
    assert "Spracherkennung 0.4s" in text and "Gehirn bis zum ersten Wort 0.6s" in text
    assert "bis der erste Satz komplett war 0.2s" in text and "0.8s Stille abgewartet" in text
    s.sagen("Zweiter Satz.")
    time.sleep(0.2)
    assert caplog.text.count("Zeiten:") == 1          # nur der erste Ton eines Durchgangs


def test_durchgang_setzt_die_zeitpunkte():
    a = baue([], [], [])
    gesehen = {}
    a.stimme.messung_starten = lambda m: gesehen.setdefault("m", m)
    a.stt = FakeSTT(["wie spät ist es"])
    a._ton = lambda *x: None
    a._durchgang(np.zeros(20000, dtype=np.int16), threading.Event())
    m = gesehen["m"]
    assert m["start"] <= m["stt_ende"] <= m["erstes_wort"] <= m["erster_satz"]
    assert m["stille_s"] == STANDARD["aufnahme"]["stille_ende_ms"] / 1000


def test_einstellungen_beim_start_im_log(caplog):
    caplog.set_level(logging.INFO)
    a = baue([], [], [])
    a.stt = type("S", (), {"beschreibung": "Eigener Server → vm:8090 (192.168.100.30), Modell whisper-1"})()
    a.gehirn = type("G", (), {"beschreibung": "Eigener Server → basalt:8080 (192.168.100.100), Modell Qwen"})()
    a.tts = type("T", (), {"beschreibung": "Piper auf dem Pi, Stimme de_DE-thorsten-medium"})()
    a._einstellungen_loggen()
    for teil in ("Einstellung Spracherkennung: Eigener Server → vm:8090", "Einstellung Gehirn: Eigener Server → basalt",
                 "Einstellung Sprachausgabe: Piper auf dem Pi", "Einstellung Wake Word:", "Ende nach 600 ms Stille"):
        assert teil in caplog.text


# ---------------------------------------------------------------- Regler

def test_jeder_regler_gehoert_zu_einer_echten_einstellung():
    for schluessel, r in regler.ALLE.items():
        abschnitt, name = schluessel.split(".")
        assert name in STANDARD[abschnitt], schluessel
        standard = STANDARD[abschnitt][name]
        wert, fehler = regler.pruefen(schluessel, standard)
        assert not fehler, f"Standardwert von {schluessel} liegt nicht im Bereich: {fehler}"
        if r["art"] == "zahl":   # sonst springt der Regler beim Laden und meldet eine Änderung, die keiner gemacht hat
            schritte = (float(standard) - r["min"]) / r["schritt"]
            assert abs(schritte - round(schritte)) < 1e-6, f"Standardwert von {schluessel} liegt nicht auf dem Raster"
        assert r["text"] and r["titel"]


def test_regler_pruefen():
    assert regler.pruefen("audio.lautstaerke", 55.0) == (55, "")
    assert regler.pruefen("audio.mikro_verstaerkung", "1.25") == (1.25, "")
    assert regler.pruefen("audio.lautstaerke", 101)[1]
    assert regler.pruefen("audio.lautstaerke", float("nan"))[1]
    assert regler.pruefen("audio.halbduplex", "ja")[1]
    assert regler.pruefen("aufnahme.nachfrage_modus", "frage") == ("frage", "")
    assert regler.pruefen("aufnahme.nachfrage_modus", "egal")[1]
    assert regler.pruefen("audio.eingang", "hw:1")[1]          # kein Regler: nicht über diesen Weg


@pytest.mark.parametrize("anbieter", ["searxng, duckduckgo", "duckduckgo,searxng", "duckduckgo"])
def test_auswahl_zeigt_den_wert_aus_der_config(anbieter):
    """Stand eine Kette in config.yaml, zeigte das Feld „DuckDuckGo“ – und „Speichern“ hätte sie damit überschrieben."""
    cfg = {"websuche": {"anbieter": anbieter}}
    r = next(r for g in regler.uebersicht(cfg)["gruppen"] for r in g["regler"] if r["schluessel"] == "websuche.anbieter")
    werte = [o[0] for o in r["optionen"]]
    assert r["wert"] == anbieter and werte.count(anbieter) == 1
    assert len(regler.ALLE["websuche.anbieter"]["optionen"]) == 4          # die Vorlage selbst bleibt unverändert


def test_regler_speichern_behaelt_kommentare_und_startet_nicht_neu(tmp_path):
    text = "audio:\n  lautstaerke: 70   # Start\n  halbduplex: false\n"
    m, neustarts = _modelle(tmp_path, text=text)
    werte = {r["schluessel"]: r["wert"] for g in m.regler()["gruppen"] for r in g["regler"]}
    assert werte["audio.lautstaerke"] == 70 and werte["aufnahme.stille_ende_ms"] == 600
    e = m.regler_speichern({"audio.lautstaerke": 45, "audio.halbduplex": True, "aufnahme.nachfrage_modus": "frage",
                            "aufnahme.stille_ende_ms": 600})
    assert e["ok"] and not neustarts
    neu = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert "lautstaerke: 45   # Start" in neu
    cfg = laden(tmp_path / "config.yaml")
    assert cfg["audio"]["halbduplex"] is True and cfg["aufnahme"]["nachfrage_modus"] == "frage"
    assert cfg["aufnahme"]["stille_ende_ms"] == 600
    assert "fehler" in m.regler_speichern({"audio.lautstaerke": 500})
    assert "fehler" in m.regler_speichern({})


def test_searxng_adresse_als_textfeld(tmp_path):
    assert regler.pruefen("websuche.searxng_url", " http://192.168.1.10:8888/ ") == ("http://192.168.1.10:8888/", "")
    assert regler.pruefen("websuche.searxng_url", "") == ("", "")                      # leer = SearXNG aus
    for falsch in ["searx.local", "http://a b", 'http://a"b', "file:///etc", 5, "http://" + "a" * 300]:
        assert regler.pruefen("websuche.searxng_url", falsch)[1], falsch
    m, neustarts = _modelle(tmp_path, text="websuche:\n  anbieter: duckduckgo\n")
    r = next(r for g in m.regler()["gruppen"] for r in g["regler"] if r["schluessel"] == "websuche.searxng_url")
    assert r["art"] == "adresse" and r["wert"] == ""
    assert m.regler_speichern({"websuche.searxng_url": "http://searx.test:8888"})["ok"] and not neustarts
    assert laden(tmp_path / "config.yaml")["websuche"]["searxng_url"] == "http://searx.test:8888"


def test_stromverbrauch_sensor_als_textfeld(tmp_path):
    """Der Sensor für die Kachel „Stromverbrauch“ wird im Webinterface eingestellt (früher in der App)."""
    assert regler.pruefen("strom.zaehler_sensor", " Sensor.Zahler_411_KPL_Leistung ") == ("sensor.zahler_411_kpl_leistung", "")
    assert regler.pruefen("strom.zaehler_sensor", "") == ("", "")                        # leer = nicht eingerichtet
    for falsch in ["light.wohnzimmer", "sensor.", "sensor.a b", "sensor.x/../../api", 5, "sensor." + "a" * 200]:
        assert regler.pruefen("strom.zaehler_sensor", falsch)[1], falsch
    m, neustarts = _modelle(tmp_path, text="strom:\n  modus: schwelle   # wie der Alexa-Skill\n")
    r = next(r for g in m.regler()["gruppen"] for r in g["regler"] if r["schluessel"] == "strom.zaehler_sensor")
    assert r["art"] == "sensor" and r["wert"] == ""
    assert m.regler_speichern({"strom.zaehler_sensor": "sensor.zaehler"})["ok"] and not neustarts
    neu = laden(tmp_path / "config.yaml")["strom"]
    assert neu["zaehler_sensor"] == "sensor.zaehler" and neu["modus"] == "schwelle"


def test_regler_speichern_prueft_nach(tmp_path):
    """Steht nach dem Speichern etwas anderes in config.yaml, wird das gemeldet statt „gespeichert“."""
    m, _ = _modelle(tmp_path, text="audio:\n  lautstaerke: 70\n")
    m._config_speichern = lambda text: {"ok": True}           # schreibt nichts
    e = m.regler_speichern({"audio.lautstaerke": 45})
    assert "Nachlesen" in e["fehler"] and "audio.lautstaerke" in e["fehler"]


# ---------------------------------------------------------------- Gemeinsam speichern: ohne Neustart je Teil

def test_uebernehmen_ohne_neustart(tmp_path):
    m, neustarts = _modelle(tmp_path, lambda req, timeout=0: Antwort(b'{"text": "ok"}'), "stt:\n  anbieter: groq\n")
    e = m.spracherkennung_anwenden("server", "http://vm:8090/v1", neustart=False)
    assert e["ok"] and "gespeichert" in e["hinweis"] and not neustarts
    assert laden(tmp_path / "config.yaml")["stt"]["anbieter"] == "server"
    m.spracherkennung_anwenden("server", "http://vm:8091/v1")            # einzeln wie bisher: mit Neustart
    assert neustarts == [1]


def test_wake_word_nach_download_ohne_neustart(tmp_path):
    from tests.test_modelle import FakeNetz, _warten

    m, neustarts = _modelle(tmp_path, FakeNetz())
    assert m.laden_starten("wakeword", "alexa", anwenden=True, schwelle=0.7, neustart=False) == {"ok": True}
    f = _warten(m)
    assert "fehler" not in f and not neustarts
    assert laden(tmp_path / "config.yaml")["wakeword"]["modell"] == "alexa"


@pytest.mark.parametrize("pfad", ["/api/regler"])
def test_regler_schnittstelle(web, pfad):  # noqa: F811
    c, app, _, tmp = web
    assert c(pfad)[0] == 401
    c.anmelden()
    code, j = c(pfad)
    assert code == 200 and any(r["schluessel"] == "audio.lautstaerke" for g in j["gruppen"] for r in g["regler"])
    code, j = c(pfad, {"werte": {"audio.lautstaerke": 35}})
    assert code == 200 and _mischen(STANDARD, {})["audio"]["lautstaerke"] == 70
    assert "lautstaerke: 35" in (tmp / "config.yaml").read_text(encoding="utf-8")


def test_log_zeit_steht_nicht_doppelt():
    """Journal-Zeitstempel + eigene Uhrzeit des Assistenten waren doppelt; fremde Zeilen behalten ihren Stempel."""
    from assistent.web.system import zeit_entdoppeln
    assert zeit_entdoppeln(
        "2026-12-19T12:31:19+01:00 claude python[6814]: 12:31:19 INFO    assistent: Jarvis ist bereit."
    ) == "claude python[6814]: 12:31:19 INFO    assistent: Jarvis ist bereit."
    fremd = "2026-12-19T12:31:19+01:00 claude systemd[1]: Started assistent.service."
    assert zeit_entdoppeln(fremd) == fremd
    s = System(".", run=lambda b, t=0: (0, "2026-12-19T12:31:19+01:00 claude python[1]: 12:31:19 INFO x: y\n"))
    s._journal_sudo = False
    assert s.logs(10) == "claude python[1]: 12:31:19 INFO x: y\n"


def test_sudo_rauschen_fliegt_aus_den_logs():
    """Seit auch assistent-web im Log steht, kam alle 15 s `sudo … nmcli` vom WLAN-Wächter dazu."""
    roh = "\n".join([
        "2026-12-14T14:23:10+01:00 claude python[1]: 14:23:10 INFO    assistent: Jarvis ist bereit.",
        "2026-12-14T14:23:20+01:00 claude sudo[28091]:      ben : PWD=/home/ben ; USER=root ; COMMAND=/usr/bin/nmcli -t",
        "2026-12-14T14:23:20+01:00 claude sudo[28091]: pam_unix(sudo:session): session opened for user root(uid=0)",
        "2026-12-14T14:23:20+01:00 claude sudo[28091]: pam_unix(sudo:session): session closed for user root",
        "2026-12-14T14:23:29+01:00 claude python[1]: 14:23:29 INFO    assistent.hoeren: Wake Word erkannt (Score 0.99)",
    ])
    s = System(".", run=lambda b, t=0: (0, roh))
    s._journal_sudo = False
    zeilen = s.logs(10).splitlines()
    assert len(zeilen) == 2 and "bereit" in zeilen[0] and "Wake Word" in zeilen[1]
