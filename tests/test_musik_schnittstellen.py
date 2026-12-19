"""Musik: Werkzeuge, Systemprompt, Steuer-Schnittstelle, Webinterface (Einhängen) und App-Routen."""
from __future__ import annotations

import json
import random
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from assistent import steuerung  # noqa: E402
from assistent.bibliothek import Bibliothek  # noqa: E402
from assistent.config import STANDARD, _mischen  # noqa: E402
from assistent.musik import Musik  # noqa: E402
from assistent.web.musikquelle import Musikquelle, _fehler_erklaeren, freigabe_normalisieren, pruefen  # noqa: E402
from assistent.web.server import App, handler_fuer, musik_befehl, passwort_hash  # noqa: E402
from assistent.werkzeuge import Werkzeuge, ha_erledigt  # noqa: E402
from test_musik import SAMMLUNG, MpvAttrappe, _anlegen, _tags_aus  # noqa: E402
from test_web import Client, FakeBt, FakeSystem  # noqa: E402


def _cfg(tmp_path, **musik):
    c = _mischen(STANDARD, {"musik": musik})
    c["daten_ordner"] = tmp_path / "daten"
    return c


def _werkzeuge_mit_musik(tmp_path, **musik):
    ordner = tmp_path / "musik"
    _anlegen(ordner)
    cfg = _cfg(tmp_path, ordner=str(ordner), **musik)
    w = Werkzeuge(cfg, ansage=lambda t: None)
    bib = Bibliothek(ordner, tmp_path / "daten" / "musik.db", tags_lesen=_tags_aus(SAMMLUNG))
    bib.einlesen()
    w._musik = Musik(cfg, bibliothek=bib, mpv=MpvAttrappe(), zufall=random.Random(1), beobachten=False)
    return w


# ---------------------------------------------------------------- Konfiguration

def test_leerer_abschnitt_behaelt_standardwerte(tmp_path):
    """„musik:“ mit lauter auskommentierten Zeilen ist in YAML None – das löschte früher alle Standardwerte."""
    from assistent.config import laden

    (tmp_path / "c.yaml").write_text("musik:\n  # freigabe: //nas/Musik\nleds:\n", encoding="utf-8")
    c = laden(tmp_path / "c.yaml")
    assert c["musik"]["ordner"] == "/mnt/musik" and c["leds"]["helligkeit"] == STANDARD["leds"]["helligkeit"]
    assert _mischen({"gehirn": "claude"}, {"gehirn": None})["gehirn"] is None   # einfache Werte bleiben, wie sie sind


def test_beispielkonfiguration_hat_musik(tmp_path):
    from assistent.config import BASIS, laden

    c = laden(BASIS / "config.example.yaml")
    assert c["musik"]["aktiv"] is True and c["musik"]["freigabe"] == ""


# ---------------------------------------------------------------- Werkzeuge und Gehirn

def _namen(w):
    return [d["name"] for d in w.definitionen()]


def test_ohne_musik_keine_werkzeuge(tmp_path):
    w = Werkzeuge(_cfg(tmp_path), ansage=lambda t: None)
    assert "musik_abspielen" not in _namen(w) and not w.musik_moeglich()
    assert "musik_steuern" not in json.dumps(w.definitionen())   # auch nicht als planbares Werkzeug


def test_freigabe_eingetragen_bringt_werkzeuge(tmp_path):
    w = Werkzeuge(_cfg(tmp_path, freigabe="//nas/Musik"), ansage=lambda t: None)
    assert {"musik_abspielen", "musik_steuern"} <= set(_namen(w))
    w2 = Werkzeuge(_cfg(tmp_path, freigabe="//nas/Musik", aktiv=False), ansage=lambda t: None)
    assert "musik_abspielen" not in _namen(w2)


def test_eingelesene_sammlung_reicht(tmp_path):
    (tmp_path / "daten").mkdir()
    (tmp_path / "daten" / "musik.db").write_bytes(b"")
    assert Werkzeuge(_cfg(tmp_path), ansage=lambda t: None).musik_moeglich()


def test_werkzeuge_spielen_und_steuern(tmp_path):
    w = _werkzeuge_mit_musik(tmp_path)
    assert w.ausfuehren("musik_abspielen", {"suche": "Planet Punk", "art": "album"}).startswith("Spiele das Album")
    assert w.aktion_ausgefuehrt
    assert w.ausfuehren("musik_steuern", {"aktion": "naechstes"}).startswith("Nächster Titel: Schunder-Song")
    assert w.ausfuehren("musik_steuern", {"aktion": "lauter", "wert": 5}) == "Musik auf 65 Prozent."
    assert "Musik läuft: Schunder-Song von Die Ärzte" in w.kontext()


def test_musik_planen_sleeptimer(tmp_path):
    """„Mach die Musik in 30 Minuten aus“"""
    w = _werkzeuge_mit_musik(tmp_path)
    w.ausfuehren("musik_abspielen", {"suche": "Queen"})
    e = w.ausfuehren("aktion_planen", {"name": "Musik aus", "sekunden": 1800,
                                       "aktionen": [{"werkzeug": "musik_steuern", "eingabe": {"aktion": "stopp"}}]})
    assert e.startswith("Geplant")
    w._timer_abgelaufen("Musik aus")
    assert not w._musik.mpv.an


def test_steuern_reicht_als_ton_info_nicht():
    assert ha_erledigt("musik_steuern", "Nächster Titel: Bohemian Rhapsody von Queen.")
    assert ha_erledigt("musik_steuern", "Musik auf 50 Prozent.")
    assert not ha_erledigt("musik_steuern", "Gerade läuft: Bohemian Rhapsody von Queen.")
    assert not ha_erledigt("musik_steuern", "Es läuft gerade keine Musik.")


def test_systemprompt_nennt_musik(tmp_path):
    from assistent.gehirn import MUSIK_HINWEIS, GehirnLokal, werkzeuge_fuer

    cfg = _cfg(tmp_path, freigabe="//nas/Musik")
    cfg["lokal"]["url"] = "http://127.0.0.1:9/v1"
    g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    fest, _ = g._system_texte()
    assert MUSIK_HINWEIS in fest
    alle = Werkzeuge(cfg, ansage=lambda t: None).definitionen()
    assert {"musik_abspielen", "musik_steuern"} <= {d["name"] for d in werkzeuge_fuer("Spiel was von Queen", alle, set())}
    assert "musik_steuern" in {d["name"] for d in werkzeuge_fuer("Mach lauter", alle, set())}


def test_hauptprogramm_haelt_musik_beim_gespraech_an(tmp_path):
    from assistent.__main__ import Assistent

    a = Assistent.__new__(Assistent)
    a.werkzeuge = _werkzeuge_mit_musik(tmp_path)
    a.werkzeuge.musik.abspielen("Queen")
    a._musik_gespraech(True)
    assert a.werkzeuge.musik.mpv.pause
    a._musik_gespraech(False)
    assert not a.werkzeuge.musik.mpv.pause
    b = Assistent.__new__(Assistent)
    b.werkzeuge = Werkzeuge(_cfg(tmp_path), ansage=lambda t: None)
    b._musik_gespraech(True)          # ohne Musik: nichts anlegen, kein Fehler
    assert b.werkzeuge._musik is None


# ---------------------------------------------------------------- Steuer-Schnittstelle

class A:
    zustand = "bereit"


@pytest.fixture
def steuer(tmp_path):
    a = A()
    a.werkzeuge = _werkzeuge_mit_musik(tmp_path, freigabe="//nas/Musik")
    s = steuerung.steuerung_starten(a, 0)
    url = f"http://127.0.0.1:{s.server_port}"
    yield url, a
    s.shutdown()


def _hole(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read())


def _schicke(url, daten):
    req = urllib.request.Request(url, data=json.dumps(daten).encode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_steuerung_zustand_und_suche(steuer):
    url, a = steuer
    z = _hole(url + "/musik")
    assert z["eingerichtet"] and z["zustand"] == "aus" and z["bibliothek"]["titel"] == 9
    s = _hole(url + "/musik/suche?q=queen")
    assert s["kuenstler"][0]["name"] == "Queen" and len(s["titel"]) == 3


def test_steuerung_spielen_wie_in_der_app(steuer):
    url, a = steuer
    code, e = _schicke(url + "/musik", {"album": "Greatest Hits", "kuenstler": "Queen"})
    assert code == 200 and e["zustand"] == "spielt" and e["name"] == "Greatest Hits von Queen"
    code, e = _schicke(url + "/musik", {"aktion": "pause"})
    assert e["text"] == "Musik pausiert." and e["zustand"] == "pause"
    pfade = [t["pfad"] for t in _hole(url + "/musik/suche?q=bestie")["titel"]]
    code, e = _schicke(url + "/musik", {"pfade": pfade + ["../../etc/passwd"], "start": 1, "name": "Bestie"})
    assert code == 200 and e["anzahl"] == 3 and e["titel"]["titel"] == "Schrei nach Liebe"
    code, e = _schicke(url + "/musik", {"pfade": ["../../etc/passwd"]})
    assert code == 404
    code, e = _schicke(url + "/musik", {"suche": "", "art": "alles"})
    assert e["text"].startswith("Spiele Zufallsmusik") and e["anzahl"] == 9
    code, e = _schicke(url + "/musik", {"liste": "gibtsnicht"})
    assert code == 404
    code, e = _schicke(url + "/musik", {"aktion": "lautstaerke", "wert": "laut"})
    assert code == 400


def test_steuerung_ohne_musik(tmp_path):
    a = A()
    a.werkzeuge = Werkzeuge(_cfg(tmp_path), ansage=lambda t: None)
    assert steuerung.musik_lesen(a, "/musik", {}) == (200, {"eingerichtet": False, "zustand": "aus"})
    assert steuerung.musik_aendern(a, {"aktion": "pause"})[0] == 400
    assert a.werkzeuge._musik is None


# ---------------------------------------------------------------- Webinterface: Freigabe einhängen

def test_freigabe_normalisieren_und_pruefen():
    assert freigabe_normalisieren(r"\\192.168.100.250\public\Musik\ ") == "//192.168.100.250/public/Musik"
    assert freigabe_normalisieren("smb://nas/Musik/") == "//nas/Musik"
    assert pruefen("//192.168.100.250/public/Musik", "ben", "") is None
    assert pruefen("//nas/Musik/Meine Lieder", "", "vers=1.0") is None
    assert pruefen("//nas", "", "") and pruefen("//nas/a;rm -rf", "", "")
    assert pruefen("//nas/x", "ben; ls", "") and pruefen("//nas/x", "", "ro,exec;x")


def test_fehler_in_worten():
    assert "Passwort falsch" in _fehler_erklaeren("mount error(13): Permission denied")
    assert "nicht erreichbar" in _fehler_erklaeren("mount error(112): Host is down")
    assert "vers=1.0" in _fehler_erklaeren("mount error(95): Operation not supported")


class EingabeRun:
    def __init__(self, rc=0, aus="OK: eingehängt (12 Einträge oben)"):
        self.rc, self.aus, self.aufrufe = rc, aus, []

    def __call__(self, befehl, eingabe, timeout=60):
        self.aufrufe.append((befehl, eingabe))
        return self.rc, self.aus


@pytest.fixture
def web(tmp_path):
    (tmp_path / "daten").mkdir()
    (tmp_path / "daten" / "web_passwort").write_text(passwort_hash("geheim123"))
    (tmp_path / "config.yaml").write_text("assistent:\n  name: Alexa\n", encoding="utf-8")
    a = A()
    a.werkzeuge = _werkzeuge_mit_musik(tmp_path, freigabe="//nas/Musik")
    st = steuerung.steuerung_starten(a, 0)
    helfer = tmp_path / "helfer"
    helfer.write_text("#!/bin/sh")
    eingabe = EingabeRun()
    run = FakeSystem()
    quelle = Musikquelle(run, eingabe_run=eingabe, helfer=str(helfer), mpv_da=lambda: True)
    cfg = _mischen(STANDARD, {"steuerung": {"port": st.server_port}})
    app = App(cfg, basis=tmp_path, run=run, bt=FakeBt(), musikquelle=quelle)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_fuer(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    c = Client(f"http://127.0.0.1:{server.server_port}")
    c.anmelden()
    yield c, app, eingabe, a, tmp_path
    server.shutdown()
    st.shutdown()


def test_web_verbinden_schreibt_config_und_liest_ein(web, caplog):
    c, app, eingabe, a, basis = web
    code, e = c("/api/musik", {"aktion": "verbinden", "freigabe": r"\\192.168.100.250\public\Musik",
                               "benutzer": "ben", "passwort": "Sehr$geheim 1"})
    assert code == 200 and e["ok"], e
    befehl, stdin = eingabe.aufrufe[0]
    assert befehl[:4] == ["sudo", "-n", str(basis / "helfer"), "einhaengen"]
    assert befehl[4:] == ["//192.168.100.250/public/Musik", "ben", ""]
    assert stdin == "Sehr$geheim 1\n"                       # nur über stdin, nie auf der Befehlszeile
    text = (basis / "config.yaml").read_text(encoding="utf-8")
    assert 'freigabe: "//192.168.100.250/public/Musik"' in text and 'benutzer: "ben"' in text
    assert "geheim" not in text and "geheim" not in caplog.text
    assert app.cfg["musik"]["freigabe"] == "//192.168.100.250/public/Musik"


def test_web_verbinden_fehler_wird_erklaert(web):
    c, app, eingabe, a, basis = web
    eingabe.rc, eingabe.aus = 1, "FEHLER: Freigabe nicht erreichbar\nmount error(13): Permission denied"
    code, e = c("/api/musik", {"aktion": "verbinden", "freigabe": "//nas/Musik", "benutzer": "ben", "passwort": "x"})
    assert code == 400 and "Passwort falsch" in e["fehler"]
    assert "freigabe" not in (basis / "config.yaml").read_text(encoding="utf-8")   # nichts gespeichert
    code, e = c("/api/musik", {"aktion": "verbinden", "freigabe": "//nas/x;reboot"})
    assert code == 400 and len(eingabe.aufrufe) == 1


def test_web_einstellungen_und_probe(web):
    c, app, eingabe, a, basis = web
    code, e = c("/api/musik")
    assert code == 200 and e["helfer"] and e["mpv"] and e["musik"]["bibliothek"]["titel"] == 9
    assert "passwort" not in json.dumps(e).lower()
    code, e = c("/api/musik", {"suche": "Queen"})
    assert code == 200 and e["text"].startswith("Spiele Musik von Queen")


def test_web_ohne_helfer(tmp_path):
    q = Musikquelle(FakeSystem(), helfer=str(tmp_path / "fehlt"), mpv_da=lambda: False)
    assert "musik_einrichten.sh" in q.einhaengen("//nas/Musik", "", "")["fehler"]
    assert q.eingerichtet() == {"helfer": False, "mpv": False}


def test_musik_befehl_filtert():
    d = musik_befehl({"aktion": "pause", "wert": 5, "start": True, "pfade": ["a.mp3", 3, "b.mp3"],
                      "boese": "x", "suche": "q" * 999, "mischen": "ja"})
    assert d == {"aktion": "pause", "wert": 5, "pfade": ["a.mp3", "b.mp3"], "suche": "q" * 200}


# ---------------------------------------------------------------- Handy-App

def test_app_routen(web):
    from test_app_api import anfrage, koppeln

    c, app, eingabe, a, basis = web
    token = koppeln(c.basis, c)
    assert anfrage(c.basis, "/api/app/musik")[0] == 401
    code, z = anfrage(c.basis, "/api/app/musik", token=token)
    assert code == 200 and z["eingerichtet"] and z["zustand"] == "aus"
    code, s = anfrage(c.basis, "/api/app/musik/suche?q=die%20%C3%A4rzte", token=token)
    assert code == 200 and s["kuenstler"][0]["name"] == "Die Ärzte"
    code, e = anfrage(c.basis, "/api/app/musik", {"kuenstler": "Die Ärzte"}, token=token)
    assert code == 200 and e["zustand"] == "spielt" and e["anzahl"] == 5
    code, e = anfrage(c.basis, "/api/app/musik", {"aktion": "naechstes"}, token=token)
    assert code == 200 and e["text"].startswith("Nächster Titel") and e["position"] == 1


def test_hauptprogramm_stoppwort_haelt_musik_an(tmp_path):
    """„Alexa, Stopp“ hält die Musik an; „Alexa, nichts“ / „danke“ lassen sie nach dem Gespräch weiterlaufen."""
    from assistent.__main__ import STOPPWOERTER, Assistent

    a = Assistent.__new__(Assistent)
    a.werkzeuge = _werkzeuge_mit_musik(tmp_path)
    m = a.werkzeuge.musik
    for text, haelt_an in (("Stopp", True), ("Stopp, stopp!", True), ("Hör auf.", True), ("Ruhe bitte", True),
                           ("nichts", False), ("Danke", False), ("vergiss es", False)):
        assert STOPPWOERTER.match(text), text
        m.abspielen("Queen")
        a._musik_gespraech(True)
        assert a._stoppwort_musik(text) is haelt_an, text
        a._musik_gespraech(False)
        assert m.mpv.pause is haelt_an, text


def test_systemprompt_musik_nicht_an_home_assistant(tmp_path):
    from assistent.gehirn import MUSIK_HINWEIS

    assert '"musik_steuern", nie "smarthome_befehl"' in MUSIK_HINWEIS and "einzelnes \"Stopp\"" in MUSIK_HINWEIS


# ---------------------------------------------------------------- Fälle aus dem Log vom 19.12.2026

class LautsprecherAttrappe:
    lautstaerke = 70


def test_lautstaerke_bei_laufender_musik_gilt_der_musik(tmp_path):
    """Log: „stell die Lautstärke auf 50%“ → lautstaerke_setzen änderte nur die Stimme, die Musik blieb bei 100 %."""
    w = _werkzeuge_mit_musik(tmp_path)
    w.lautsprecher = LautsprecherAttrappe()
    w.ausfuehren("musik_abspielen", {"suche": "Queen"})
    assert w.ausfuehren("lautstaerke_setzen", {"prozent": 50}) == "Musik auf 50 Prozent."
    assert w._musik.lautstaerke == 50 and w.lautsprecher.lautstaerke == 70
    # Log 15:40: lautstaerke_setzen({"fuer":"stimme","prozent":10}) bei laufender Musik → „Deine Stimmlautstärke ist
    # jetzt 10 Prozent“. Eine Wahl „fuer“ gibt es nicht mehr; was die KI trotzdem schickt, ändert nichts.
    assert "fuer" not in json.dumps([d for d in w.definitionen() if d["name"] == "lautstaerke_setzen"])
    assert w.ausfuehren("lautstaerke_setzen", {"prozent": 10, "fuer": "stimme"}) == "Musik auf 10 Prozent."
    assert w.lautsprecher.lautstaerke == 70
    # auch pausierte Musik zählt
    w.ausfuehren("musik_steuern", {"aktion": "pause"})
    assert w.ausfuehren("lautstaerke_setzen", {"prozent": 30}) == "Musik auf 30 Prozent."
    # ohne Musik wie früher die Sprachausgabe
    w.ausfuehren("musik_steuern", {"aktion": "stopp"})
    assert w.ausfuehren("lautstaerke_setzen", {"prozent": 40}) == "Lautstärke jetzt 40 Prozent."
    assert w.lautsprecher.lautstaerke == 40 and "Lautstärke: 40 Prozent." in w.kontext()


def test_lautstaerke_ohne_musik_einrichtung(tmp_path):
    w = Werkzeuge(_cfg(tmp_path), ansage=lambda t: None, lautsprecher=LautsprecherAttrappe())
    assert w.ausfuehren("lautstaerke_setzen", {"prozent": 20, "fuer": "musik"}) == "Lautstärke jetzt 20 Prozent."
    assert w._musik is None


def test_suche_auto_heisst_zufall(tmp_path):
    """Log: „starte Musik“ → musik_abspielen(suche="auto", art="auto") spielte den Ordner „Auto“."""
    w = _werkzeuge_mit_musik(tmp_path)
    assert w.ausfuehren("musik_abspielen", {"suche": "auto", "art": "auto"}).startswith("Spiele Zufallsmusik")
    assert w.ausfuehren("musik_abspielen", {"suche": "alles", "art": "alles"}).startswith("Spiele Zufallsmusik")
    assert w.ausfuehren("musik_abspielen", {"suche": "Queen", "art": "auto"}).startswith("Spiele Musik von Queen")


def test_systemprompt_spiel_musik_ohne_rueckfrage():
    """Log 15:39: „Spiel Musik“ → „Was soll ich dir denn spielen?“ statt Zufallsmusik."""
    from assistent.gehirn import MUSIK_HINWEIS

    assert '"Spiel Musik"' in MUSIK_HINWEIS and 'art "alles"' in MUSIK_HINWEIS and "nicht nachfragen" in MUSIK_HINWEIS


# ---------------------------------------------------------------- Kleine Modelle (Nemotron E4B, Log 15:58)

def _json_antwort(obj) -> bytes:
    """Antwort des Servers auf die Werkzeugwahl (ohne Stream, nur JSON im Text)."""
    return json.dumps({"choices": [{"message": {"role": "assistant",
                                                "content": json.dumps(obj, ensure_ascii=False)}}]}).encode()


def _kleines_gehirn(tmp_path, antworten):
    from assistent.gehirn import GehirnLokal
    from test_lokal import Attrappe

    api = Attrappe(antworten)
    w = _werkzeuge_mit_musik(tmp_path)
    w.cfg["gehirn"] = "lokal"
    w.cfg["lokal"].update(url=api.url, modell="unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF")
    w.cfg["websuche"]["anbieter"] = "aus"
    g = GehirnLokal(w.cfg, w)
    g.app = True
    return g, api, w


def test_kleines_modell_kennt_musik_im_kompaktmodus(tmp_path):
    g, api, w = _kleines_gehirn(tmp_path, [])
    assert g.kompakt()
    fest, _ = g._system_texte()
    assert "musik_abspielen" in fest and "nicht nachfragen" in fest


def test_kleines_modell_behauptet_abspielen_notweg_spielt(tmp_path):
    """Nemotron: „ich spiele dir The Prodigy an“ – 0 Werkzeugaufrufe. Erst Erinnerung, dann spielt der Notweg selbst."""
    from test_lokal import _text

    g, api, w = _kleines_gehirn(tmp_path, [_text("ich spiele dir Queen an"), _text("ich spiele dir Queen an"),
                                           _json_antwort({"werkzeug": "musik_abspielen",
                                                          "argumente": {"suche": "Queen"}}),
                                           _text("Okay, Queen.")])
    gesagt = []
    g.fragen("Spiel Queen", gesagt.append)
    assert "NICHT erledigt" in api.anfragen[1]["messages"][-1]["content"]
    assert "Antworte NUR mit JSON" in api.anfragen[2]["messages"][-1]["content"]      # allgemeine Werkzeugwahl
    assert w._musik.mpv.an and w._musik.name == "Queen"
    assert "".join(gesagt).strip() == "Okay, Queen."


def test_kleines_modell_fragt_bei_spiel_musik_nach_notweg_zufall(tmp_path):
    """Log: „Spiel Musik“ → „was soll ich dir denn anspielen ich brauche eine Angabe“ (ohne Fragezeichen)."""
    from test_lokal import _text

    g, api, w = _kleines_gehirn(tmp_path, [_text("was soll ich dir denn anspielen ich brauche eine Angabe"),
                                           _text("ich brauche eine Angabe"),
                                           _json_antwort({"werkzeug": "musik_abspielen",
                                                          "argumente": {"art": "alles"}}),
                                           _text("Zufallsmusik läuft.")])
    g.fragen("Spiel Musik", lambda t: None)
    assert w._musik.mpv.an and len(w._musik.liste) == 9          # ganze Sammlung, gemischt


def test_kleines_modell_ruft_selbst_auf_kein_notweg(tmp_path):
    from test_lokal import _aufrufe, _text

    g, api, w = _kleines_gehirn(tmp_path, [_aufrufe(("musik_abspielen", {"suche": "Planet Punk", "art": "album"})),
                                           _text("Okay.")])
    g.fragen("Spiel das Album Planet Punk", lambda t: None)
    assert len(api.anfragen) == 2 and w._musik.name == "Planet Punk von Die Ärzte"


def test_kleines_modell_steuern_notweg(tmp_path):
    from test_lokal import _text

    g, api, w = _kleines_gehirn(tmp_path, [_text("Okay."), _text("Okay."),
                                           _json_antwort({"werkzeug": "musik_steuern",
                                                          "argumente": {"aktion": "naechstes"}}),
                                           _text("Nächstes Lied.")])
    w.musik.abspielen("Planet Punk", "album")
    g.fragen("Nächstes Lied", lambda t: None)
    assert w._musik.mpv.pos == 1


@pytest.mark.parametrize("satz, auftrag", [
    ("Spiel The Prodigy", "musik_abspielen"),
    ("Spiel Musik", "musik_abspielen"),
    ("bitte spiel mal was von Queen", "musik_abspielen"),
    ("Starte die Playlist Party", "musik_abspielen"),
    ("Mach Musik an", "musik_abspielen"),
    ("Nächstes Lied", "musik_steuern"),
    ("Das letzte Lied nochmal", "musik_steuern"),
    ("Musik aus", "musik_steuern"),
    ("Pause", "musik_steuern"),
    ("Musik leiser bitte", "musik_steuern"),
    ("Kannst du Musik spielen?", None),
    ("Starte einen Timer auf 5 Minuten", None),
    ("Was läuft gerade?", None),
])
def test_musik_saetze_sind_auftraege(satz, auftrag):
    from assistent.gehirn import _FRAGE, AUFTRAEGE

    frage = bool(_FRAGE.search(satz))
    gefunden = [w[0] for muster, w, bei_frage in AUFTRAEGE if muster.search(satz) and (bei_frage or not frage)]
    assert gefunden[:1] == ([auftrag] if auftrag else [])


def test_beschreibung_ohne_beispielnamen(tmp_path):
    """SmolLM3 schrieb „spiel die Playlist Party“ aus der Beschreibung ab und suchte diese Playlist (Log 16:10)."""
    w = _werkzeuge_mit_musik(tmp_path)
    d = json.dumps([x for x in w.definitionen() if x["name"] == "musik_abspielen"], ensure_ascii=False)
    for name in ("Party", "Queen", "Planet Punk", "Bohemian", "Ärzte"):
        assert name not in d
    assert '"required": []' in d                                  # suche darf leer sein (Zufall)
