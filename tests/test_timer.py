"""Timer: mehrere gleichzeitig, Löschen über die Dauer, Timer auf dem Handy, Klingeldauer (Punkt 10)."""
from __future__ import annotations

import threading
import time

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
    assert ht.ausfuehren("timer_stellen", {"sekunden": 0, "name": "x"}) == "Ungültige Dauer."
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

    def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, handy_timer=None):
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
