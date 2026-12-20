"""Webinterface: echter HTTP-Server mit nachgebauten Systembefehlen."""
from __future__ import annotations

import io
import json
import re
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from assistent.config import STANDARD, _mischen  # noqa: E402
from assistent.web import aktualisieren
from assistent.web.netz import HOTSPOT, Netz, _felder
from assistent.web.server import App, env_lesen, handler_fuer, passwort_hash, passwort_pruefen


class FakeSystem:
    """Spielt systemctl, journalctl, nmcli … nach."""

    def __init__(self):
        self.aufrufe = []
        self.verbunden = True
        self.aktiv = [("Zuhause", "802-11-wireless", "wlan0")]
        self.verbinden_klappt = True
        self.profile = ["Zuhause"]

    def __call__(self, befehl, timeout=20):
        self.aufrufe.append(befehl)
        b = befehl[2:] if befehl[:2] == ["sudo", "-n"] else befehl
        if b[0].endswith("systemctl"):
            return 0, "active\n" if b[1] == "is-active" else ""
        if b[0] in ("hostname", "vcgencmd"):
            return 0, "192.168.100.50\n" if b[0] == "hostname" else "throttled=0x0\n"
        if b[0].endswith("journalctl"):
            return 0, "2026-12-13T10:00:00 claude python[1]: 10:00:00 INFO assistent: Du: Hallo\n"
        if b[0].endswith("nmcli"):
            return self._nmcli(b[1:])
        if b[0].endswith("iw"):
            return 0, ""
        return 1, "unbekannt"

    def _nmcli(self, a):
        if a[:4] == ["-t", "-f", "STATE", "general"]:
            return 0, "connected\n" if self.verbunden else "disconnected\n"
        if a[:3] == ["-t", "-f", "NAME,TYPE,DEVICE"]:
            return 0, "".join(f"{n}:{t}:{d}\n" for n, t, d in self.aktiv) + "lo:loopback:lo\n"
        if a[:3] == ["-t", "-f", "NAME"]:
            return 0, "".join(p + "\n" for p in self.profile)
        if a[:3] == ["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY"]:
            return 0, "*:Zuhause:78:WPA2\n :Nachbar\\:5G:40:WPA2\n :Zuhause:30:WPA2\n ::20:\n :Café:55:\n"
        if a[:3] == ["device", "wifi", "connect"]:
            if self.verbinden_klappt:
                self.aktiv = [(a[3], "802-11-wireless", "wlan0")]
                self.profile.append(a[3])
                return 0, "Gerät wurde erfolgreich aktiviert"
            self.verbunden = False
            self.profile.append(a[3])          # NetworkManager legt das Profil trotzdem an
            return 10, "Error: Connection activation failed: Secrets were required, but not provided."
        if a[:2] == ["connection", "up"]:
            self.aktiv = [(a[2], "802-11-wireless", "wlan0")]
            self.verbunden = True
            return 0, ""
        if a[:2] == ["connection", "delete"]:
            self.profile.remove(a[2])
            return 0, ""
        if a[:3] == ["device", "wifi", "hotspot"]:
            self.aktiv = [(HOTSPOT, "802-11-wireless", "wlan0")]
            return 0, ""
        if a[:2] == ["connection", "down"]:
            self.aktiv = [x for x in self.aktiv if x[0] != a[2]]
            return 0, ""
        return 0, ""


class FakeBt:
    name = "Wohnzimmer-Assistent"

    def __init__(self):
        self.aktionen = []

    def verfuegbar(self):
        return True

    def geraete(self):
        return [{"mac": "AA:BB:CC:DD:EE:01", "name": "Handy", "gekoppelt": True, "vertraut": True, "verbunden": True}]

    def restzeit_s(self):
        return 0

    def kopplung_starten(self):
        self.aktionen.append("kopplung")
        return {"sichtbar_als": self.name, "sekunden": 120}

    def kopplung_beenden(self):
        return {}

    def trennen(self, mac=None):
        self.aktionen.append(("trennen", mac))
        return {"getrennt": [mac]}

    def entfernen(self, mac):
        return {"entfernt": mac}


@pytest.fixture
def web(tmp_path):
    (tmp_path / "daten").mkdir()
    (tmp_path / "daten" / "web_passwort").write_text(passwort_hash("geheim123"))
    (tmp_path / "config.yaml").write_text("assistent:\n  name: Alexa\n", encoding="utf-8")
    (tmp_path / ".env").write_text("GROQ_API_KEY=gsk_abcdefghijkl1234\nHA_TOKEN=\n", encoding="utf-8")
    cfg = _mischen(STANDARD, {"assistent": {"name": "Alexa"}, "steuerung": {"port": 1}})
    fake = FakeSystem()
    app = App(cfg, basis=tmp_path, run=fake, bt=FakeBt())
    app.netz._schlafen = lambda s: None
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_fuer(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Client(f"http://127.0.0.1:{server.server_port}"), app, fake, tmp_path
    server.shutdown()


class Client:
    def __init__(self, basis):
        self.basis = basis
        self.cookie = ""

    def __call__(self, pfad, daten=None, roh=None, kopf=True):
        req = urllib.request.Request(self.basis + pfad)
        if kopf:
            req.add_header("X-Assistent", "1")
        if self.cookie:
            req.add_header("Cookie", self.cookie)
        if roh is not None:
            req.data = roh
            req.add_header("Content-Type", "application/zip")
        elif daten is not None:
            req.data = json.dumps(daten).encode()
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                antwort, code, kopfzeilen = r.read(), r.status, r.headers
        except urllib.error.HTTPError as e:
            antwort, code, kopfzeilen = e.read(), e.code, e.headers
        if kopfzeilen.get("Set-Cookie"):
            self.cookie = kopfzeilen["Set-Cookie"].split(";")[0]
        try:
            return code, json.loads(antwort)
        except ValueError:
            return code, antwort.decode()

    def anmelden(self, pw="geheim123"):
        return self("/api/anmelden", {"passwort": pw})


def test_passwort_hash():
    h = passwort_hash("abc12345")
    assert passwort_pruefen("abc12345", h) and not passwort_pruefen("falsch", h) and not passwort_pruefen("x", "kaputt")


def test_seite_und_anmeldung(web):
    c, app, _, _ = web
    code, seite = c("/")
    assert code == 200 and "<title>Assistent</title>" in seite
    assert c("/api/status")[0] == 401
    assert c("/api/anmelden", {"passwort": "geheim123"}, kopf=False)[0] == 403   # ohne Schutz-Header
    assert c.anmelden("falsch")[0] == 401
    code, j = c.anmelden()
    assert code == 200 and c.cookie.startswith("sitzung=")
    code, j = c("/api/status")
    assert code == 200 and j["system"]["dienst"] == "active" and j["name"] == "Alexa"
    assert "fehler" in j["assistent"]              # Assistent läuft im Test nicht
    c("/api/abmelden", {})
    assert c("/api/status")[0] == 401


def test_post_ohne_schutzheader_verboten(web):
    c, *_ = web
    c.anmelden()
    assert c("/api/dienst", {"aktion": "restart"}, kopf=False)[0] == 403


def test_config_speichern_prueft_und_sichert(web):
    c, _, _, basis = web
    c.anmelden()
    assert c("/api/config")[1]["text"].startswith("assistent:")
    code, j = c("/api/config", {"text": "assistent:\n  name: A\nassistent:\n  name: B\n"})
    assert "doppelt" in j["fehler"]
    code, j = c("/api/config", {"text": "assistent: [kaputt"})
    assert "Fehler in der Datei" in j["fehler"]
    assert (basis / "config.yaml").read_text().startswith("assistent:\n  name: Alexa")
    code, j = c("/api/config", {"text": "assistent:\n  name: Jarvis\n"})
    assert j["ok"] and (basis / "config.yaml").read_text() == "assistent:\n  name: Jarvis\n"
    assert (basis / "config.yaml.vorher").read_text().startswith("assistent:\n  name: Alexa")


def test_env_maskiert_und_setzen(web):
    c, _, _, basis = web
    c.anmelden()
    liste = {s["name"]: s for s in c("/api/env")[1]["schluessel"]}
    assert liste["GROQ_API_KEY"]["gesetzt"] and liste["GROQ_API_KEY"]["vorschau"] == "••••••1234"
    assert "gsk_" not in json.dumps(liste)
    assert not liste["HA_TOKEN"]["gesetzt"] and not liste["ANTHROPIC_API_KEY"]["gesetzt"]
    assert c("/api/env", {"name": "HA_TOKEN", "wert": "abc\nBOESE=1"})[0] == 400
    assert c("/api/env", {"name": "ha token", "wert": "x"})[0] == 400
    assert c("/api/env", {"name": "HA_TOKEN", "wert": "neu-token"})[1]["ok"]
    assert env_lesen(basis / ".env") == {"GROQ_API_KEY": "gsk_abcdefghijkl1234", "HA_TOKEN": "neu-token"}
    assert oct((basis / ".env").stat().st_mode & 0o777) == "0o600"


def test_env_entfernen(web):
    c, _, _, basis = web
    c.anmelden()
    code, j = c("/api/env", {"name": "GROQ_API_KEY", "wert": ""})
    assert code == 200 and "entfernt" in j["hinweis"]
    liste = {s["name"]: s for s in c("/api/env")[1]["schluessel"]}
    assert not liste["GROQ_API_KEY"]["gesetzt"] and env_lesen(basis / ".env")["GROQ_API_KEY"] == ""
    assert c("/api/env", {"name": "HA_TOKEN", "wert": "a\rB=1"})[0] == 400


def test_eine_speichern_leiste_fuer_die_ganze_seite(web):
    c, *_ = web
    seite = c("/")[1]
    # Genau ein Speichern-Knopf, in der festen Leiste außerhalb der Reiter, daneben Neustart, Start, Stopp
    assert len(re.findall(r">\s*Speichern\s*<", seite)) == 1
    leiste = seite.split('<footer id="leiste">')[1].split("</footer>")[0]
    assert all(f'id="{k}"' in leiste for k in ["speichern", "neustart", "dienststart", "dienststopp"])
    assert seite.index('<footer id="leiste">') > seite.index("</main>")
    for alt in ["allespeichern", "szspeichern", "configspeichern", "configneustart", "dienstschalter", "data-dienst"]:
        assert alt not in seite, alt
    assert re.search(r"#leiste \{[^}]*position: fixed", seite)
    # Übersicht: drei gleich hohe Kacheln, darunter die Unterhaltung
    uebersicht = seite.split('<section id="uebersicht"')[1].split("</section>")[0]
    assert '<div class="raster gleich">' in uebersicht and re.search(r"\.raster\.gleich \{[^}]*align-items: stretch", seite)
    assert uebersicht.index('id="karte-chat"') > uebersicht.index('id="systemwerte"')


class FakeAssistent(BaseHTTPRequestHandler):
    """Steuerschnittstelle des Assistenten: /fragen als Server-Sent Events, /vergessen."""
    anfragen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        FakeAssistent.anfragen.append((self.path, d))
        if self.path == "/vergessen":
            roh = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            return self.wfile.write(roh)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        self.wfile.write('event: text\ndata: {"text": "Morgen "}\n\nevent: fertig\ndata: {"antwort": "Morgen sonnig."}\n\n'
                         .encode())


def test_unterhaltung_in_der_uebersicht(web):
    c, app, _, _ = web
    assistent = ThreadingHTTPServer(("127.0.0.1", 0), FakeAssistent)
    threading.Thread(target=assistent.serve_forever, daemon=True).start()
    app.cfg["steuerung"]["port"] = assistent.server_port
    try:
        assert c("/api/fragen", {"text": "Wetter?"})[0] == 401
        c.anmelden()
        code, antwort = c("/api/fragen", {"text": "Wie wird das Wetter?", "laut": True})
        assert code == 200 and "event: fertig" in antwort and "Morgen sonnig." in antwort
        assert FakeAssistent.anfragen[-1] == ("/fragen", {"text": "Wie wird das Wetter?", "laut": True, "kachel": False})
        assert c("/api/vergessen", {}) == (200, {"ok": True}) and FakeAssistent.anfragen[-1][0] == "/vergessen"
    finally:
        assistent.shutdown()
        assistent.server_close()
    assert c("/api/fragen", {"text": "x"})[0] == 503                  # Assistent aus


def test_unterhaltung_mit_anhaengen(web):
    """Anhänge aus dem Chat der Seite gehen unverändert an den Assistenten (der liest und prüft sie, anhaenge.py)."""
    c, app, _, _ = web
    assistent = ThreadingHTTPServer(("127.0.0.1", 0), FakeAssistent)
    threading.Thread(target=assistent.serve_forever, daemon=True).start()
    app.cfg["steuerung"]["port"] = assistent.server_port
    try:
        c.anmelden()
        gross = {"name": "notizen.txt", "typ": "text/plain", "daten": "A" * 400_000}   # über den 300 kB der übrigen Anfragen
        code, antwort = c("/api/fragen", {"text": "Lies das", "laut": False, "anhaenge": [gross]})
        assert code == 200 and "event: fertig" in antwort
        pfad, d = FakeAssistent.anfragen[-1]
        assert pfad == "/fragen" and d["anhaenge"] == [gross] and d["text"] == "Lies das"
        # nur Anhang, kein Text: geht durch (der Assistent nimmt dann die Standardfrage)
        assert c("/api/fragen", {"text": "", "anhaenge": [dict(gross, daten="QQ==")]})[0] == 200
        assert FakeAssistent.anfragen[-1][1]["text"] == ""
        # ohne Anhänge bleibt die Anfrage wie vorher
        c("/api/fragen", {"text": "Hallo", "anhaenge": "kaputt"})
        assert "anhaenge" not in FakeAssistent.anfragen[-1][1]
    finally:
        assistent.shutdown()
        assistent.server_close()


def test_unterhaltung_zu_grosse_anhaenge_werden_abgelehnt(web):
    from assistent.anhaenge import MAX_KOERPER_BYTES

    c, *_ = web
    c.anmelden()
    zu_gross = {"text": "x", "anhaenge": [{"name": "a", "typ": "", "daten": "A" * (MAX_KOERPER_BYTES + 10)}]}
    try:
        code = c("/api/fragen", zu_gross)[0]
    except (ConnectionError, OSError):   # der Server antwortet, ohne den Rest zu lesen – manchmal reißt dann die Leitung
        code = 413
    assert code == 413


def test_anhaenge_im_log_ohne_dateiinhalt():
    from assistent.web.server import aktion_beschreiben

    text = aktion_beschreiben("/api/fragen", {"text": "Lies das", "anhaenge": [{"name": "a", "daten": "A" * 1000}] * 2})
    assert text == "Unterhaltung: 'Lies das' (+2 Anhänge)" and "AAAA" not in text
    assert aktion_beschreiben("/api/fragen", {"text": "Hi"}) == "Unterhaltung: 'Hi'"


def test_dienst_und_logs(web):
    c, _, fake, _ = web
    c.anmelden()
    assert c("/api/dienst", {"aktion": "restart"})[1]["ok"]
    assert ["sudo", "-n", "/usr/bin/systemctl", "restart", "assistent"] in fake.aufrufe
    assert not c("/api/dienst", {"aktion": "disable"})[1]["ok"]
    assert "Du: Hallo" in c("/api/logs?zeilen=50")[1]["text"]


def test_wlan_netze_und_verbinden(web):
    c, app, fake, _ = web
    c.anmelden()
    netze = c("/api/wlan/netze")[1]["netze"]
    assert [n["ssid"] for n in netze] == ["Zuhause", "Café", "Nachbar:5G"]   # verbunden zuerst, doppelte zusammengefasst
    assert netze[0]["aktiv"] and netze[0]["signal"] == 78 and netze[1]["sicherung"] == "offen"
    assert "8 bis 63" in c("/api/wlan", {"ssid": "Neu", "passwort": "kurz"})[1]["fehler"]
    c("/api/wlan", {"ssid": "Neu", "passwort": "langespasswort"})
    _warten(lambda: app.netz.vorgang["status"] != "läuft")
    assert app.netz.vorgang["status"] == "ok" and c("/api/wlan")[1]["wlan"] == "Neu"


def test_wlan_falsches_passwort_geht_zurueck(web):
    c, app, fake, _ = web
    c.anmelden()
    fake.verbinden_klappt = False
    c("/api/wlan", {"ssid": "Neu", "passwort": "falschespasswort"})
    _warten(lambda: app.netz.vorgang["status"] != "läuft")
    v = app.netz.vorgang
    assert v["status"] == "fehler" and "zurück zu Zuhause" in v["meldung"] and "Secrets" in v["meldung"]
    assert fake.aktiv[0][0] == "Zuhause" and "Neu" not in fake.profile   # kaputtes Profil gelöscht


def test_bluetooth_api(web):
    c, app, *_ = web
    c.anmelden()
    j = c("/api/bt")[1]
    assert j["verfuegbar"] and j["geraete"][0]["name"] == "Handy"
    assert c("/api/bt", {"aktion": "kopplung"})[1]["sekunden"] == 120
    c("/api/bt", {"aktion": "trennen", "mac": "AA:BB:CC:DD:EE:01"})
    assert app.bt.aktionen == ["kopplung", ("trennen", "AA:BB:CC:DD:EE:01")]


def _warten(bedingung, s=5.0):
    import time
    ende = time.monotonic() + s
    while time.monotonic() < ende and not bedingung():
        time.sleep(0.02)


# ---------------------------------------------------------------- Hotspot-Wachhund

def test_wachhund_hotspot_nach_wartezeit(tmp_path):
    fake = FakeSystem()
    netz = Netz({"hotspot": True, "hotspot_nach_s": 180, "hotspot_ssid": "Setup", "hotspot_passwort": "einrichten"},
                fake, schlafen=lambda s: None)
    st = {}
    netz.wachhund_schritt(st, 0)
    assert st["offline_seit"] is None
    fake.verbunden, fake.aktiv = False, []
    netz.wachhund_schritt(st, 10)
    netz.wachhund_schritt(st, 100)
    assert not any("hotspot" in b for b in fake.aufrufe if isinstance(b, list))
    netz.wachhund_schritt(st, 200)
    assert netz.hotspot_aktiv() and st["hotspot_seit"] == 200
    befehl = next(b for b in fake.aufrufe if "hotspot" in b)
    assert befehl[-4:] == ["ssid", "Setup", "password", "einrichten"]
    # Nach 10 min ohne Clients: probeweise aus; WLAN wieder da → bleibt aus
    fake.verbunden = True
    netz.wachhund_schritt(st, 200 + 601)
    assert not netz.hotspot_aktiv() and "hotspot_seit" not in st


def test_wachhund_kurzes_passwort_kein_hotspot():
    fake = FakeSystem()
    netz = Netz({"hotspot": True, "hotspot_nach_s": 0, "hotspot_passwort": "kurz"}, fake, schlafen=lambda s: None)
    fake.verbunden, fake.aktiv = False, []
    netz.wachhund_schritt({}, 1)
    assert not netz.hotspot_aktiv()


def test_nmcli_felder():
    assert _felder("*:Netz\\:mit\\:Doppelpunkt:70:WPA2") == ["*", "Netz:mit:Doppelpunkt", "70", "WPA2"]


# ---------------------------------------------------------------- Update

def _zip(dateien: dict[str, bytes]) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for name, inhalt in dateien.items():
            z.writestr(name, inhalt)
    return puffer.getvalue()


def test_update_schuetzt_eigene_dateien(tmp_path):
    (tmp_path / "config.yaml").write_text("meins")
    (tmp_path / "daten").mkdir()
    (tmp_path / "daten" / "notizen.json").write_text("[1]")
    (tmp_path / "requirements.txt").write_text("numpy\n")
    pip = []
    paket = _zip({
        "wohnzimmer-assistent/assistent/__main__.py": b"print('neu')",
        "wohnzimmer-assistent/assistent/neu.py": b"x = 1",
        "wohnzimmer-assistent/config.yaml": b"ueberschrieben",
        "wohnzimmer-assistent/daten/notizen.json": b"[]",
        "wohnzimmer-assistent/../../ausserhalb.txt": b"boese",
        "wohnzimmer-assistent/install.sh": b"#!/bin/sh",
        "wohnzimmer-assistent/requirements.txt": b"numpy\nddgs\n",
        "anderes/datei.txt": b"?",
    })
    e = aktualisieren.einspielen(paket, tmp_path, run=lambda b, t: (pip.append(b), (0, "ok"))[1])
    assert (tmp_path / "assistent" / "neu.py").read_text() == "x = 1"
    assert (tmp_path / "config.yaml").read_text() == "meins"
    assert (tmp_path / "daten" / "notizen.json").read_text() == "[1]"
    assert not (tmp_path.parent / "ausserhalb.txt").exists()
    assert (tmp_path / "install.sh").stat().st_mode & 0o100
    assert e["pip"]["ok"] and pip and pip[0][-1].endswith("requirements.txt")
    assert {"config.yaml", "daten/notizen.json"} <= set(e["uebersprungen"])


def test_update_lehnt_fremde_zip_ab(tmp_path):
    assert "nicht das Paket" in aktualisieren.einspielen(_zip({"x/y.py": b""}), tmp_path)["fehler"]
    assert "keine ZIP" in aktualisieren.einspielen(b"kein zip", tmp_path)["fehler"]


def test_update_ueber_web(web):
    c, app, fake, basis = web
    c.anmelden()
    import assistent.web.server as srv

    beendet = []
    alt = srv.os._exit
    srv.os._exit = lambda code: beendet.append(code)
    try:
        code, j = c("/api/update", roh=_zip({"wohnzimmer-assistent/assistent/__main__.py": b"#",
                                             "wohnzimmer-assistent/README.md": b"neu"}))
        assert code == 200 and j["dateien"] == 2 and (basis / "README.md").read_text() == "neu"
        assert ["sudo", "-n", "/usr/bin/systemctl", "restart", "assistent"] in fake.aufrufe
        _warten(lambda: beendet, 3)
        assert beendet == [0]
    finally:
        srv.os._exit = alt


# ---------------------------------------------------------------- Steuer-Schnittstelle des Assistenten

def test_steuerung_zustand_und_sagen():
    from assistent.steuerung import steuerung_starten

    class FakeStimme:
        def __init__(self):
            self.gesagt = []

        def beschaeftigt(self):
            return False

        def sagen(self, t):
            self.gesagt.append(t)

    class A:
        zustand = "bereit"
        pegel_db = -42.3
        score_verlauf = [0.1, np.float32(0.83), 0.2]   # openWakeWord liefert numpy-Werte
        letzte_frage, letzte_antwort, letzte_zeit = "Wie spät?", "Halb elf.", 1.0
        cfg = _mischen(STANDARD, {})
        stimme = FakeStimme()

    server = steuerung_starten(A, 0)
    port = server.server_port
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/zustand") as r:
        z = json.loads(r.read())
    assert z["zustand"] == "bereit" and z["wake_score"] == 0.83 and z["pegel_db"] == -42.3
    req = urllib.request.Request(f"http://127.0.0.1:{port}/sagen", data=json.dumps({"text": "Test"}).encode())
    with urllib.request.urlopen(req) as r:
        assert json.loads(r.read())["ok"]
    assert A.stimme.gesagt == ["Test"]
    server.shutdown()
    assert server.server_address[0] == "127.0.0.1"


def test_dienstdateien_vorhanden():
    basis = Path(__file__).resolve().parent.parent
    for datei in ("assistent-web.service", "web_einrichten.sh", "bt_empfaenger.sh"):
        assert (basis / datei).exists(), datei


def test_ausgabe_api(web, tmp_path):
    c, app, *_ = web
    c.anmelden()
    assert c("/api/ausgabe")[1] == {"pipewire": False}
    assert "PipeWire" in c("/api/ausgabe", {"name": "x"})[1]["fehler"]
    from assistent.audioweg import Audioweg
    from test_audioweg import KUECHE, FakeWelt

    cfg = _mischen(STANDARD, {"audio": {"system": "pipewire"}})
    cfg["daten_ordner"] = tmp_path
    welt = FakeWelt()
    app.audioweg = Audioweg(cfg, welt, schlafen=lambda s: None)
    j = c("/api/ausgabe")[1]
    assert j["pipewire"] and "Küchenbox" in [a["titel"] for a in j["ausgaben"]]
    assert c("/api/ausgabe", {"mac": KUECHE})[1]["ausgabe"] == "Küchenbox"
    assert c("/api/ausgabe", {"aktion": "suchen"})[1]["gefunden"][0]["name"] == "Neue Box"


def test_abgebrochene_verbindung_ohne_traceback(caplog):
    import logging
    from assistent.steuerung import RuhigerServer

    server = RuhigerServer.__new__(RuhigerServer)
    with caplog.at_level(logging.DEBUG, logger="assistent.steuerung"):
        try:
            raise BrokenPipeError(32, "Broken pipe")
        except BrokenPipeError:
            server.handle_error(None, ("127.0.0.1", 1))
        try:
            raise ValueError("echter Fehler")
        except ValueError:
            server.handle_error(None, ("127.0.0.1", 2))
    fehler = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(fehler) == 1 and "127.0.0.1" in fehler[0].getMessage()


def test_chat_zeigt_fremde_bilder(web):
    # Regression: Die Bilder der Bildersuche kamen im Chat an, aber die Content-Security-Policy erlaubte nur Bilder
    # vom Pi selbst (img-src 'self') – der Browser blendete sie still aus, in der App waren sie zu sehen
    c, *_ = web
    with urllib.request.urlopen(c.basis + "/", timeout=10) as r:
        csp = r.headers["Content-Security-Policy"]
    bilder = next(t for t in csp.split(";") if t.strip().startswith("img-src")).split()
    assert "https:" in bilder and "http:" in bilder
    assert "blob:" in bilder       # Vorschau der angehängten Bilder im Chat (URL.createObjectURL)
    assert "default-src 'self'" in csp and "connect-src 'self'" in csp      # sonst bleibt alles beim Pi


def _chat_logik(ausdruck: str):
    """Führt die reine Chat-Logik der Seite (chatLinks, chatGedaechtnisAb) mit node aus."""
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("node fehlt")
    seite = (Path(__file__).parent.parent / "assistent" / "web" / "seite.html").read_text(encoding="utf-8")
    logik = seite.split("// CHAT-LOGIK-ANFANG")[1].split("// CHAT-LOGIK-ENDE")[0]
    skript = logik + f"\nprocess.stdout.write(JSON.stringify({ausdruck}));"
    return json.loads(subprocess.run(["node", "-e", skript], capture_output=True, text=True, check=True,
                                     encoding="utf-8").stdout)


def test_chat_links_wie_in_der_app():
    teile = _chat_logik('chatLinks("Rezept: https://www.einfachbacken.de/rezepte/kuchen. Oder www.chefkoch.de!")')
    assert teile == [{"text": "Rezept: "},
                     {"text": "https://www.einfachbacken.de/rezepte/kuchen", "link": "https://www.einfachbacken.de/rezepte/kuchen"},
                     {"text": ". Oder "}, {"text": "www.chefkoch.de", "link": "https://www.chefkoch.de"}, {"text": "!"}]
    # Klammer gehört nur dazu, wenn im Link eine aufgeht
    assert _chat_logik('chatLinks("(siehe https://de.wikipedia.org/wiki/Kuchen_(Gebaeck))")')[1]["link"] == \
        "https://de.wikipedia.org/wiki/Kuchen_(Gebaeck)"
    assert _chat_logik('chatLinks("(https://example.org)")')[1]["link"] == "https://example.org"
    assert _chat_logik('chatLinks("kein Link, nur http://")') == [{"text": "kein Link, nur http://"}]


def test_chat_gedaechtnisbalken_wie_in_der_app():
    runden = "[{ok: true}, {ok: true}, {ok: false}, {ok: true}]"
    assert _chat_logik(f"chatGedaechtnisAb({runden}, 2, 1000, 0)") == 1      # 2 fertige Runden: ab der zweiten
    assert _chat_logik(f"chatGedaechtnisAb({runden}, 9, 1000, 0)") == 0
    assert _chat_logik(f"chatGedaechtnisAb({runden}, 2, 1000, 1000)") is None  # abgelaufen
    assert _chat_logik(f"chatGedaechtnisAb({runden}, 0, 1000, 0)") is None    # vergessen


def test_chat_punkte_bis_zum_ersten_zeichen():
    # Regression: Die Antwort fing mit Zeilenumbrüchen an – die Blase galt als nicht leer, das „…“ verschwand und
    # die Blase wurde immer höher, bevor ein Buchstabe zu sehen war
    assert _chat_logik(r'chatAnzeige("\n\n  ")') == ""
    assert _chat_logik(r'chatAnzeige("\n\nMorgen\n wird es")') == "Morgen\n wird es"
    seite = (Path(__file__).parent.parent / "assistent" / "web" / "seite.html").read_text(encoding="utf-8")
    assert "chatText(text, chatAnzeige(gesammelt))" in seite
    # Drei Punkte stehen immer da (nur unsichtbar, bis sie dran sind) – die Blase ändert ihre Größe nicht
    assert 'className: "punkte"' in seite and "@keyframes punkt3" in seite
    assert ".blase.tippt .text:empty + .punkte { display: inline; }" in seite


def test_chat_anhaenge_endung_und_bildvorschau():
    assert _chat_logik('["Plan.pdf", "a.b.TXT", "ohne", "Tabelle.xlsx", "x.sehrlangeendung", "foto.JPG"].map(chatEndung)') == \
        ["PDF", "TXT", "DATEI", "XLSX", "DATEI", "JPG"]
    # Bildvorschau nur für die Typen, die der Pi ans Modell weitergibt; ohne Typ entscheidet die Endung
    assert _chat_logik('[["a.png", "image/png"], ["b.jpg", "image/jpeg"], ["c.heic", "image/heic"], ["d.svg", "image/svg+xml"], '
                       '["e.webp", ""], ["f.pdf", "application/pdf"], ["g.gif", "image/gif"]].map(([n, t]) => chatIstBild(n, t))') == \
        [True, True, False, False, True, False, True]


def test_chat_anhaenge_grenzen_wie_auf_dem_pi():
    from assistent import anhaenge

    assert _chat_logik("[CHAT_MAX_ANHAENGE, CHAT_MAX_DATEI, CHAT_MAX_GESAMT]") == \
        [anhaenge.MAX_ANHAENGE, anhaenge.MAX_DATEI_BYTES, anhaenge.MAX_GESAMT_BYTES]
    # Zu große, leere und überzählige Dateien werden mit Grund abgelehnt, die anderen kommen dazu
    erg = _chat_logik('chatAnhaengePruefen([{name: "alt", size: 30000000}], '
                      '[{name: "a", size: 1000}, {name: "riesig", size: 60000000}, {name: "leer", size: 0}, {name: "b", size: 25000000}])')
    assert [d["name"] for d in erg["ok"]] == ["a"]
    assert erg["abgelehnt"] == ["riesig ist zu groß (höchstens 50 MB je Datei)", "leer ist leer",
                                "b passt nicht mehr dazu (zusammen höchstens 50 MB)"]
    viele = _chat_logik('chatAnhaengePruefen([], Array.from({length: 10}, (_, i) => ({name: "d" + i, size: 10})))')
    assert len(viele["ok"]) == 8 and viele["abgelehnt"] == ["d8 ist zu viel (höchstens 8 Anhänge)",
                                                              "d9 ist zu viel (höchstens 8 Anhänge)"]


def test_chat_seite_hat_plus_vorschau_und_text_bleibt_lesbar():
    seite = (Path(__file__).parent.parent / "assistent" / "web" / "seite.html").read_text(encoding="utf-8")
    assert 'id="chatdatei" multiple hidden' in seite and 'id="chatplus"' in seite and 'id="chatanhaenge"' in seite
    # Das Plus sitzt im Feld; der Text endet davor (Platz rechts), nichts verschwindet darunter
    assert re.search(r"#chatform input\[type=text\] \{[^}]*padding-right: 44px", seite)
    assert re.search(r"\.chatplus \{[^}]*position: absolute", seite)
    # Antippen der Vorschau entfernt den Anhang, gesendet wird auch ohne Text
    assert "chatAnhang.splice(i, 1)" in seite and "if (!frage && !dateien.length) return;" in seite
    assert "...(anhaenge.length ? { anhaenge } : {})" in seite


def test_werkzeuge_reiter(web):
    """Reiter „Werkzeuge“: Liste kommt aus `python -m assistent --werkzeuge` (eigener Prozess)."""
    c, app, _, _ = web
    assert c("/api/werkzeuge")[0] == 401
    c.anmelden()
    aufrufe = []

    def run(befehl, timeout=20):
        aufrufe.append(befehl)
        return 0, 'WARNING irgendwas\n{"gehirn": "lokal", "werkzeuge": [{"name": "wetter"}]}\n'

    app.run = run
    code, j = c("/api/werkzeuge")
    assert code == 200 and j["werkzeuge"] == [{"name": "wetter"}] and aufrufe[0][-1] == "--werkzeuge"
    app.run = lambda befehl, timeout=20: (1, "Traceback: kaputt")
    assert "kaputt" in c("/api/werkzeuge")[1]["fehler"]
    _, seite = c("/")
    assert 'data-ziel="werkzeuge"' in seite and 'id="werkzeuge"' in seite
