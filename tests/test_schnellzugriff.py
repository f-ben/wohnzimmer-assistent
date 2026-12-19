"""Reiter „Schnellzugriff“: Kacheln der Handy-App (app.befehle) im Webinterface bearbeiten."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from assistent.config import STANDARD, yaml_laden  # noqa: E402
from assistent.web.schnellzugriff import befehle_setzen, eigene_liste, pruefen  # noqa: E402
from test_app_api import anfrage, koppeln, pi  # noqa: E402,F401  (pi ist die Fixture)
from test_web import Client  # noqa: E402

LISTE = [{"titel": "Gute Nacht", "satz": "Mach alle Lichter aus.", "symbol": "mond"},
         {"titel": "Licht Couch", "entity": "light.couch", "symbol": "licht"}]


def befehle_in(text):
    return (yaml_laden(text, "config.yaml") or {}).get("app", {}).get("befehle")


# ---------------------------------------------------------------- Prüfen

def test_pruefen_bereinigt_und_laesst_leere_felder_weg():
    liste, fehler = pruefen([{"titel": "  Gute   Nacht ", "satz": " Mach alle Lichter aus. ", "symbol": "MOND"},
                             {"titel": "Couch", "entity": " Light.Couch ", "satz": "", "symbol": ""}])
    assert fehler == []
    assert liste == [{"titel": "Gute Nacht", "satz": "Mach alle Lichter aus.", "symbol": "mond"},
                     {"titel": "Couch", "entity": "light.couch"}]


def test_pruefen_meldet_jeden_fehler_und_liefert_dann_nichts():
    liste, fehler = pruefen([
        {"titel": "", "satz": "x"},
        {"titel": "Doppelt", "satz": "a"}, {"titel": "doppelt", "satz": "b"},
        {"titel": "Kein Inhalt"},
        {"titel": "Falsches Gerät", "entity": "sensor.temperatur"},
        {"titel": "Symbol", "satz": "a", "symbol": "rakete"},
        {"titel": "x" * 41, "satz": "a"},
        "kaputt",
    ])
    assert liste == []
    text = "\n".join(fehler)
    for teil in ("Titel fehlt", "gibt es schon", "Satz oder Gerät", "Licht oder Schalter", "unbekanntes Symbol",
                 "40 Zeichen", "Kachel 8: ungültig"):
        assert teil in text
    assert pruefen("nicht-liste")[1] and pruefen([{"titel": f"T{i}", "satz": "a"} for i in range(25)])[1]


def test_standardliste_ist_gueltig():
    liste, fehler = pruefen(STANDARD["app"]["befehle"])
    assert fehler == [] and len(liste) == len(STANDARD["app"]["befehle"])


# ---------------------------------------------------------------- config.yaml schreiben

def test_ohne_app_abschnitt_wird_er_angehaengt():
    text = "assistent:\n  name: Alexa   # Kommentar\n"
    neu = befehle_setzen(text, LISTE)
    assert neu.startswith(text)
    assert befehle_in(neu) == LISTE
    assert befehle_setzen(text, None) == text     # Standard: nichts zu entfernen


def test_app_abschnitt_ohne_befehle_behaelt_rest_und_kommentare():
    text = "app:\n  # Adresse für den QR-Code\n  adresse: \"http://pi:8080\"\nweb:\n  port: 8080\n"
    neu = befehle_setzen(text, LISTE)
    d = yaml_laden(neu, "config.yaml")
    assert d["app"]["befehle"] == LISTE and d["app"]["adresse"] == "http://pi:8080" and d["web"]["port"] == 8080
    assert "# Adresse für den QR-Code" in neu


def test_vorhandene_liste_wird_ersetzt_beide_einrueckungen():
    for punkte in ("  ", "    "):
        text = ("app:\n  befehle:\n"
                f"{punkte}- {{titel: Alt, satz: alt}}\n"
                f"{punkte}- titel: Mehrzeilig\n{punkte}  satz: noch alt\n"
                "\n  # bleibt stehen\n  adresse: \"\"\ngehirn: lokal\n")
        neu = befehle_setzen(text, LISTE)
        d = yaml_laden(neu, "config.yaml")
        assert d["app"]["befehle"] == LISTE, punkte
        assert d["gehirn"] == "lokal" and d["app"]["adresse"] == ""
        assert "# bleibt stehen" in neu and "Alt" not in neu and "Mehrzeilig" not in neu


def test_leere_liste_und_zurueck_auf_standard():
    text = "app:\n  befehle:\n    - {titel: Alt, satz: alt}\n  adresse: \"\"\n"
    leer = befehle_setzen(text, [])
    assert befehle_in(leer) == [] and "befehle: []" in leer
    zurueck = befehle_setzen(leer, None)
    d = yaml_laden(zurueck, "config.yaml")
    assert not eigene_liste(d) and d["app"]["adresse"] == ""
    assert eigene_liste(yaml_laden(leer, "config.yaml"))


def test_sonderzeichen_ueberstehen_das_schreiben():
    liste = [{"titel": "Zitat: \"hallo\"", "satz": "Sag „Guten Morgen“ – mit \\ und # und: Doppelpunkt"}]
    assert befehle_in(befehle_setzen("", liste)) == liste


# ---------------------------------------------------------------- Webinterface

def test_reiter_lesen_speichern_und_app_sieht_es_sofort(pi):  # noqa: F811
    basis, admin, app, a = pi
    status, j = admin("/api/schnellzugriff")
    assert status == 200 and j["eigen"] is False
    assert j["befehle"] == app.app_befehle() and j["symbole"][0] == "licht"
    assert [b["titel"] for b in j["standard"]] == [b["titel"] for b in STANDARD["app"]["befehle"]]

    (Path(app.basis) / "config.yaml").write_text("# meine Einstellungen\nassistent:\n  name: Alexa\n", encoding="utf-8")
    status, j = admin("/api/schnellzugriff", {"befehle": LISTE})
    assert status == 200 and j["ok"] and "kein Neustart" in j["hinweis"]
    text = (Path(app.basis) / "config.yaml").read_text(encoding="utf-8")
    assert text.startswith("# meine Einstellungen\nassistent:\n  name: Alexa\n") and befehle_in(text) == LISTE
    assert admin("/api/schnellzugriff")[1]["eigen"] is True

    # Die App bekommt die neue Liste ohne Neustart
    token = koppeln(basis, admin)
    status, j = anfrage(basis, "/api/app/befehle", token=token)
    assert [b["titel"] for b in j["befehle"]] == ["Gute Nacht", "Licht Couch"]
    assert j["befehle"][1]["entity"] == "light.couch" and j["befehle"][1]["satz"] == ""


def test_falsche_liste_aendert_nichts(pi):  # noqa: F811
    basis, admin, app, a = pi
    datei = Path(app.basis) / "config.yaml"
    datei.write_text("assistent:\n  name: Alexa\n", encoding="utf-8")
    vorher = app.app_befehle()
    status, j = admin("/api/schnellzugriff", {"befehle": [{"titel": "Leer"}]})
    assert status == 400 and "Satz oder Gerät" in j["fehler"]
    assert datei.read_text(encoding="utf-8") == "assistent:\n  name: Alexa\n" and app.app_befehle() == vorher


def test_standard_wiederherstellen(pi):  # noqa: F811
    basis, admin, app, a = pi
    datei = Path(app.basis) / "config.yaml"
    datei.write_text("app:\n  befehle: []\n  adresse: \"\"\n", encoding="utf-8")
    status, j = admin("/api/schnellzugriff", {"standard": True})
    assert status == 200 and "Standard" in j["hinweis"]
    assert not eigene_liste(yaml_laden(datei.read_text(encoding="utf-8"), "config.yaml"))
    assert [b["titel"] for b in app.app_befehle()] == [b["titel"] for b in STANDARD["app"]["befehle"]]
    assert (Path(app.basis) / "config.yaml.vorher").exists()      # Sicherung wie bei jedem Speichern


def test_nur_angemeldet_und_mit_eigenem_kopf(pi):  # noqa: F811
    basis, admin, app, a = pi
    fremd = Client(basis)
    assert fremd("/api/schnellzugriff")[0] == 401
    assert fremd("/api/schnellzugriff", {"befehle": LISTE})[0] == 401
    assert admin("/api/schnellzugriff", {"befehle": LISTE}, kopf=False)[0] == 403
    token = koppeln(basis, admin)      # ein gekoppeltes Handy darf die Liste nicht ändern
    assert anfrage(basis, "/api/schnellzugriff", {"befehle": LISTE}, token=token)[0] == 401


def test_geraeteliste_fuer_die_auswahl(pi):  # noqa: F811
    from test_steuerung import HaLicht

    basis, admin, app, a = pi
    a.werkzeuge = HaLicht("on")
    status, j = admin("/api/schnellzugriff/geraete")
    assert status == 200 and any(g["entity"] == "light.wohnzimmer" for g in j["geraete"])
