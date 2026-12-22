"""Timer: mehrere gleichzeitig, Löschen über die Dauer, Timer auf dem Handy, Klingeldauer (Punkt 10)."""
from __future__ import annotations

import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from assistent import steuerung, timerliste
from assistent.config import STANDARD, _mischen
from assistent.gehirn import GehirnBasis
from assistent.werkzeuge import Werkzeuge


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {})
    c["daten_ordner"] = tmp_path
    c["stimmen_ordner"] = tmp_path
    return c


@pytest.fixture
def w(cfg):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    yield w
    w.ausfuehren("timer_loeschen", {"name": "alle"})


# ---------------------------------------------------------------- Auswahl (gemeinsam für Pi und Handy)

def _t(name, dauer, rest, tid=None):
    return {"id": tid or name, "name": name, "dauer_s": dauer, "ende": time.time() + rest}


def test_dauer_aus_dem_namen():
    assert timerliste.dauer_aus_text("10-Minuten-Timer") == 600
    assert timerliste.dauer_aus_text("Timer 1,5 Stunden") == 5400
    assert timerliste.dauer_aus_text("90 Sekunden") == 90
    assert timerliste.dauer_aus_text("Nudeln") is None


def test_auswahl_ueber_dauer_name_oder_einzigen():
    liste = [_t("Timer", 600, 300), _t("Timer 20 Minuten", 1200, 1195)]
    assert [t["name"] for t in timerliste.auswaehlen(liste, dauer_s=600)[0]] == ["Timer"]
    assert [t["name"] for t in timerliste.auswaehlen(liste, dauer_s=1205)[0]] == ["Timer 20 Minuten"]   # ±2 %
    assert [t["name"] for t in timerliste.auswaehlen(liste, "10-Minuten-Timer")[0]] == ["Timer"]
    assert [t["name"] for t in timerliste.auswaehlen(liste, "timer 20 minuten")[0]] == ["Timer 20 Minuten"]
    weg, fehler = timerliste.auswaehlen(liste, "Timer")       # genauer Name gewinnt
    assert [t["name"] for t in weg] == ["Timer"]
    weg, fehler = timerliste.auswaehlen(liste)                 # zwei laufen: nachfragen
    assert weg == [] and "Aktiv:" in fehler and "dauer_sekunden" in fehler
    weg, fehler = timerliste.auswaehlen(liste, dauer_s=300)    # gibt es nicht
    assert weg == [] and "5 Minuten" in fehler
    assert len(timerliste.auswaehlen(liste, "alle")[0]) == 2
    assert timerliste.auswaehlen([_t("Tee", 180, 100)], "den Timer")[0][0]["name"] == "Tee"
    assert timerliste.auswaehlen([], "Tee") == ([], "Keine Timer aktiv.")


def test_eindeutiger_name():
    assert timerliste.eindeutiger_name("", 600, []) == "Timer"
    assert timerliste.eindeutiger_name("Timer", 1200, ["timer"]) == "Timer 20 Minuten"
    assert timerliste.eindeutiger_name("Timer", 1200, ["Timer", "Timer 20 Minuten"]) == "Timer 20 Minuten 2"


# ---------------------------------------------------------------- Timer im Wohnzimmer

def test_zweiter_timer_ueberschreibt_den_ersten_nicht(w):
    """Regression: beide hießen „Timer“, der zweite ersetzte still den ersten."""
    w.ausfuehren("timer_stellen", {"sekunden": 600, "name": "Timer"})
    w.ausfuehren("timer_stellen", {"sekunden": 1200, "name": "Timer"})
    assert len(w.timer) == 2
    liste = w.ausfuehren("timer_auflisten", {})
    assert "10 Minuten" in liste and "20 Minuten" in liste


def test_beispiel_aus_der_todo_liste(w):
    """„Timer auf 10 Minuten“, später „Timer auf 20 Minuten“, dann „10-Minuten-Timer löschen“."""
    w.ausfuehren("timer_stellen", {"sekunden": 600, "name": "Timer"})
    w.timer["Timer"] = (w.timer["Timer"][0] - 300,) + w.timer["Timer"][1:]   # 5 Minuten später
    w.ausfuehren("timer_stellen", {"sekunden": 1200, "name": "Timer"})
    ergebnis = w.ausfuehren("timer_loeschen", {"dauer_sekunden": 600})
    assert "gelöscht" in ergebnis
    assert list(w.timer) == ["Timer 20 Minuten"]
    assert w.timer_dauer == {"Timer 20 Minuten": 1200.0}


def test_einzigen_timer_ohne_angabe_abbrechen(w):
    w.ausfuehren("timer_stellen", {"sekunden": 300, "name": "Pizza"})
    assert "gelöscht" in w.ausfuehren("timer_loeschen", {})
    assert not w.timer and not w.timer_dauer


def test_loeschen_ohne_timer_stoppt_das_klingeln(w):
    w.klingeln_stoppen = lambda: True
    assert w.ausfuehren("timer_loeschen", {"name": "Timer"}) == "Klingeln gestoppt."


def test_timer_loeschen_kennt_dauer_sekunden(w):
    d = next(x for x in w.definitionen() if x["name"] == "timer_loeschen")
    assert "dauer_sekunden" in d["input_schema"]["properties"]
    assert d["input_schema"]["required"] == []


# ---------------------------------------------------------------- Timer auf dem Handy

def test_handy_timer_stellen_und_loeschen():
    gemeldet = []
    ht = timerliste.HandyTimer([{"id": "a1", "name": "Timer", "dauer_s": 600, "rest_s": 300},
                                {"id": "", "name": "kaputt", "dauer_s": 60, "rest_s": 10},     # ohne id: weg
                                "Unsinn"], 600, gemeldet.append)
    assert [t["id"] for t in ht.timer] == ["a1"]
    ergebnis = ht.ausfuehren("timer_stellen", {"sekunden": 1200, "name": "Timer"})
    assert "auf dem Handy gestellt" in ergebnis
    neu = gemeldet[-1]["stellen"]
    assert neu["name"] == "Timer 20 Minuten" and neu["dauer_s"] == 1200 and neu["klingeln_s"] == 600 and neu["id"]
    assert "Timer 20 Minuten" in ht.kontext()
    ergebnis = ht.ausfuehren("timer_loeschen", {"name": "10 Minuten Timer"})
    assert gemeldet[-1] == {"loeschen": ["a1"]}
    assert "gelöscht" in ergebnis and [t["name"] for t in ht.timer] == ["Timer 20 Minuten"]
    assert ht.ausfuehren("timer_stellen", {"sekunden": 0, "name": "x"}).startswith("Ungültige Zeit")
    assert len(gemeldet) == 2


def test_handy_timer_feld_lesen():
    assert timerliste.handy_timer_lesen(None) is None
    assert timerliste.handy_timer_lesen([]) == []
    assert timerliste.handy_timer_lesen('[{"id": "x"}]') == [{"id": "x"}]
    assert timerliste.handy_timer_lesen({"id": "x"}) is None


def test_app_gehirn_stellt_timer_auf_dem_handy(cfg):
    """Mit handy_timer gehen die Timer-Werkzeuge ans Handy; der Pi stellt keinen eigenen Timer."""
    werkzeuge = Werkzeuge(cfg, ansage=lambda t: None)
    g = GehirnBasis(cfg, werkzeuge, cfg["claude"], websuche=False)
    g.app = True
    gemeldet = []
    g._handy_timer = timerliste.HandyTimer([], 30, gemeldet.append)
    assert "Handy" in g._ausfuehren("timer_stellen", {"sekunden": 60, "name": "Ei"})
    assert not werkzeuge.timer and gemeldet[0]["stellen"]["klingeln_s"] == 30
    assert "Laufende Timer auf dem Handy: Ei" in g._kontext()
    g._handy_timer = None
    assert "gestellt" in g._ausfuehren("timer_stellen", {"sekunden": 60, "name": "Ei"})
    assert "Ei" in werkzeuge.timer
    werkzeuge.ausfuehren("timer_loeschen", {"name": "alle"})


class _TimerGehirn:
    """Ruft wie ein Modell timer_stellen auf – über den HandyTimer, den steuerung.fragen mitgibt."""

    def __init__(self):
        self.bekommen = "nicht aufgerufen"

    def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, handy_timer=None, bei_videos=None):
        self.bekommen = handy_timer
        if handy_timer is not None:
            handy_timer.ausfuehren("timer_stellen", {"sekunden": 600, "name": "Tee"})
        bei_text("Erledigt.")
        return "Erledigt."


def test_fragen_mit_handy_timer_schickt_ereignis(cfg):
    class A:
        pass

    a = A()
    a.cfg = _mischen(STANDARD, {"timer": {"klingeldauer_s": 45}})
    a.werkzeuge = Werkzeuge(cfg, ansage=lambda t: None)
    a._app_gehirn = _TimerGehirn()
    ereignisse = []
    steuerung.fragen(a, "Stell einen Timer auf 10 Minuten", False, lambda e, d: ereignisse.append((e, d)),
                     handy_timer=[])
    timer = [d for e, d in ereignisse if e == "timer"]
    assert len(timer) == 1 and timer[0]["stellen"]["name"] == "Tee" and timer[0]["stellen"]["klingeln_s"] == 45
    assert ereignisse[-1] == ("fertig", {"antwort": "Erledigt."})
    # Ohne handy_timer (ältere App, „Antwort im Wohnzimmer“) bekommt das Gehirn nichts davon
    a._app_gehirn = _TimerGehirn()
    steuerung.fragen(a, "Hallo", False, lambda e, d: None)
    assert a._app_gehirn.bekommen is None


# ---------------------------------------------------------------- Klingeln im Wohnzimmer

class _Laut:
    def __init__(self):
        self.toene, self.gestoppt = 0, 0

    def abspielen(self, audio, sprache=True):
        self.toene += 1

    def stop(self):
        self.gestoppt += 1


class _Stimme:
    def __init__(self):
        self.gesagt = []

    def sagen(self, t):
        self.gesagt.append(t)

    def beschaeftigt(self):
        return False


def _assistent(klingeldauer_s):
    from assistent.__main__ import Assistent

    a = Assistent.__new__(Assistent)
    a.cfg = _mischen(STANDARD, {"timer": {"klingeldauer_s": klingeldauer_s}})

    class TTS:
        rate = 16000

    a.tts = TTS()
    a.lautsprecher = _Laut()
    a.stimme = _Stimme()
    a._klingeln_stopp = threading.Event()
    return a


def test_timer_piept_bis_die_klingeldauer_um_ist(monkeypatch):
    import assistent.__main__ as haupt

    monkeypatch.setattr(haupt, "KLINGEL_PAUSE_S", 0.05)
    a = _assistent(0.4)
    start = time.monotonic()
    a.ansage("Dein Timer Tee ist abgelaufen.")
    assert 0.35 < time.monotonic() - start < 2
    assert a.stimme.gesagt == ["Dein Timer Tee ist abgelaufen."]
    assert a.lautsprecher.toene >= 3            # erster Alarm und Wiederholungen
    assert a._klingelt == 0 and not a.klingeln_stoppen()


def test_wake_word_stoppt_das_klingeln(monkeypatch):
    import assistent.__main__ as haupt

    monkeypatch.setattr(haupt, "KLINGEL_PAUSE_S", 0.05)
    a = _assistent(600)
    t = threading.Thread(target=a.ansage, args=("Timer abgelaufen.",), daemon=True)
    t.start()
    time.sleep(0.2)
    assert a.klingeln_stoppen()                  # so ruft es die Hauptschleife beim Wake Word auf
    t.join(2)
    assert not t.is_alive() and a.lautsprecher.gestoppt == 1


def test_klingeldauer_ist_im_webinterface_einstellbar():
    from assistent.web import regler

    r = regler.ALLE["timer.klingeldauer_s"]
    assert r["art"] == "zahl" and r["einheit"] == "s"
    assert STANDARD["timer"]["klingeldauer_s"] == 600
    assert regler.pruefen("timer.klingeldauer_s", 600) == (600, "")


# ---------------------------------------------------------------- Wecker auf eine Uhrzeit (22.12.2026)
# Nemotron E4B rechnete die Sekunden bis 7 Uhr selbst aus und lag in 12 von 12 Versuchen daneben (3:04, 10:35 …).

BERLIN = ZoneInfo("Europe/Berlin")


@pytest.mark.parametrize("jetzt, uhrzeit, tag, ziel", [
    ((22, 21, 15), "07:00", "", (23, 7, 0)), ((22, 6, 0), "7 Uhr", "", (22, 7, 0)),
    ((22, 6, 0), "7 Uhr 30", "", (22, 7, 30)), ((22, 12, 0), "18.30", "", (22, 18, 30)),
    ((22, 7, 0), "7", "", (23, 7, 0)), ((22, 10, 0), "18:00", "morgen", (23, 18, 0)),
    ((22, 10, 0), "18:00", "übermorgen", (24, 18, 0)), ((22, 10, 0), "18:00:00", "heute", (22, 18, 0)),
    ((22, 0, 15), "7:00", "morgen", (22, 7, 0)),        # nachts meint „morgen“ den kommenden Morgen
    ((22, 23, 30), "24:00", "", (23, 0, 0))])
def test_sekunden_bis_uhrzeit(jetzt, uhrzeit, tag, ziel):
    j = datetime(2026, 12, *jetzt, tzinfo=BERLIN)
    assert timerliste.sekunden_bis(uhrzeit, j, tag) == (datetime(2026, 12, *ziel, tzinfo=BERLIN) - j).total_seconds()


@pytest.mark.parametrize("uhrzeit, tag", [("25:00", ""), ("7:75", ""), ("bald", ""), ("", ""), ("09:00", "heute"),
                                          ("12:00", "Freitag")])
def test_unbrauchbare_uhrzeit(uhrzeit, tag):
    assert timerliste.sekunden_bis(uhrzeit, datetime(2026, 12, 22, 10, 0, tzinfo=BERLIN), tag) is None


def test_uhrzeit_wird_aufgerundet():
    """Ein paar Millisekunden zu früh hieß es „läuft ab um 17:59 Uhr“."""
    j = datetime(2026, 12, 22, 17, 0, 0, 400_000, tzinfo=BERLIN)
    assert timerliste.sekunden_bis("18:00", j) == 3600


def test_uhrzeit_ueber_die_zeitumstellung():
    """In der Nacht zum 28.3.2027 fehlt eine Stunde: von 22 bis 7 Uhr sind es nur 8 Stunden."""
    assert timerliste.sekunden_bis("7:00", datetime(2027, 3, 27, 22, 0, tzinfo=BERLIN)) == 8 * 3600


def test_wecker_mit_uhrzeit_am_pi_und_auf_dem_handy(w):
    ergebnis = w.ausfuehren("timer_stellen", {"name": "Wecker", "uhrzeit": "07:00"})
    ende = datetime.fromtimestamp(w.timer["Wecker"][0], w.zone)
    assert abs((ende - ende.replace(hour=7, minute=0, second=0, microsecond=0)).total_seconds()) < 2
    assert "um 07:00 Uhr" in ergebnis
    gemeldet = []
    ht = timerliste.HandyTimer([], 600, gemeldet.append, zone=w.zone)
    assert "um 07:00 Uhr" in ht.ausfuehren("timer_stellen", {"name": "Wecker", "uhrzeit": "07:00"})
    assert abs(gemeldet[0]["stellen"]["dauer_s"] - w.timer_dauer["Wecker"]) < 2
    assert w.ausfuehren("timer_stellen", {"name": "leer"}).startswith("Ungültige Zeit") and len(w.timer) == 1


@pytest.mark.parametrize("satz, vom_modell, erwartet", [
    ("stell den Wecker auf 7 Uhr", {"sekunden": 10000}, {"uhrzeit": "07:00"}),
    ("stell den Wecker auf 7 Uhr", {"sekunden": 25200, "uhrzeit": "07:00"}, {"uhrzeit": "07:00"}),
    ("weck mich morgen um 6:30", {"uhrzeit": "06:30"}, {"uhrzeit": "06:30", "tag": "morgen"}),
    ("weck mich um 7 abends", {"sekunden": 1}, {"uhrzeit": "19:00"}),
    ("weck mich um halb 8", {"uhrzeit": "07:30"}, {"uhrzeit": "07:30"}),
    ("weck mich heute morgen um 7 Uhr", {"uhrzeit": "07:00"}, {"uhrzeit": "07:00"}),
    ("Timer auf 10 Minuten", {"sekunden": 600, "uhrzeit": "00:10"}, {"sekunden": 600}),
    ("Timer auf 10 Minuten", {"sekunden": 600}, {"sekunden": 600}),
    ("sag in einer Viertelstunde Bescheid", {"sekunden": 15}, {"sekunden": 900}),
    ("Timer auf eine halbe Stunde", {"sekunden": 30}, {"sekunden": 1800}),
    ("Timer auf eine Dreiviertelstunde", {"sekunden": 45}, {"sekunden": 2700}),
    ("Timer auf drei Viertelstunde", {"sekunden": 45}, {"sekunden": 2700}),
    ("Timer auf anderthalb Stunden", {"sekunden": 90}, {"sekunden": 5400}),
    ("Timer auf 2 Stunden und eine Viertelstunde", {"sekunden": 8100}, {"sekunden": 8100}),
    ("weck mich um 7 Uhr und um 8 Uhr", {"uhrzeit": "08:00"}, {"uhrzeit": "08:00"})])
def test_timer_zeit_nach_dem_satz(satz, vom_modell, erwartet):
    from assistent.gehirn import timer_zeit_pruefen

    assert timer_zeit_pruefen(vom_modell, satz) == erwartet


def test_leere_aktion_wird_nicht_geplant(cfg):
    """„erinner mich um 18 Uhr an den Müll“: geplant wurde smarthome_befehl ohne Befehl, also gar nichts."""
    cfg["homeassistant"].update(url="http://ha.invalid", token="t")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    ergebnis = w.ausfuehren("aktion_planen", {"name": "Müll", "uhrzeit": "18:00",
                                              "aktionen": [{"werkzeug": "smarthome_befehl", "eingabe": {}}]})
    assert "Nicht geplant" in ergebnis and "timer_stellen" in ergebnis and not w.timer
