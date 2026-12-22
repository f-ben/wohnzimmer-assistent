"""Handy-App: Koppeln, Zugangsschlüssel, /api/app/… und QR-Code."""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from assistent import steuerung  # noqa: E402
from assistent.config import STANDARD, _mischen  # noqa: E402
from assistent.web import geraete as geraete_modul  # noqa: E402
from assistent.web import qr, server as server_modul  # noqa: E402
from assistent.web.geraete import Geraete  # noqa: E402
from assistent.web.server import App, handler_fuer, passwort_hash  # noqa: E402
from test_steuerung import FakeGehirn, _assistent, _ereignisse, _wav  # noqa: E402
from test_web import Client, FakeBt, FakeSystem  # noqa: E402


# ---------------------------------------------------------------- Aufbau

class Uhr:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def pi(tmp_path):
    """Webinterface + Assistent (nachgebaut) wie auf dem Pi."""
    (tmp_path / "daten").mkdir()
    (tmp_path / "daten" / "web_passwort").write_text(passwort_hash("geheim123"))
    a = _assistent(tmp_path)
    st = steuerung.steuerung_starten(a, 0)
    cfg = _mischen(STANDARD, {"assistent": {"name": "Alexa"}, "steuerung": {"port": st.server_port}})
    app = App(cfg, basis=tmp_path, run=FakeSystem(), bt=FakeBt())
    web = ThreadingHTTPServer(("127.0.0.1", 0), handler_fuer(app))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    basis = f"http://127.0.0.1:{web.server_port}"
    admin = Client(basis)
    admin.anmelden()
    yield basis, admin, app, a
    web.shutdown()
    st.shutdown()


def anfrage(basis, pfad, daten=None, roh=None, token=None, kopf=True, art="application/json"):
    req = urllib.request.Request(basis + pfad)
    if kopf:
        req.add_header("X-Assistent", "1")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if roh is not None or daten is not None:
        req.data = roh if roh is not None else json.dumps(daten).encode()
        req.add_header("Content-Type", art)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            code, typ, text = r.status, r.headers.get("Content-Type", ""), r.read().decode()
    except urllib.error.HTTPError as e:
        code, typ, text = e.code, e.headers.get("Content-Type", ""), e.read().decode()
    return code, (json.loads(text) if typ.startswith("application/json") else text)


def koppeln(basis, admin, name="Pixel 8"):
    code = admin("/api/kopplung", {})[1]["code"]
    status, j = anfrage(basis, "/api/app/koppeln", {"code": code, "name": name})
    assert status == 200
    return j["token"]


# ---------------------------------------------------------------- Geräte (ohne HTTP)

def test_code_einmalig_und_nur_gehasht_gespeichert(tmp_path):
    g = Geraete(tmp_path / "geraete.json", Uhr())
    code = g.kopplung_starten()["code"]
    assert len(code) == 6 and code.isdigit()
    e = g.koppeln(code[:3] + " " + code[3:], "  Pixel 8  ")   # Leerzeichen wie angezeigt sind erlaubt
    assert e and g.pruefen(e["token"]) == {"id": e["id"], "name": "Pixel 8"}
    assert g.koppeln(code, "Zweites") is None                  # Code gilt nur einmal
    datei = (tmp_path / "geraete.json").read_text(encoding="utf-8")
    assert e["token"] not in datei and hashlib.sha256(e["token"].encode()).hexdigest() in datei
    assert Geraete(tmp_path / "geraete.json").pruefen(e["token"])   # übersteht einen Neustart
    assert g.pruefen("falsch") is None and g.pruefen(None) is None and g.pruefen("") is None


def test_code_laeuft_ab_und_fehlversuche(tmp_path):
    uhr = Uhr()
    g = Geraete(tmp_path / "geraete.json", uhr)
    assert g.koppeln("123456", "x") is None                    # ohne gestarteten Code
    code = g.kopplung_starten()["code"]
    uhr.t += geraete_modul.KOPPLUNG_S + 1
    assert g.koppeln(code, "x") is None
    code = g.kopplung_starten()["code"]
    falsch = f"{(int(code) + 1) % 10 ** 6:06d}"
    for _ in range(geraete_modul.MAX_FEHLVERSUCHE):
        assert g.koppeln(falsch, "x") is None
    assert g.koppeln(code, "x") is None                        # nach 5 Fehlversuchen ist der Code weg
    alt = g.kopplung_starten()["code"]
    neu = g.kopplung_starten()["code"]
    assert (alt == neu) or g.koppeln(alt, "x") is None         # neuer Code ersetzt den alten
    assert g.liste() == []


def test_zuletzt_benutzt_und_entfernen(tmp_path):
    uhr = Uhr()
    g = Geraete(tmp_path / "geraete.json", uhr)
    e = g.koppeln(g.kopplung_starten()["code"], "Handy")
    start = g.liste()[0]["zuletzt"]
    uhr.t += 60
    g.pruefen(e["token"])
    assert g.liste()[0]["zuletzt"] == start                    # nicht bei jeder Anfrage auf die SD-Karte
    uhr.t += geraete_modul.ZULETZT_SPEICHERN_S
    g.pruefen(e["token"])
    assert g.liste()[0]["zuletzt"] == round(uhr.t)
    assert not g.entfernen("gibtsnicht") and g.entfernen(e["id"])
    assert g.pruefen(e["token"]) is None and g.liste() == []


def test_kaputte_geraetedatei(tmp_path):
    (tmp_path / "geraete.json").write_text("{kaputt", encoding="utf-8")
    assert Geraete(tmp_path / "geraete.json").liste() == []


# ---------------------------------------------------------------- Koppeln über HTTP

def test_kopplung_im_webinterface(pi):
    basis, admin, app, _ = pi
    assert Client(basis)("/api/kopplung", {})[0] == 401        # nur angemeldet
    status, j = admin("/api/kopplung", {})
    assert status == 200 and j["gueltig_s"] == 600 and j["adresse"] == basis
    assert j["inhalt"] == f"wohnzimmer://koppeln?u=http%3A%2F%2F127.0.0.1%3A{basis.rsplit(':', 1)[1]}&c={j['code']}"
    assert j["qr_svg"].startswith("<svg") and j["qr_svg"].endswith("</svg>")
    app.cfg["app"]["adresse"] = "http://192.168.100.20:8080/"
    assert admin("/api/kopplung", {})[1]["adresse"] == "http://192.168.100.20:8080"


def test_app_koppeln_und_geraete_verwalten(pi):
    basis, admin, _, _ = pi
    status, j = anfrage(basis, "/api/app/koppeln", {"code": "000000", "name": "x"})
    assert status == 401 and "Code" in j["fehler"]
    code = admin("/api/kopplung", {})[1]["code"]
    status, j = anfrage(basis, "/api/app/koppeln", {"code": code, "name": "Pixel 8"})
    assert status == 200 and j["name"] == "Alexa" and len(j["token"]) > 30
    token = j["token"]
    assert anfrage(basis, "/api/app/status", token=token)[0] == 200
    liste = admin("/api/geraete")[1]["geraete"]
    assert [g["name"] for g in liste] == ["Pixel 8"] and "hash" not in liste[0]
    assert admin("/api/geraete", {"entfernen": "gibtsnicht"})[0] == 404
    assert admin("/api/geraete", {"entfernen": liste[0]["id"]})[1]["geraete"] == []
    assert anfrage(basis, "/api/app/status", token=token)[0] == 401   # widerrufen


def test_zugangsschluessel_oeffnet_keine_verwaltung(pi):
    """Regression: Der Schlüssel des Handys gilt nur für /api/app/… – nie für Einstellungen, .env oder Updates."""
    basis, admin, _, _ = pi
    token = koppeln(basis, admin)
    for pfad in ("/api/status", "/api/config", "/api/env", "/api/geraete", "/api/logs"):
        assert anfrage(basis, pfad, token=token)[0] == 401, pfad
    for pfad, daten in (("/api/env", {"name": "X", "wert": "y"}), ("/api/kopplung", {}), ("/api/dienst", {"aktion": "stop"}),
                        ("/api/geraete", {"entfernen": "x"})):
        assert anfrage(basis, pfad, daten, token=token)[0] == 401, pfad
    # … und das Cookie der Verwaltung öffnet umgekehrt nicht die App-Schnittstelle
    assert admin("/api/app/status")[0] == 401


def test_app_ohne_schluessel_oder_schutzkopf(pi):
    basis, admin, _, _ = pi
    token = koppeln(basis, admin)
    assert anfrage(basis, "/api/app/status")[0] == 401
    assert anfrage(basis, "/api/app/status", token="falsch")[0] == 401
    assert anfrage(basis, "/api/app/einkauf", {"hinzufuegen": ["x"]}, token=token, kopf=False)[0] == 403
    assert anfrage(basis, "/api/app/gibtsnicht", token=token)[0] == 404


# ---------------------------------------------------------------- /api/app/…

def test_status_und_befehle(pi):
    basis, admin, app, a = pi
    token = koppeln(basis, admin)
    status, j = anfrage(basis, "/api/app/status", token=token)
    assert j["name"] == "Alexa" and j["assistent"]["zustand"] == "bereit" and j["assistent"]["spricht"] is False
    assert {"lautstaerke", "ausgabe", "timer", "strom_kw"} <= set(j["assistent"])    # für die Statuskarte
    # Stromverbrauch kommt aus strom.zaehler_sensor; einen Sensor schickt die App nicht mehr
    gesehen = []
    app.cfg["strom"]["zaehler_sensor"] = "sensor.zaehler"
    a.werkzeuge.cfg, a.werkzeuge.ha_aktiv = app.cfg, True
    a.werkzeuge._ha = lambda m, pfad: gesehen.append(pfad) or {"state": "500", "attributes": {}}
    j = anfrage(basis, "/api/app/status", token=token)[1]
    assert j["assistent"]["strom_kw"] == 0.5 and "strom_sensor" not in j["assistent"]
    assert gesehen == ["/api/states/sensor.zaehler"]
    befehle = anfrage(basis, "/api/app/befehle", token=token)[1]["befehle"]
    assert befehle[0] == {"titel": "Wetter morgen", "satz": "Wie wird das Wetter morgen?", "entity": "", "symbol": "wetter"}
    app.cfg["app"]["befehle"] = [{"titel": "Licht", "satz": "Licht an"}, {"titel": "ohne Satz"}, "Unsinn"]
    assert anfrage(basis, "/api/app/befehle", token=token)[1]["befehle"] == [
        {"titel": "Licht", "satz": "Licht an", "entity": "", "symbol": ""}]


def test_status_wenn_assistent_aus(pi):
    basis, admin, app, _ = pi
    token = koppeln(basis, admin)
    app.cfg["steuerung"]["port"] = 1          # dort läuft nichts
    status, j = anfrage(basis, "/api/app/status", token=token)
    assert status == 200 and j["assistent"] is None
    assert anfrage(basis, "/api/app/einkauf", token=token)[0] == 503
    status, j = anfrage(basis, "/api/app/fragen", {"text": "Hallo"}, token=token)
    assert status == 503 and "nicht erreichbar" in j["fehler"]


def test_einkauf_ueber_die_app(pi):
    basis, admin, _, _ = pi
    token = koppeln(basis, admin)
    assert anfrage(basis, "/api/app/einkauf", token=token)[1] == {"artikel": [], "erledigt": []}
    status, j = anfrage(basis, "/api/app/einkauf", {"hinzufuegen": ["Milch", "Tomatenmark"]}, token=token)
    assert status == 200 and j["artikel"] == ["Milch", "Tomatenmark"]
    j = anfrage(basis, "/api/app/einkauf", {"entfernen": ["Tomaten", "Milch"]}, token=token)[1]
    assert j["entfernt"] == ["Milch"] and j["nicht_gefunden"] == ["Tomaten"] and j["artikel"] == ["Tomatenmark"]
    assert j["erledigt"] == ["Milch"]
    j = anfrage(basis, "/api/app/einkauf", {"loeschen": ["Milch"]}, token=token)[1]   # wird durchgereicht
    assert j["geloescht"] == ["Milch"] and j["erledigt"] == []


def test_fragen_wird_gestreamt_durchgereicht(pi):
    basis, admin, _, a = pi
    token = koppeln(basis, admin)
    status, text = anfrage(basis, "/api/app/fragen", {"text": "Wie wird das Wetter morgen?", "laut": True}, token=token)
    assert status == 200
    assert _ereignisse(text) == [("text", {"text": "Morgen "}), ("text", {"text": "bewölkt, "}),
                                 ("text", {"text": "4 bis 9 Grad."}),
                                 ("fertig", {"antwort": "Morgen bewölkt, 4 bis 9 Grad.",
                                             "gedaechtnis": {"runden": 1, "rest_s": 300}})]
    assert a._app_gehirn.fragen_gestellt == ["Wie wird das Wetter morgen?"] and a.stimme.gesagt   # laut
    status, j = anfrage(basis, "/api/app/fragen", {"text": ""}, token=token)
    assert status == 400 and j["fehler"] == "text fehlt"       # Fehler des Assistenten kommt durch


def test_fragen_stuecke_kommen_sofort(pi):
    """Die Weiterleitung puffert nicht: Das erste Stück ist da, bevor das Gehirn fertig ist."""
    basis, admin, _, a = pi
    token = koppeln(basis, admin)
    weiter = threading.Event()

    class Zoegerer(FakeGehirn):
        def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, bei_videos=None):
            bei_text("Moment, ")
            weiter.wait(5)
            bei_text("ich schau nach.")
            return "Moment, ich schau nach."

    a._app_gehirn = Zoegerer()
    req = urllib.request.Request(basis + "/api/app/fragen", data=json.dumps({"text": "Lotto?"}).encode(),
                                 headers={"X-Assistent": "1", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=10) as r:
        erstes = r.readline() + r.readline() + r.readline()
        assert b'"Moment, "' in erstes and not weiter.is_set()
        weiter.set()
        rest = r.read().decode()
    assert '"fertig"' not in erstes.decode() and "event: fertig" in rest


def test_hoeren_ueber_die_app(pi, monkeypatch):
    basis, admin, _, a = pi
    token = koppeln(basis, admin)
    status, j = anfrage(basis, "/api/app/hoeren", roh=_wav(0.5), token=token, art="audio/wav")
    assert status == 200 and j == {"text": "Milch und Eier"} and len(a.stt.bekommen[0]) == 8000
    assert anfrage(basis, "/api/app/hoeren", roh=b"kaputt", token=token, art="audio/wav")[0] == 400
    monkeypatch.setattr(server_modul, "MAX_AUDIO", 100)
    assert anfrage(basis, "/api/app/hoeren", roh=_wav(0.5), token=token, art="audio/wav")[0] == 413


# ---------------------------------------------------------------- QR-Code

def _pruefsumme(m):
    return hashlib.sha256("".join("1" if v else "0" for z in m for v in z).encode()).hexdigest()


@pytest.mark.parametrize("text, maske, groesse, summe", [
    # Gegen die Bibliothek „qrcode“ (gleiche Version und Maske) und den Leser zxing-cpp geprüft
    ("wohnzimmer://koppeln?u=http%3A%2F%2F192.168.100.20%3A8080&c=483920", None, 37,
     "2ac9ebdd5028111a11d5a8a809455e9f134667f453850f95fd5177be9af257b5"),
    ("Hallo Wörld äöü ß €", 3, 25, "237b98eb42fea7f0fe6b702bd8f7b11abb5c3856b71f21b71a9f46c4185a8f33"),
    ("x" * 180, 5, 53, "25860c4eb88467b0c6227a3c6f8d6458c990b777879dd81fcb29e204597a53ec"),
])
def test_qr_matrix_wie_referenz(text, maske, groesse, summe):
    m = qr.matrix(text, maske)
    assert len(m) == groesse and all(len(z) == groesse for z in m) and _pruefsumme(m) == summe


def test_qr_svg_und_grenzen():
    m = qr.matrix("A")
    assert len(m) == 21
    for x, y in ((0, 0), (14, 0), (0, 14)):                    # drei Suchmuster: dunkler Rahmen, heller Ring, Kern
        assert all(m[y][x + i] for i in range(7)) and not m[y + 1][x + 1] and m[y + 3][x + 3]
    s = qr.svg("A")
    assert 'viewBox="0 0 29 29"' in s and s.count("h1v1h-1z") == sum(map(sum, m))
    with pytest.raises(ValueError):
        qr.matrix("x" * 181)


def test_neue_unterhaltung(pi):
    basis, admin, _, a = pi
    token = koppeln(basis, admin)
    vergessen = []
    a._app_gehirn.vergessen = lambda: vergessen.append(1)
    assert anfrage(basis, "/api/app/vergessen", {}, token=token) == (200, {"ok": True})
    assert vergessen == [1]
    assert anfrage(basis, "/api/app/vergessen", {})[0] == 401


def test_kachel_schalten_sprechen_ueber_die_app(pi):
    import io
    import wave

    import numpy as np
    from test_steuerung import HaLicht

    basis, admin, app, a = pi
    token = koppeln(basis, admin)
    # Kachel: Hinweis „keine Rückfragen“ kommt beim Gehirn an
    anfrage(basis, "/api/app/fragen", {"text": "Gute Nacht", "kachel": True}, token=token)
    assert "keine Rückfragen" in a._app_gehirn.fragen_gestellt[-1]
    # Licht umschalten und Geräteliste
    a.werkzeuge = HaLicht("on")
    status, j = anfrage(basis, "/api/app/schalten", {"entity": "light.wohnzimmer"}, token=token)
    assert status == 200 and j["zustand"] == "off"
    assert [g["entity"] for g in anfrage(basis, "/api/app/geraete", token=token)[1]["geraete"]] == \
        ["switch.kaffee", "light.wohnzimmer"]
    j = anfrage(basis, "/api/app/status?geraete=light.wohnzimmer", token=token)[1]
    assert j["assistent"]["geraete"] == {"light.wohnzimmer": {"zustand": "off", "helligkeit": None}}
    # Sprachausgabe „Remote“: WAV kommt unverändert durch

    class Tts:
        rate = 16000

        def synthetisieren(self, text):
            return np.zeros(1600, dtype=np.float32)

    a.tts = Tts()
    req = urllib.request.Request(basis + "/api/app/sprechen", data=json.dumps({"text": "Hallo"}).encode(),
                                 headers={"X-Assistent": "1", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req) as r:
        assert r.headers["Content-Type"] == "audio/wav"
        with wave.open(io.BytesIO(r.read())) as w:
            assert w.getnframes() == 1600
    assert anfrage(basis, "/api/app/sprechen", {"text": "Hallo"})[0] == 401


def test_befehle_mit_geraet(pi):
    basis, admin, app, _ = pi
    token = koppeln(basis, admin)
    app.cfg["app"]["befehle"] = [{"titel": "Licht", "entity": "light.wohnzimmer", "symbol": "licht"},
                                 {"titel": "leer"}]
    assert anfrage(basis, "/api/app/befehle", token=token)[1]["befehle"] == [
        {"titel": "Licht", "satz": "", "entity": "light.wohnzimmer", "symbol": "licht"}]


# ---------------------------------------------------------------- Log von unterwegs (/api/app/logs)

def test_app_logs_nur_mit_schluessel(pi):
    basis, admin, _, _ = pi
    token = koppeln(basis, admin)
    assert anfrage(basis, "/api/app/logs")[0] == 401
    assert anfrage(basis, "/api/app/logs", token="falsch")[0] == 401
    assert anfrage(basis, "/api/app/logs/live")[0] == 401
    code, j = anfrage(basis, "/api/app/logs?zeilen=50", token=token)
    assert code == 200 and "Du: Hallo" in j["text"]
    # entferntes Handy kommt nicht mehr ans Log
    geraet = admin("/api/geraete")[1]["geraete"][0]
    admin("/api/geraete", {"entfernen": geraet["id"]})
    assert anfrage(basis, "/api/app/logs", token=token)[0] == 401


def test_app_logs_suche_und_zeilen(pi):
    basis, admin, _, _ = pi
    token = koppeln(basis, admin)
    assert "Du: Hallo" in anfrage(basis, "/api/app/logs?suche=du:%20hallo", token=token)[1]["text"]
    assert anfrage(basis, "/api/app/logs?suche=Traceback", token=token)[1]["text"] == ""
    assert anfrage(basis, "/api/app/logs?zeilen=viele", token=token)[0] == 400


def test_log_filtern():
    text = "a INFO Start\nb WARNING Groq langsam\nc INFO Ende\n"
    assert server_modul.log_filtern(text, "") == text
    assert server_modul.log_filtern(text, "warning") == "b WARNING Groq langsam\n"
    assert server_modul.log_filtern(text, "fehlt") == ""


def test_app_logs_live_filtert_und_beendet_journalctl(pi, monkeypatch):
    basis, admin, app, _ = pi
    token = koppeln(basis, admin)

    class Proc:
        getoetet = False
        stdout = iter(["x INFO Start\n", "y WARNING Groq langsam\n", "z INFO Ende\n"])

        def kill(self):
            Proc.getoetet = True

    monkeypatch.setattr(app.system, "logs_folgen", lambda: Proc())
    code, text = anfrage(basis, "/api/app/logs/live?suche=warning", token=token)
    assert code == 200
    assert text == "data: y WARNING Groq langsam\n\n"
    assert Proc.getoetet


# ---------------------------------------------------------------- KI-Modell aus der App (/api/app/sprachmodell)

def test_app_sprachmodell_nur_modell_umstellbar(pi, monkeypatch):
    basis, admin, app, _ = pi
    aufrufe = []
    monkeypatch.setattr(app.modelle, "aktives_gehirn", lambda: "lokal")
    monkeypatch.setattr(app.modelle, "sprachmodell",
                        lambda gehirn="", url="": aufrufe.append(("lesen", gehirn, url)) or
                        {"gehirn": "lokal", "modell": "a", "liste": [{"id": "a", "titel": "A"}], "hinweis": ""})

    def anwenden(gehirn, modell, url="", neustart=True):
        aufrufe.append(("anwenden", gehirn, modell, url, neustart))
        return {"fehler": "Bitte ein Modell wählen oder eintragen."} if not modell else {"ok": True, "hinweis": "übernommen"}

    monkeypatch.setattr(app.modelle, "sprachmodell_anwenden", anwenden)
    assert anfrage(basis, "/api/app/sprachmodell")[0] == 401
    assert anfrage(basis, "/api/app/sprachmodell", {"modell": "x"})[0] == 401
    assert aufrufe == []
    token = koppeln(basis, admin)
    code, j = anfrage(basis, "/api/app/sprachmodell?gehirn=claude&url=http://fremd", token=token)
    assert code == 200 and j["liste"][0]["id"] == "a"
    assert aufrufe[-1] == ("lesen", "", "")                  # immer der eingestellte Anbieter und Server
    code, j = anfrage(basis, "/api/app/sprachmodell",
                      {"gehirn": "claude", "modell": "Qwen", "url": "http://fremd"}, token=token)
    assert code == 200 and j["ok"]
    assert aufrufe[-1] == ("anwenden", "lokal", "Qwen", "", True)   # Anbieter/Server aus der App zählen nicht
    code, j = anfrage(basis, "/api/app/sprachmodell", {"modell": ""}, token=token)
    assert code == 400 and "Modell" in j["fehler"]

