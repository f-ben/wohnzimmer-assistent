"""Reiter „Werkzeuge“ im Webinterface: Übersicht aller Werkzeuge der KI."""
from __future__ import annotations

from assistent.config import STANDARD, _mischen
from assistent.werkzeuge import BEREICHE, Werkzeuge, werkzeug_uebersicht


def _cfg(tmp_path, **extra):
    c = _mischen(STANDARD, extra)
    c["daten_ordner"] = tmp_path / "daten"
    c["basis_ordner"] = tmp_path
    return c


def _nach_name(u):
    return {w["name"]: w for w in u["werkzeuge"]}


def test_aktive_wie_im_modell_und_abgeschaltete_mit_grund(tmp_path):
    c = _cfg(tmp_path)
    u = werkzeug_uebersicht(c)
    w = _nach_name(u)
    modell = {d["name"] for d in Werkzeuge(c, ansage=print).definitionen()}
    assert modell <= {n for n, e in w.items() if e["aktiv"]}
    # Ohne Home Assistant: Smart-Home- und Strom-Werkzeug abgeschaltet, mit Grund
    assert not w["smarthome_befehl"]["aktiv"] and "HA_TOKEN" in w["smarthome_befehl"]["bedingung"]
    assert not w["strom_ueberschuss_pruefen"]["aktiv"]
    assert w["timer_stellen"]["aktiv"] and w["timer_stellen"]["bedingung"] == ""
    assert w["timer_stellen"]["schaltet"] and not w["wetter"]["schaltet"]


def test_jedes_werkzeug_hat_einen_bereich_und_parameter(tmp_path):
    u = werkzeug_uebersicht(_cfg(tmp_path))
    bekannt = {n for namen in BEREICHE.values() for n in namen}
    assert {w["name"] for w in u["werkzeuge"]} <= bekannt      # neues Werkzeug → in BEREICHE eintragen
    timer = _nach_name(u)["timer_stellen"]
    felder = {p["name"]: p for p in timer["parameter"]}
    assert felder["name"]["pflicht"] and felder["sekunden"]["typ"] == "Zahl"
    assert "Dauer in Sekunden" in felder["sekunden"]["beschreibung"]
    assert not felder["sekunden"]["pflicht"] and not felder["uhrzeit"]["pflicht"]     # eins von beiden reicht
    musik = _nach_name(u)["musik_steuern"]
    assert "naechstes" in next(p for p in musik["parameter"] if p["name"] == "aktion")["werte"]


def test_home_assistant_schaltet_strom_und_smarthome_frei(tmp_path):
    c = _cfg(tmp_path, homeassistant={"url": "http://ha:8123", "token": "x"})
    w = _nach_name(werkzeug_uebersicht(c))
    assert w["strom_ueberschuss_pruefen"]["aktiv"] and w["smarthome_steuern"]["aktiv"]
    assert w["smarthome_befehl"]["planbar"]


def test_web_search_nur_bei_claude_mit_websuche(tmp_path):
    w = _nach_name(werkzeug_uebersicht(_cfg(tmp_path, gehirn="lokal")))
    assert not w["web_search"]["aktiv"] and w["web_search"]["bedingung"]
