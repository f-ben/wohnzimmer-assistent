"""Tests für die Währungsabfrage und den kurzen ersten Satz."""
from __future__ import annotations

import json

import httpx
import pytest

from assistent import waehrung
from assistent.config import STANDARD, _mischen
from assistent.gehirn import SYSTEM_VORLAGE, gehirn_erstellen
from assistent.sprechen import SatzSplitter
from assistent.werkzeuge import Werkzeuge

XML = """<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"
                 xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
  <Cube><Cube time="2026-12-11">
    <Cube currency="USD" rate="1.2000"/>
    <Cube currency="GBP" rate="0.8000"/>
    <Cube currency="CHF" rate="0.9000"/>
    <Cube currency="JPY" rate="180.00"/>
  </Cube></Cube>
</gesmes:Envelope>"""


@pytest.mark.parametrize("frage, von, nach, betrag", [
    ("Wie viel Euro sind 60 US-Dollar?", "USD", "EUR", 60),
    ("Was sind 100 Franken in Euro?", "CHF", "EUR", 100),
    ("Wie viel sind 50 Euro in Pfund?", "EUR", "GBP", 50),
    ("Wie viel Pfund sind 50 Euro?", "EUR", "GBP", 50),
    ("Wie viel Yen bekomme ich für 20 Euro?", "EUR", "JPY", 20),
    ("Wie viel Dollar ist ein Euro?", "EUR", "USD", 1),
    ("Rechne 1.000,50 Dollar um", "USD", "EUR", 1000.5),
    ("Was sind 60 $ in Euro?", "USD", "EUR", 60),
    ("Was sind $60 in Euro?", "USD", "EUR", 60),
    ("Was sind 30 kanadische Dollar in Euro?", "CAD", "EUR", 30),
    ("Wie steht der Dollar?", "USD", "EUR", None),
    ("Wie ist der Dollarkurs?", "USD", "EUR", None),
    ("Was sind 100 Millionen Dollar in Euro?", "USD", "EUR", None),
])
def test_waehrungsfrage_erkennen(frage, von, nach, betrag):
    assert waehrung.erkennen(frage) == {"von": von, "nach": nach, "betrag": betrag}


@pytest.mark.parametrize("frage", [
    "Wie viel Dollar hat der Film eingespielt?",
    "Wie viel Euro kostet ein Tesla?",
    "Wie viel kostet ein Pfund Butter in Euro?",
    "Wie ist der Kurs der Telekom-Aktie?",
    "Wie ist das Wetter in Franken?",
    "Wann beginnt die Eurovision?",
    "Wer hat gestern gewonnen?",
    "Wie spät ist es?",
])
def test_keine_waehrungsfrage(frage):
    assert waehrung.erkennen(frage) is None


def _netz(status=200):
    anfragen = []

    def antwort(req):
        anfragen.append(str(req.url))
        return httpx.Response(status, text=XML)

    return httpx.Client(transport=httpx.MockTransport(antwort)), anfragen


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"url": "http://basalt:8080/v1", "modell": "m"}})
    c["daten_ordner"] = tmp_path
    return c


def test_werkzeug_rechnet_um_und_merkt_sich_die_kurse(cfg):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.http, anfragen = _netz()
    e = json.loads(w.ausfuehren("wechselkurs", {"von": "usd", "betrag": 60}))
    assert e["umgerechnet"] == "60 US-Dollar = 50 Euro"
    assert e["kurs"] == "1 US-Dollar = 0,8333 Euro" and e["gegenkurs"] == "1 Euro = 1,2000 US-Dollar"
    assert e["stand"] == "11.12.2026"
    e = json.loads(w.ausfuehren("wechselkurs", {"von": "GBP", "nach": "CHF", "betrag": 1000}))
    assert e["umgerechnet"] == "1.000 Britische Pfund = 1.125 Schweizer Franken"
    assert anfragen == [waehrung.QUELLE]
    assert "XYZ" in json.loads(w.ausfuehren("wechselkurs", {"von": "XYZ"}))["fehler"]
    assert "wechselkurs" in {d["name"] for d in w.definitionen()}
    assert not w.aktion_ausgefuehrt


def test_alte_kurse_bei_ausfall(cfg, monkeypatch):
    kurse = waehrung.Kurse()
    kurse.holen(_netz()[0])
    monkeypatch.setattr(waehrung, "FRISCH_S", -1)
    assert kurse.holen(_netz(status=503)[0])[1]["USD"] == 1.2
    with pytest.raises(httpx.HTTPStatusError):
        waehrung.Kurse().holen(_netz(status=503)[0])


def _gehirn(cfg, monkeypatch, status=200):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.http, _ = _netz(status)
    gesucht, nachrichten = [], []
    monkeypatch.setattr(w, "_w_websuche", lambda anfrage, zeitraum=None: gesucht.append(anfrage) or {"treffer": []})
    g = gehirn_erstellen(cfg, w)

    def aufruf(verlauf, bei_text, gesamt, abbruch, **_):
        nachrichten.append(verlauf)
        return "Etwa 50 Euro.", [], ""

    monkeypatch.setattr(g, "_ein_aufruf", aufruf)
    return g, gesucht, nachrichten


def test_kurs_geht_mit_der_frage_ohne_websuche(cfg, monkeypatch):
    g, gesucht, nachrichten = _gehirn(cfg, monkeypatch)
    g.fragen("Wie viel Euro sind 60 US-Dollar?", lambda t: None)
    inhalt = nachrichten[0][-1]["content"]
    assert "60 US-Dollar = 50 Euro" in inhalt and "11.12.2026" in inhalt
    assert gesucht == []
    assert g.runden[-1][0] == {"role": "user", "content": "Wie viel Euro sind 60 US-Dollar?"}


def test_mitgeschickter_kurs_verbietet_zweite_abfrage_und_lange_antwort(cfg, monkeypatch):
    # Im Betrieb rief das Modell "wechselkurs" trotz mitgeschickter Zahlen auf (ein Aufruf zu viel)
    # und las danach Kurs und Datum mit vor
    g, _, nachrichten = _gehirn(cfg, monkeypatch)
    g.fragen("Wie viel sind 60 US Dollar in Euro?", lambda t: None)
    inhalt = nachrichten[0][-1]["content"]
    assert "Ergebnis: 60 US-Dollar = 50 Euro" in inhalt
    assert 'auch nicht "wechselkurs"' in inhalt and "ohne Kurs, Datum und Quelle" in inhalt
    assert "0,8333" not in inhalt  # was nicht dasteht, wird nicht vorgelesen
    g.fragen("Wie steht der Dollar?", lambda t: None)
    assert "Kurs: 1 US-Dollar = 0,8333 Euro" in nachrichten[1][-1]["content"]
    beschreibung = next(d["description"] for d in g.werkzeuge.definitionen() if d["name"] == "wechselkurs")
    assert "Nicht aufrufen" in beschreibung and "außer das Ergebnis steht schon" in g._system_texte()[0]


def test_ohne_kurs_wird_wie_bisher_gesucht(cfg, monkeypatch):
    g, gesucht, _ = _gehirn(cfg, monkeypatch, status=503)
    g.fragen("Wie viel Euro sind 60 US-Dollar?", lambda t: None)
    assert gesucht == ["Wie viel Euro sind 60 US-Dollar"]


def test_systemprompt_verlangt_kurzen_ersten_satz(cfg):
    cfg["assistent"]["zusatz_regeln"] = "Nenn mich Chef."
    fest, _ = gehirn_erstellen(cfg, Werkzeuge(cfg, ansage=lambda t: None))._system_texte()
    assert "ganz kurzen Satz" in SYSTEM_VORLAGE
    # auch wer seine Regeln in config.yaml pflegt, bekommt die Vorgabe
    assert "ganz kurzen Satz" in fest and fest.endswith("Nenn mich Chef.")


def test_kurzer_erster_satz_wird_sofort_gesprochen():
    gesprochen = []
    s = SatzSplitter(gesprochen.append)
    s.feed("51 Euro. Der Kurs schwankt ")
    assert gesprochen == ["51 Euro."]
    s.feed("täglich.")
    s.flush()
    assert gesprochen == ["51 Euro.", "Der Kurs schwankt täglich."]
