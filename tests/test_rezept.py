"""Rezeptsuche: Das erste lesbare Rezept kommt gleich mit den Treffern, das Modell liest die Zutaten daraus."""
import json

import httpx
import pytest

from assistent.config import STANDARD, _mischen
from assistent.gehirn import gehirn_erstellen, letzter_link
from assistent.rezept import ab_zutaten, rezept_gesucht, rezept_text, zutatenliste
from assistent.werkzeuge import Werkzeuge

LD = ('<script type="application/ld+json">{"@graph":[{"@type":"WebPage"},{"@type":"Recipe","recipeIngredient":'
      '["125 g Butter &amp; Fett"," 3  Ei(er)","0.5 Pck. Backpulver"]}]}</script>')
SICHTBAR = "Menü\nZutaten und mehr in unserem Shop\nWerbung\nZutaten für 4 Portionen\n250 g\nMehl\n3 Eier\n½ TL Salz\nZubereitung\nBacken."


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"modell": "Qwen3.5-4B", "url": "http://127.0.0.1:9/v1"}})
    c["daten_ordner"] = tmp_path
    return c


def test_zutatenliste_aus_den_rezeptdaten():
    assert zutatenliste(LD) == ["125 g Butter & Fett", "3 Ei(er)", "0.5 Pck. Backpulver"]
    assert zutatenliste("<html>nichts</html>") == []
    kaputt = '<script type="application/ld+json">{kaputt</script>'
    assert zutatenliste(kaputt) == [] and len(zutatenliste(kaputt + LD)) == 3
    assert zutatenliste('<script type="application/ld+json">{"recipeIngredient": {"a": 1}}</script>') == []


def test_text_beginnt_bei_den_zutaten():
    assert ab_zutaten(SICHTBAR).startswith("Zutaten für 4 Portionen\n250 g")      # nicht die Shop-Zeile davor
    assert ab_zutaten("Alle Zutaten sind frisch.\nKommt vorbei!") == ""
    mit = rezept_text(LD, SICHTBAR)
    assert mit.startswith("Zutaten laut Seite:\n- 125 g Butter & Fett\n") and mit.endswith("Backen.")
    assert rezept_text("", SICHTBAR) == ab_zutaten(SICHTBAR)
    assert rezept_text("", "Öffnungszeiten 6 bis 18 Uhr") == ""


@pytest.mark.parametrize("frage, anfrage, ja", [
    ("Such ein Rezept für Gulasch und setz alles auf die Liste", "Gulasch", True),
    ("Was brauche ich für Gulasch", "Gulasch Rezept", True), ("Welche Zutaten braucht Gulasch?", "Gulasch", True),
    ("Zeig mir ein paar Rezepte für Gulasch", "Gulasch Rezept", False), ("Wer hat gewonnen?", "Fußball", False)])
def test_rezept_gesucht(frage, anfrage, ja):
    assert rezept_gesucht(frage, anfrage) is ja


def _gehirn(cfg, seiten):
    """Suche mit Video, gesperrter Seite, Seite ohne Zutaten und Rezept – in dieser Reihenfolge."""
    cfg["gehirn"] = "lokal"
    cfg["websuche"].update(anbieter="searxng", searxng_url="http://searx.test/")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w._oeffentlich = lambda host: True
    geladen = []

    def antwort(req):
        if req.url.host == "searx.test":
            return httpx.Response(200, json={"results": [
                {"url": u, "title": u[-6:], "content": "Auszug"} for u in seiten]})
        geladen.append(str(req.url))
        inhalt = seiten[str(req.url)]
        return httpx.Response(403) if inhalt is None else httpx.Response(200, html=inhalt)

    w.http = httpx.Client(transport=httpx.MockTransport(antwort))
    return gehirn_erstellen(cfg, w), geladen


def _html(text):
    return "<html><head><title>Kuchen</title></head><body>" + "".join(f"<p>{z}</p>" for z in text.split("\n")) + "</body></html>"


def test_rezept_liegt_den_treffern_bei(cfg):
    """Log und Messung 22.12.2026: Die kleinen Modelle öffneten das Rezept nicht und erfanden die Zutaten."""
    seiten = {"https://www.youtube.com/watch?v=GQMkgEE3Ir4": "", "https://zu.test/a": None,
              "https://laden.test/b": _html("Zutaten kaufen"), "https://rezept.test/c": _html(SICHTBAR)}
    g, geladen = _gehirn(cfg, seiten)
    g._frage_jetzt = "Such ein Rezept für Apfelkuchen und setz alle Zutaten auf die Einkaufsliste"
    aus = g._ausfuehren("websuche", {"anfrage": "Apfelkuchen Rezept"})
    d = json.loads(aus)
    assert d["rezept"]["url"] == "https://rezept.test/c" and d["rezept"]["text"].startswith("Zutaten für 4 Portionen")
    assert geladen == list(seiten)[1:]                       # das Video wird nicht als Rezept geöffnet
    assert [t["url"] for t in d["treffer"]][0] == "https://rezept.test/c" and len(d["treffer"]) == 4
    # „setz den Link zum Rezept auf die Liste“ meint dieses Rezept
    assert letzter_link([{"role": "tool", "content": aus}], treffer=True) == "https://rezept.test/c"


def test_ohne_lesbares_rezept_bleiben_die_treffer(cfg):
    seiten = {"https://zu.test/a": None, "https://laden.test/b": _html("Zutaten kaufen")}
    g, _ = _gehirn(cfg, seiten)
    g._frage_jetzt = "Such ein Rezept für Apfelkuchen"
    d = json.loads(g._ausfuehren("websuche", {"anfrage": "Apfelkuchen Rezept"}))
    assert "rezept" not in d and d["treffer"][0]["auszug"] == "Auszug"


def test_andere_suchen_oeffnen_keine_seite(cfg):
    g, geladen = _gehirn(cfg, {"https://a.test/": _html(SICHTBAR)})
    g._frage_jetzt = "Wer hat gestern gewonnen?"
    assert "rezept" not in json.loads(g._ausfuehren("websuche", {"anfrage": "Fußball gestern"})) and geladen == []


def test_webseite_lesen_beginnt_bei_den_zutaten(cfg):
    g, _ = _gehirn(cfg, {"https://rezept.test/c": _html(SICHTBAR) + LD, "https://a.test/": _html("Öffnungszeiten\n6 Uhr")})
    lesen = lambda u: json.loads(g._ausfuehren("webseite_lesen", {"url": u}))["text"]   # noqa: E731
    assert lesen("https://rezept.test/c").startswith("Zutaten laut Seite:\n- 125 g Butter & Fett")
    assert lesen("https://a.test/") == "Öffnungszeiten\n6 Uhr"
