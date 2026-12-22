"""Steuer-Schnittstelle: Endpunkte für die Handy-App (/fragen, /einkauf, /hoeren)."""
from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
import wave

import numpy as np
import pytest

from assistent import steuerung
from assistent.config import STANDARD, _mischen
from assistent.einkauf import Einkaufsliste, LokaleListe
from assistent.gehirn import APP_HINWEIS, BESTAETIGUNG_SPRACHE, BESTAETIGUNG_TON, GehirnBasis
from assistent.werkzeuge import Werkzeuge


# ---------------------------------------------------------------- Fakes

class FakeStimme:
    def __init__(self):
        self.gesagt = []

    def beschaeftigt(self):
        return False

    def sagen(self, t):
        self.gesagt.append(t)


class FakeGehirn:
    """Streamt feste Stücke; merkt sich Fragen und ob abgebrochen wurde."""

    def __init__(self, stuecke=("Morgen ", "bewölkt, ", "4 bis 9 Grad."), fehler=None):
        self.stuecke, self.fehler = list(stuecke), fehler
        self.fragen_gestellt = []
        self.anhaenge = []
        self.abgebrochen = False

    def gedaechtnis(self):
        return {"runden": len(self.fragen_gestellt), "rest_s": 300}

    def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, anhang=None, bei_videos=None):
        self.fragen_gestellt.append(text)
        if anhang is not None:
            self.anhaenge.append(anhang)
        if self.fehler:
            raise self.fehler
        gesendet = []
        for s in self.stuecke:
            if abbruch is not None and abbruch.is_set():
                self.abgebrochen = True
                break
            bei_text(s)
            gesendet.append(s)
        return "".join(gesendet)


class FakeSTT:
    def __init__(self, text="Milch und Eier", fehler=None):
        self.text, self.fehler, self.bekommen = text, fehler, []

    def transkribieren(self, pcm):
        self.bekommen.append(pcm)
        if self.fehler:
            raise self.fehler
        return self.text


class FakeWerkzeuge:
    def __init__(self, liste):
        self.liste = liste

    def einkaufsliste(self):
        if isinstance(self.liste, Exception):
            raise self.liste
        return self.liste


def _assistent(tmp_path, gehirn=None, stt=None, liste=None):
    class A:
        zustand = "bereit"
        cfg = _mischen(STANDARD, {"assistent": {"name": "Alexa"}})
        stimme = FakeStimme()
        werkzeuge = FakeWerkzeuge(liste if liste is not None
                                  else Einkaufsliste(LokaleListe(tmp_path / "einkaufsliste.json")))
        _app_gehirn = gehirn or FakeGehirn()

    A.gehirn = FakeGehirn(("Wohnzimmer",))   # das Gehirn fürs Wohnzimmer – darf die App nie benutzen
    A.stt = stt or FakeSTT()
    return A


@pytest.fixture
def server():
    gestartet = []

    def starten(a):
        s = steuerung.steuerung_starten(a, 0)
        gestartet.append(s)
        return f"http://127.0.0.1:{s.server_port}"

    yield starten
    for s in gestartet:
        s.shutdown()


def _post(url, daten=None, roh=None):
    req = urllib.request.Request(url, data=roh if roh is not None else json.dumps(daten).encode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read().decode()


def _ereignisse(roh: str) -> list[tuple[str, dict]]:
    aus = []
    for block in roh.strip().split("\n\n"):
        zeilen = dict(z.split(": ", 1) for z in block.splitlines())
        aus.append((zeilen["event"], json.loads(zeilen["data"])))
    return aus


def _wav(sekunden=0.5, rate=16000, kanaele=1) -> bytes:
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.zeros(int(sekunden * rate) * kanaele, dtype="<i2").tobytes())
    return puffer.getvalue()


# ---------------------------------------------------------------- /fragen

def test_fragen_streamt_stuecke_und_fertig(tmp_path, server):
    a = _assistent(tmp_path)
    status, typ, roh = _post(server(a) + "/fragen", {"text": "Wie wird das Wetter morgen?"})
    assert status == 200 and typ.startswith("text/event-stream")
    assert _ereignisse(roh) == [("text", {"text": "Morgen "}), ("text", {"text": "bewölkt, "}),
                                ("text", {"text": "4 bis 9 Grad."}),
                                ("fertig", {"antwort": "Morgen bewölkt, 4 bis 9 Grad.", "gedaechtnis": {"runden": 1, "rest_s": 300}})]
    assert a._app_gehirn.fragen_gestellt == ["Wie wird das Wetter morgen?"]
    assert a.gehirn.fragen_gestellt == []          # eigener Verlauf: Wohnzimmer-Gehirn unberührt
    assert a.stimme.gesagt == []                   # ohne „laut“ bleibt das Wohnzimmer still


def test_fragen_laut_spricht_im_wohnzimmer(tmp_path, server):
    a = _assistent(tmp_path, FakeGehirn(("Das Licht ist an. ", "Sonst noch was?")))
    status, _, roh = _post(server(a) + "/fragen", {"text": "Licht an", "laut": True})
    assert status == 200 and _ereignisse(roh)[-1][0] == "fertig"
    assert "".join(a.stimme.gesagt).replace(" ", "") == "DasLichtistan.Sonstnochwas?"


def test_fragen_ohne_text(tmp_path, server):
    a = _assistent(tmp_path)
    assert _post(server(a) + "/fragen", {"text": "  "})[0] == 400
    assert _post(server(a) + "/fragen", roh=b"[1, 2]")[0] == 400
    assert a._app_gehirn.fragen_gestellt == []


def test_fragen_leere_antwort_wird_erledigt(tmp_path):
    a = _assistent(tmp_path, FakeGehirn(()))
    ereignisse = []
    steuerung.fragen(a, "Licht aus", False, lambda e, d: ereignisse.append((e, d)))
    assert ereignisse == [("text", {"text": "Erledigt."}), ("fertig", {"antwort": "Erledigt.", "gedaechtnis": {"runden": 1, "rest_s": 300}})]


def test_fragen_fehler_als_ereignis(tmp_path):
    a = _assistent(tmp_path, FakeGehirn(fehler=RuntimeError("Server weg")))
    a._fehlertext = staticmethod(lambda e: "Bitte prüfe LOKAL_API_KEY in der Datei punkt e n v.")
    ereignisse = []
    steuerung.fragen(a, "Hallo", False, lambda e, d: ereignisse.append((e, d)))
    assert ereignisse == [("fehler", {"fehler": "Bitte prüfe LOKAL_API_KEY in der Datei .env."})]


def test_app_legt_auf_gehirn_bricht_ab(tmp_path):
    a = _assistent(tmp_path, FakeGehirn(("eins ", "zwei ", "drei")))
    ereignisse = []

    def senden(e, d):
        ereignisse.append((e, d))
        raise BrokenPipeError(32, "Broken pipe")

    steuerung.fragen(a, "Erzähl was", False, senden)
    assert ereignisse == [("text", {"text": "eins "})]   # danach nichts mehr, auch kein „fertig“
    assert a._app_gehirn.abgebrochen


def test_app_gehirn_eigenes_und_nur_einmal(tmp_path, monkeypatch):
    import assistent.gehirn as gehirn_modul

    erstellt = []

    def erstellen(cfg, werkzeuge):
        g = GehirnBasis(cfg, werkzeuge, cfg["claude"], websuche=False)
        erstellt.append(g)
        return g

    monkeypatch.setattr(gehirn_modul, "gehirn_erstellen", erstellen)
    a = _assistent(tmp_path)
    del a._app_gehirn
    g = steuerung.app_gehirn(a)
    assert g.app and g is not a.gehirn and steuerung.app_gehirn(a) is g and len(erstellt) == 1


def test_app_modus_im_systemprompt(tmp_path):
    c = _mischen(STANDARD, {"homeassistant": {"url": "http://ha:8123", "token": "x", "bestaetigung": "ton"}})
    c["daten_ordner"] = tmp_path
    c["basis_ordner"] = tmp_path
    g = GehirnBasis(c, Werkzeuge(c, ansage=print), c["claude"], websuche=False)
    fest = g._system_texte()[0]
    assert BESTAETIGUNG_TON.strip() in fest and APP_HINWEIS not in fest and g._mit_ton()
    g.app = True
    fest = g._system_texte()[0]
    # In der App gibt es keinen Bestätigungston: Aktionen in Worten bestätigen
    assert APP_HINWEIS in fest and BESTAETIGUNG_SPRACHE.strip() in fest and not g._mit_ton()


# ---------------------------------------------------------------- /einkauf

def test_einkauf_lesen_und_aendern(tmp_path, server):
    a = _assistent(tmp_path)
    url = server(a) + "/einkauf"
    with urllib.request.urlopen(url) as r:
        assert json.loads(r.read()) == {"artikel": [], "erledigt": []}
    status, _, roh = _post(url, {"hinzufuegen": ["milch", "Eier", "Tomatenmark"]})
    d = json.loads(roh)
    assert status == 200 and d["hinzugefuegt"] == ["Milch", "Eier", "Tomatenmark"]
    assert d["artikel"] == ["Milch", "Eier", "Tomatenmark"]
    status, _, roh = _post(url, {"entfernen": ["Eier"], "hinzufuegen": "Milch"})
    d = json.loads(roh)
    assert d["entfernt"] == ["Eier"] and d["stand_schon_drauf"] == ["Milch"]
    assert d["artikel"] == ["Milch", "Tomatenmark"] and d["erledigt"] == ["Eier"]   # abgehakt bleibt als erledigt
    with urllib.request.urlopen(url) as r:
        assert json.loads(r.read()) == {"artikel": ["Milch", "Tomatenmark"], "erledigt": ["Eier"]}


def test_einkauf_zuruecklegen_und_ganz_loeschen(tmp_path, server):
    a = _assistent(tmp_path)
    url = server(a) + "/einkauf"
    _post(url, {"hinzufuegen": ["Milch", "Eier", "Brot"]})
    _post(url, {"entfernen": ["Milch", "Eier"]})
    # Zurücklegen = wieder hinzufügen: der erledigte Eintrag kommt zurück, kein zweiter entsteht
    d = json.loads(_post(url, {"hinzufuegen": ["milch"]})[2])
    assert d["hinzugefuegt"] == ["Milch"] and d["artikel"] == ["Milch", "Brot"] and d["erledigt"] == ["Eier"]
    # ✕: ganz weg; offen abgehakt und gleich gelöscht (offline) trifft auch den offenen
    d = json.loads(_post(url, {"loeschen": ["Eier", "Brot", "Käse"]})[2])
    assert d["geloescht"] == ["Eier", "Brot"] and d["nicht_gefunden"] == ["Käse"]
    assert d["artikel"] == ["Milch"] and d["erledigt"] == []
    assert [e["artikel"] for e in json.loads((tmp_path / "einkaufsliste.json").read_text(encoding="utf-8"))] == ["Milch"]


def test_einkauf_entfernt_nur_genau(tmp_path, server):
    """Regression: Beim Abgleich darf ein schon gelöschtes „Tomaten“ nicht „Tomatenmark“ treffen."""
    a = _assistent(tmp_path)
    url = server(a) + "/einkauf"
    _post(url, {"hinzufuegen": ["Tomatenmark", "Basilikum"]})
    d = json.loads(_post(url, {"entfernen": ["Tomaten", "basilikum"]})[2])
    assert d["entfernt"] == ["Basilikum"] and d["nicht_gefunden"] == ["Tomaten"]
    assert d["artikel"] == ["Tomatenmark"]
    # Die Sprache bleibt unscharf
    assert Einkaufsliste(LokaleListe(tmp_path / "einkaufsliste.json")).entfernen(["Tomaten"])["entfernt"] == \
        ["Tomatenmark"]


def test_einkauf_lange_url_laesst_sich_abhaken(tmp_path, server):
    """Regression: Einträge wurden auf 100 Zeichen gekürzt. Eine längere URL (z. B. per Home Assistant angelegt) kam
    beim Abhaken verstümmelt an, passte nicht mehr und sprang in der App sofort zurück auf „unerledigt“."""
    a = _assistent(tmp_path)
    url = server(a) + "/einkauf"
    link = "https://www.chefkoch.de/rezepte/1234567890123456/Suaasat-groenlaendische-Suppe-mit-Fleisch-und-Graupen.html?utm_source=app&portion=4"
    assert len(link) > 100
    LokaleListe(tmp_path / "einkaufsliste.json").hinzufuegen(link)
    d = json.loads(_post(url, {"entfernen": [link]})[2])
    assert d["entfernt"] == [link] and d["nicht_gefunden"] == [] and d["artikel"] == []
    # Über die App hinzugefügt: ganz und klein geschrieben, sonst ließe sich der Link nicht mehr öffnen
    d = json.loads(_post(url, {"hinzufuegen": [link, "www.beispiel.de/rezept"]})[2])
    assert d["artikel"] == [link, "www.beispiel.de/rezept"]
    d = json.loads(_post(url, {"entfernen": [link]})[2])
    assert d["artikel"] == ["www.beispiel.de/rezept"]


def test_einkauf_begrenzt_und_ignoriert_unsinn(tmp_path, server):
    a = _assistent(tmp_path)
    url = server(a) + "/einkauf"
    d = json.loads(_post(url, {"hinzufuegen": [f"Artikel {i}" for i in range(80)] + [""], "entfernen": 5})[2])
    assert len(d["hinzugefuegt"]) == steuerung.MAX_ARTIKEL and d["entfernt"] == []


def test_einkauf_nicht_erreichbar(tmp_path, server):
    a = _assistent(tmp_path, liste=RuntimeError("HA weg"))
    url = server(a) + "/einkauf"
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(url)
    assert e.value.code == 502
    assert _post(url, {"hinzufuegen": ["Milch"]})[0] == 502


# ---------------------------------------------------------------- /hoeren

def test_hoeren_erkennt_mit_eingestelltem_dienst(tmp_path, server):
    a = _assistent(tmp_path)
    status, _, roh = _post(server(a) + "/hoeren", roh=_wav(0.5))
    assert status == 200 and json.loads(roh) == {"text": "Milch und Eier"}
    pcm = a.stt.bekommen[0]
    assert pcm.dtype == np.int16 and len(pcm) == 8000


@pytest.mark.parametrize("roh, meldung", [
    (_wav(0.5, rate=8000), "16 kHz"),
    (_wav(0.5, kanaele=2), "16 kHz"),
    (b"RIFF kaputt", "keine gültige WAV"),
    (_wav(0), "leer"),
])
def test_hoeren_lehnt_falsches_format_ab(tmp_path, server, roh, meldung):
    a = _assistent(tmp_path)
    status, _, antwort = _post(server(a) + "/hoeren", roh=roh)
    assert status == 400 and meldung in json.loads(antwort)["fehler"]
    assert a.stt.bekommen == []


def test_hoeren_zu_gross_und_dienst_weg(tmp_path, server, monkeypatch):
    monkeypatch.setattr(steuerung, "MAX_AUDIO_BYTES", 1000)
    a = _assistent(tmp_path, stt=FakeSTT(fehler=RuntimeError("Groq weg")))
    url = server(a) + "/hoeren"
    assert _post(url, roh=_wav(0.1))[0] == 413        # 3200 Bytes > 1000
    monkeypatch.setattr(steuerung, "MAX_AUDIO_BYTES", 2_000_000)
    assert _post(url, roh=_wav(0.1))[0] == 502


def test_einkauf_und_fragen_parallel(tmp_path, server):
    """Eine laufende Frage blockiert die Einkaufsliste nicht (eigene Threads)."""
    halt = threading.Event()

    class LangsamesGehirn(FakeGehirn):
        def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, bei_videos=None):
            halt.wait(5)
            return super().fragen(text, bei_text, abbruch)

    a = _assistent(tmp_path, LangsamesGehirn())
    basis = server(a)
    t = threading.Thread(target=_post, args=(basis + "/fragen", {"text": "Hallo"}))
    t.start()
    with urllib.request.urlopen(basis + "/einkauf", timeout=3) as r:
        assert r.status == 200
    halt.set()
    t.join(5)


def test_notizen_gleichzeitig_aus_wohnzimmer_und_app(tmp_path):
    """Zwei Gehirne teilen die Werkzeuge: gleichzeitiges Merken darf keine Notiz verlieren."""
    c = _mischen(STANDARD, {})
    c["daten_ordner"] = tmp_path
    w = Werkzeuge(c, ansage=print)
    faeden = [threading.Thread(target=w._w_notiz_merken, args=(f"Notiz {i}",)) for i in range(30)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join()
    assert sorted(w.notizen()) == sorted(f"Notiz {i}" for i in range(30))


def test_vergessen_nur_fuer_die_app(tmp_path, server):
    class MitGedaechtnis(FakeGehirn):
        vergessen_aufgerufen = 0

        def vergessen(self):
            self.vergessen_aufgerufen += 1

    a = _assistent(tmp_path, MitGedaechtnis())
    a.gehirn = MitGedaechtnis()
    url = server(a) + "/vergessen"
    assert _post(url, {})[0] == 200
    assert a._app_gehirn.vergessen_aufgerufen == 1 and a.gehirn.vergessen_aufgerufen == 0   # Wohnzimmer bleibt
    del a._app_gehirn
    assert _post(url, {})[0] == 200                     # noch kein App-Gehirn: kein Fehler


# ---------------------------------------------------------------- /appstatus (Statuskarte der App)

class StatusWerkzeuge(FakeWerkzeuge):
    def __init__(self, cfg, ha_antwort=None, wahl=None):
        super().__init__(None)
        self.cfg, self.ha_aktiv, self.ha_antwort = cfg, ha_antwort is not None, ha_antwort
        self.ha_aufrufe = 0
        self.timer = {}
        wahl = wahl or {}

        class Weg:
            def gewaehlt(self):
                return wahl

        self.audioweg = Weg()

    def _ha(self, methode, pfad):
        self.ha_aufrufe += 1
        return self.ha_antwort


def test_appstatus_lautstaerke_ausgabe_timer(tmp_path, server):
    import time

    a = _assistent(tmp_path)
    a.cfg = _mischen(STANDARD, {"assistent": {"name": "Alexa"}, "audio": {"system": "pipewire"}})

    class Lautsprecher:
        lautstaerke = 35

    a.lautsprecher = Lautsprecher()
    a.werkzeuge = StatusWerkzeuge(a.cfg, wahl={"typ": "bluetooth", "titel": "Soundcore Boom 2"})
    a.werkzeuge.timer = {"Nudeln": (time.time() + 707, None, "", []), "Licht aus": (time.time() + 60, None, "", [{}])}
    with urllib.request.urlopen(server(a) + "/appstatus") as r:
        z = json.loads(r.read())
    assert z["zustand"] == "bereit" and z["lautstaerke"] == 35 and z["ausgabe"] == "Soundcore Boom 2"
    assert [t["name"] for t in z["timer"]] == ["Licht aus", "Nudeln"]          # nach Ablaufzeit
    assert 700 <= z["timer"][1]["rest_s"] <= 707 and z["timer"][0]["aktion"] and not z["timer"][1]["aktion"]
    assert z["strom_kw"] is None                                                   # kein Zählersensor eingerichtet


def test_strom_kw_umrechnen():
    cfg = _mischen(STANDARD, {"strom": {"zaehler_sensor": "sensor.zaehler", "vorzeichen": "bezug_positiv"}})
    w = StatusWerkzeuge(cfg, {"state": "-2300", "attributes": {"unit_of_measurement": "W"}})
    assert steuerung.strom_kw(w) == -2.3                # Einspeisung negativ
    w.ha_antwort = {"state": "0.4", "attributes": {"unit_of_measurement": "kW"}}
    assert steuerung.strom_kw(w) == 0.4                 # Bezug positiv
    w.cfg["strom"]["vorzeichen"] = "einspeisung_positiv"    # Zähler meldet Einspeisung positiv → gedreht
    assert steuerung.strom_kw(w) == -0.4
    w.cfg["strom"]["zaehler_sensor"] = ""
    assert steuerung.strom_kw(w) is None


def test_strom_cache_blockiert_nicht_und_fragt_selten():
    """Regression-Schutz: Die App fragt alle paar Sekunden – Home Assistant höchstens einmal pro Minute,
    und eine langsame Antwort darf den Status nicht aufhalten."""
    uhr = [0.0]
    frei = threading.Event()
    aufrufe = []

    def lesen():
        aufrufe.append(1)
        frei.wait(5)
        return 2.3

    c = steuerung.StromCache(lesen, zeit=lambda: uhr[0])
    assert c.holen() is None                   # erster Abruf: läuft im Hintergrund, sofort zurück
    assert c.holen() is None and len(aufrufe) <= 1
    frei.set()
    for _ in range(50):
        if c.wert is not None:
            break
        threading.Event().wait(0.02)
    assert c.holen() == 2.3 and len(aufrufe) == 1
    uhr[0] += steuerung.STROM_CACHE_S - 1
    assert c.holen() == 2.3 and len(aufrufe) == 1
    uhr[0] += 2
    c.holen()
    for _ in range(50):
        if len(aufrufe) == 2:
            break
        threading.Event().wait(0.02)
    assert len(aufrufe) == 2


def test_strom_cache_fehler_gibt_none():
    def kaputt():
        raise RuntimeError("HA weg")

    c = steuerung.StromCache(kaputt, zeit=lambda: 0.0)
    c.holen()
    for _ in range(50):
        if not c._laeuft:
            break
        threading.Event().wait(0.02)
    assert c.holen() is None


def test_strom_kw_aus_der_einstellung(tmp_path, server):
    """Die Statuskarte liest immer strom.zaehler_sensor (im Webinterface einstellbar), ein Wunsch der App zählt nicht."""
    cfg = _mischen(STANDARD, {"strom": {"zaehler_sensor": "sensor.zahler_411_kpl_leistung"}})
    w = StatusWerkzeuge(cfg, {})
    gelesen = []
    w._ha = lambda methode, pfad: gelesen.append(pfad) or {"state": "-1200", "attributes": {}}
    a = _assistent(tmp_path)
    a.werkzeuge = w
    basis = server(a)
    with urllib.request.urlopen(basis + "/appstatus?strom_sensor=sensor.anderer") as r:
        z = json.loads(r.read())
    # erster Abruf wartet kurz, damit die App gleich einen Wert hat
    assert z["strom_kw"] == -1.2 and "strom_sensor" not in z
    assert gelesen == ["/api/states/sensor.zahler_411_kpl_leistung"]


# ---------------------------------------------------------------- Kacheln, Licht umschalten, Sprachausgabe „Remote“

def test_kachel_bekommt_hinweis_keine_rueckfragen(tmp_path):
    a = _assistent(tmp_path)
    steuerung.fragen(a, "Mach alle Lichter aus.", False, lambda e, d: None, kachel=True)
    steuerung.fragen(a, "Wie spät ist es?", False, lambda e, d: None)
    mit, ohne = a._app_gehirn.fragen_gestellt
    assert mit.startswith("Mach alle Lichter aus.") and "keine Rückfragen" in mit
    assert ohne == "Wie spät ist es?"


class HaLicht(FakeWerkzeuge):
    """Ein Licht in Home Assistant, das auf turn_on/turn_off reagiert."""

    def __init__(self, zustand="on", helligkeit=153, domains=("light", "switch")):
        super().__init__(None)
        self.cfg = _mischen(STANDARD, {"homeassistant": {"erlaubte_domains": list(domains)}})
        self.ha_aktiv = True
        self.zustand, self.helligkeit, self.aufrufe = zustand, helligkeit, []

    def _ha(self, methode, pfad, json=None):
        self.aufrufe.append((methode, pfad, json))
        if methode == "POST":
            self.zustand = "off" if pfad.endswith("turn_off") else "on"
            return []
        attrs = {"brightness": self.helligkeit} if self.zustand == "on" else {}
        return {"state": self.zustand, "attributes": attrs}

    def _alle_geraete(self):
        return [{"entity_id": "light.wohnzimmer", "name": "Wohnzimmer", "bereich": "Wohnzimmer"},
                {"entity_id": "switch.kaffee", "name": "Kaffeemaschine", "bereich": "Küche"},
                {"entity_id": "sensor.temperatur", "name": "Temperatur", "bereich": ""}]


def test_licht_an_wird_aus_aus_wird_an_ohne_helligkeit():
    w = HaLicht("on")
    assert steuerung.umschalten(w, "light.wohnzimmer") == {"entity": "light.wohnzimmer", "zustand": "off", "helligkeit": None}
    assert ("POST", "/api/services/light/turn_off", {"entity_id": "light.wohnzimmer"}) in w.aufrufe
    w.aufrufe.clear()
    e = steuerung.umschalten(w, " Light.Wohnzimmer ")
    # an ohne brightness/brightness_pct: Hue/HA nimmt die zuletzt eingestellte Helligkeit
    assert ("POST", "/api/services/light/turn_on", {"entity_id": "light.wohnzimmer"}) in w.aufrufe
    assert e == {"entity": "light.wohnzimmer", "zustand": "on", "helligkeit": 60}


def test_umschalten_nur_lichter_und_schalter():
    for falsch in ("lock.haustuer", "light.", "light.a/../../x", "cover.rollladen"):
        with pytest.raises(ValueError):
            steuerung.umschalten(HaLicht(), falsch)
    with pytest.raises(ValueError):
        steuerung.umschalten(HaLicht(domains=("light",)), "switch.kaffee")   # Domain nicht freigegeben


def test_schalten_und_geraete_ueber_http(tmp_path, server):
    a = _assistent(tmp_path)
    a.werkzeuge = HaLicht("off")
    basis = server(a)
    status, _, roh = _post(basis + "/schalten", {"entity": "light.wohnzimmer"})
    assert status == 200 and json.loads(roh)["zustand"] == "on"
    assert _post(basis + "/schalten", {"entity": "lock.haustuer"})[0] == 400
    with urllib.request.urlopen(basis + "/geraete") as r:
        g = json.loads(r.read())["geraete"]
    assert [x["entity"] for x in g] == ["switch.kaffee", "light.wohnzimmer"]       # nach Raum sortiert, kein Sensor
    with urllib.request.urlopen(basis + "/appstatus?geraete=light.wohnzimmer,lock.haustuer") as r:
        z = json.loads(r.read())
    assert z["geraete"] == {"light.wohnzimmer": {"zustand": "on", "helligkeit": 60}}


def test_sprechen_liefert_wav_der_eingestellten_stimme(tmp_path, server):
    class FakeTts:
        rate = 22050
        gesagt = []

        def synthetisieren(self, text):
            self.gesagt.append(text)
            return np.full(2205, 0.5, dtype=np.float32)

    a = _assistent(tmp_path)
    a.tts = FakeTts()
    req = urllib.request.Request(server(a) + "/sprechen", data=json.dumps({"text": "Es ist 14:30 Uhr."}).encode())
    with urllib.request.urlopen(req) as r:
        assert r.headers["Content-Type"] == "audio/wav"
        roh = r.read()
    with wave.open(io.BytesIO(roh)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (22050, 1, 2205)
    assert "14:30" not in a.tts.gesagt[0]        # wie im Wohnzimmer: fuer_sprache macht Wörter aus Uhrzeiten
    assert _post(server(a) + "/sprechen", {"text": " "})[0] == 400
    # Nur ein Emoji (Log 22.12.2026, 1:59): kurze Stille statt Fehler, die Stimme wird gar nicht gefragt
    a.tts.synthetisieren = lambda text: pytest.fail(f"nichts zu sprechen, kam aber an: {text!r}")
    req = urllib.request.Request(server(a) + "/sprechen", data=json.dumps({"text": "😅"}).encode())
    with urllib.request.urlopen(req) as r, wave.open(io.BytesIO(r.read())) as w:
        assert r.status == 200 and 0 < w.getnframes() < 22050 // 10


def test_einkauf_aenderung_steht_im_log(tmp_path, server, caplog):
    import logging

    caplog.set_level(logging.INFO)
    a = _assistent(tmp_path)
    url = server(a) + "/einkauf"
    _post(url, {"hinzufuegen": ["Milch"], "entfernen": ["Brot"]})
    assert "Einkaufsliste (App): hinzugefügt ['Milch'], nicht gefunden ['Brot']" in caplog.text
