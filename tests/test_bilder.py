"""Bilder in der Handy-App: Werkzeug bild_suchen (nur die App), Bildersuche über SearXNG/DuckDuckGo, Ereignis „bilder“."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from assistent import steuerung  # noqa: E402
from assistent.config import STANDARD, _mischen  # noqa: E402
from assistent.gehirn import BILD_WERKZEUG, OHNE_BILDSCHIRM, gehirn_erstellen  # noqa: E402
from assistent.werkzeuge import Werkzeuge  # noqa: E402
from test_lokal import Attrappe, _aufrufe, _sse, _text  # noqa: E402
from test_steuerung import _assistent, _ereignisse, _post  # noqa: E402


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"modell": "Qwen4-35B-A3B", "url": "http://127.0.0.1:9/v1"}})
    c["daten_ordner"] = tmp_path
    return c


def _searxng(cfg, antwort, aufrufe=None):
    cfg["websuche"].update(anbieter="searxng, duckduckgo", searxng_url="http://searx.test/searxng/")
    w = Werkzeuge(cfg, ansage=lambda t: None)

    def antworten(req: httpx.Request):
        if aufrufe is not None:
            aufrufe.append(req)
        return antwort(req) if callable(antwort) else httpx.Response(200, json=antwort)

    w.http = httpx.Client(transport=httpx.MockTransport(antworten))
    return w


# ---------------------------------------------------------------- Bildersuche

def test_searxng_bilder_mit_safesearch_und_proxy_adressen(cfg):
    aufrufe = []
    w = _searxng(cfg, {"results": [
        {"img_src": "https://upload.example.org/hund.jpg", "thumbnail_src": "https://upload.example.org/klein.jpg",
         "title": "Labrador auf einer Wiese", "url": "https://www.pixabay.com/de/hund-123"},
        {"img_src": "/searxng/image_proxy?url=https%3A%2F%2Fbilder.test%2Fp.jpg", "thumbnail_src": "", "title": "Pudel",
         "url": "https://bilder.test/pudel"},
        {"img_src": "https://upload.example.org/hund.jpg", "title": "doppelt"},              # gleiches Bild
        {"img_src": "data:image/png;base64,AAAA", "title": "eingebettet"},                    # kein Link
        {"img_src": "javascript:alert(1)", "title": "böse"},
    ]}, aufrufe)
    bilder = w.bilder_suchen("Hund", 8)
    assert [b["titel"] for b in bilder] == ["Labrador auf einer Wiese", "Pudel"]
    assert bilder[0] == {"bild": "https://upload.example.org/hund.jpg", "vorschau": "https://upload.example.org/klein.jpg",
                         "titel": "Labrador auf einer Wiese", "seite": "https://www.pixabay.com/de/hund-123",
                         "quelle": "pixabay.com"}
    # Relative Adressen des Bild-Proxys werden absolut, ohne Vorschau gilt das Bild selbst
    assert bilder[1]["bild"] == "http://searx.test/searxng/image_proxy?url=https%3A%2F%2Fbilder.test%2Fp.jpg"
    assert bilder[1]["vorschau"] == bilder[1]["bild"]
    q = dict(aufrufe[0].url.params)
    assert q["categories"] == "images" and q["safesearch"] == "1" and q["format"] == "json" and q["q"] == "Hund"


def test_anzahl_begrenzt_und_reserve_anbieter(cfg, monkeypatch):
    import ddgs

    gefragt = {}

    class FakeDDGS:
        def __init__(self, timeout=None):
            pass

        def images(self, anfrage, region=None, safesearch=None, max_results=None):
            gefragt.update(anfrage=anfrage, safesearch=safesearch)
            return [{"image": f"https://ddg.test/{i}.jpg", "thumbnail": f"https://ddg.test/{i}_k.jpg",
                     "title": f"Hund {i}", "url": f"https://seite{i}.test/"} for i in range(20)]

    monkeypatch.setattr(ddgs, "DDGS", FakeDDGS)
    w = _searxng(cfg, lambda req: httpx.Response(500))       # SearXNG kaputt → DuckDuckGo
    bilder = w.bilder_suchen("Hund", 50)
    assert len(bilder) == 12 and bilder[0]["quelle"] == "seite0.test"
    assert gefragt == {"anfrage": "Hund", "safesearch": "moderate"}
    assert len(w.bilder_suchen("Hund", 3)) == 3


def test_ohne_websuche_keine_bilder(cfg):
    cfg["websuche"]["anbieter"] = "aus"
    assert not Werkzeuge(cfg, ansage=lambda t: None).bilder_aktiv


# ---------------------------------------------------------------- Gehirn: nur die App

def test_nur_die_app_bekommt_werkzeug_und_bildschirm(cfg):
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    lautsprecher, app = gehirn_erstellen(cfg, w), gehirn_erstellen(cfg, w)
    app.app = True
    assert "bild_suchen" not in [d["name"] for d in lautsprecher._definitionen()]
    assert BILD_WERKZEUG in app._definitionen()
    assert OHNE_BILDSCHIRM in lautsprecher._system_texte()[0]
    fest = app._system_texte()[0]
    assert OHNE_BILDSCHIRM not in fest and "bild_suchen" in fest
    # Ohne Suchanbieter auch in der App kein Werkzeug – und kein Hinweis darauf
    cfg["websuche"]["anbieter"] = "aus"
    ohne = gehirn_erstellen(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    ohne.app = True
    assert "bild_suchen" not in [d["name"] for d in ohne._definitionen()] and "bild_suchen" not in ohne._system_texte()[0]
    # Der Lautsprecher kann das Werkzeug auch nicht „erraten“
    assert "Unbekanntes Werkzeug" in lautsprecher._ausfuehren("bild_suchen", {"anfrage": "Hund"})


def test_app_frage_mit_bildern_von_anfang_bis_ende(cfg, monkeypatch):
    """Modell ruft bild_suchen auf → Bilder gehen an die App, das Modell bekommt keine Adressen."""
    monkeypatch.setenv("LOKAL_API_KEY", "x")
    api = Attrappe([_aufrufe(("bild_suchen", {"anfrage": "Hund", "anzahl": 2})), _text("Hier sind ein paar Hunde.")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.bilder_suchen = lambda anfrage, anzahl: [
        {"bild": f"https://b.test/{i}.jpg", "vorschau": "", "titel": f"Hund {i}", "seite": "", "quelle": "b.test"}
        for i in range(anzahl)]
    g = gehirn_erstellen(cfg, w)
    g.app = True
    gezeigt, text = [], []
    # Nur die Bilder, kein Text darunter („einfach das Bild und fertig“) – das Modell wird nicht noch einmal gefragt
    assert g.fragen("Zeig mir ein Bild von einem Hund", text.append, bei_bildern=gezeigt.append) == ""
    assert len(api.anfragen) == 1 and "".join(text).strip() == ""
    assert [b["bild"] for b in gezeigt[0]] == ["https://b.test/0.jpg", "https://b.test/1.jpg"]
    assert "bild_suchen" in [t["function"]["name"] for t in api.anfragen[0]["tools"]]
    # Im Verlauf steht, was zu sehen war (ein normaler Satz), das Werkzeug-Ergebnis ohne Adressen und ohne Hinweis
    runde = g.runden[-1]
    werkzeug_antwort = runde[-2]
    assert werkzeug_antwort["role"] == "tool" and json.loads(werkzeug_antwort["content"])["gezeigt"] == 2
    assert "https://" not in werkzeug_antwort["content"] and "hinweis" not in werkzeug_antwort["content"]
    assert runde[-1] == {"role": "assistant", "content": "Hier sind Bilder von Hund."}


def _bild_gehirn(cfg, monkeypatch, antworten):
    monkeypatch.setenv("LOKAL_API_KEY", "x")
    api = Attrappe(antworten)
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.bilder_suchen = lambda anfrage, anzahl: [{"bild": "https://b.test/1.jpg", "vorschau": "", "titel": "Kuchen",
                                                "seite": "", "quelle": "b.test"}]
    g = gehirn_erstellen(cfg, w)
    g.app = True
    return g, api


def test_nur_bild_auch_wenn_das_modell_vorher_redet(cfg, monkeypatch):
    # Regression aus dem Log (SmolLM3, 19.12.2026): erst ohne Aufruf „Ich kann das Bild nicht direkt anzeigen …“,
    # nach der Erinnerung „Ich habe den Fehler bemerkt und werde das Werkzeug "bild_suchen" jetzt aufrufen …“ samt
    # Aufruf – dieser Satz stand dann allein über dem Bild
    g, api = _bild_gehirn(cfg, monkeypatch, [
        _text("Ich kann das Bild des Rezepts nicht direkt anzeigen: https://www.chefkoch.de/rezepte/1/Kuchen.html"),
        _text('Ich habe den Fehler bemerkt und werde das Werkzeug "bild_suchen" jetzt aufrufen:\n',
              '<tool_call>\n{"name": "bild_suchen", "arguments": {"anfrage": "Erdbeerkuchen Chefkoch"}}\n</tool_call>'),
    ])
    text, bilder = [], []
    assert g.fragen("zeig mir ein bild vom chefkoch rezept", text.append, bei_bildern=bilder.append) == ""
    assert "".join(text).strip() == "" and len(bilder) == 1 and len(api.anfragen) == 2


def test_nur_bild_mit_nativem_aufruf_und_text_davor(cfg, monkeypatch):
    stuecke = [{"choices": [{"index": 0, "delta": {"content": "Moment, ich suche ein Bild."}}]},
               {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "c0", "type": "function",
                "function": {"name": "bild_suchen", "arguments": json.dumps({"anfrage": "Kuchen"})}}]}}]},
               {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
    g, api = _bild_gehirn(cfg, monkeypatch, [_sse(stuecke)])
    text = []
    assert g.fragen("Zeig mir ein Bild von einem Kuchen", text.append, bei_bildern=lambda b: None) == ""
    assert "".join(text).strip() == ""


def test_ohne_gefundene_bilder_antwortet_das_modell(cfg, monkeypatch):
    monkeypatch.setenv("LOKAL_API_KEY", "x")
    api = Attrappe([_aufrufe(("bild_suchen", {"anfrage": "xyz"})), _text("Dazu habe ich keine Bilder gefunden.")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.bilder_suchen = lambda anfrage, anzahl: []
    g = gehirn_erstellen(cfg, w)
    g.app = True
    assert g.fragen("Zeig mir ein Bild von xyz", lambda t: None, bei_bildern=lambda b: None) == \
        "Dazu habe ich keine Bilder gefunden."


def test_nichts_gefunden_ehrlich_melden(cfg):
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.bilder_suchen = lambda anfrage, anzahl: []
    g = gehirn_erstellen(cfg, w)
    g.app = True
    gezeigt = []
    g._bei_bildern = gezeigt.append
    assert json.loads(g._ausfuehren("bild_suchen", {"anfrage": "xyz"})) == {"fehler": "Keine Bilder gefunden."}
    assert gezeigt == []


# ---------------------------------------------------------------- Steuer-Schnittstelle und Webinterface

class BilderGehirn:
    def __init__(self):
        self.fragen_gestellt = []

    def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, bei_videos=None):
        self.fragen_gestellt.append(text)
        bei_text("Hier sind ein paar Hunde.")
        bei_bildern([{"bild": "https://b.test/1.jpg", "vorschau": "https://b.test/1k.jpg", "titel": "Hund",
                      "seite": "https://b.test/", "quelle": "b.test"}])
        return "Hier sind ein paar Hunde."


class NurBilderGehirn(BilderGehirn):
    def fragen(self, text, bei_text, abbruch=None, bei_bildern=None, bei_videos=None):
        bei_bildern([{"bild": "https://b.test/1.jpg", "vorschau": "", "titel": "Kuchen", "seite": "", "quelle": "b.test"}])
        return ""


def test_nur_bilder_ohne_erledigt(tmp_path):
    # „Zeig mir ein Bild von dem Chefkoch-Rezept“: nur das Bild – kein „Erledigt.“ als Text darüber
    a = _assistent(tmp_path, gehirn=NurBilderGehirn())
    s = steuerung.steuerung_starten(a, 0)
    try:
        status, _, roh = _post(f"http://127.0.0.1:{s.server_port}/fragen", {"text": "Zeig mir ein Bild"})
    finally:
        s.shutdown()
    e = _ereignisse(roh)
    assert [n for n, _ in e] == ["bilder", "fertig"] and e[1][1]["antwort"] == ""


def test_ereignis_bilder_ueber_steuerung_und_app(tmp_path):
    a = _assistent(tmp_path, gehirn=BilderGehirn())
    s = steuerung.steuerung_starten(a, 0)
    try:
        status, art, roh = _post(f"http://127.0.0.1:{s.server_port}/fragen", {"text": "Zeig mir einen Hund"})
    finally:
        s.shutdown()
    assert status == 200 and art.startswith("text/event-stream")
    e = _ereignisse(roh)
    assert [n for n, _ in e] == ["text", "bilder", "fertig"]
    assert e[1][1]["bilder"][0]["quelle"] == "b.test"


def test_bilder_kommen_durchs_webinterface(tmp_path):
    from test_app_api import anfrage, koppeln
    from test_web import Client, FakeBt, FakeSystem
    from http.server import ThreadingHTTPServer
    import threading
    from assistent.web.server import App, handler_fuer, passwort_hash

    (tmp_path / "daten").mkdir()
    (tmp_path / "daten" / "web_passwort").write_text(passwort_hash("geheim123"))
    a = _assistent(tmp_path, gehirn=BilderGehirn())
    st = steuerung.steuerung_starten(a, 0)
    cfg = _mischen(STANDARD, {"steuerung": {"port": st.server_port}})
    web = ThreadingHTTPServer(("127.0.0.1", 0), handler_fuer(App(cfg, basis=tmp_path, run=FakeSystem(), bt=FakeBt())))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    try:
        basis = f"http://127.0.0.1:{web.server_port}"
        admin = Client(basis)
        admin.anmelden()
        token = koppeln(basis, admin)
        status, text = anfrage(basis, "/api/app/fragen", {"text": "Zeig mir einen Hund"}, token=token)
        assert status == 200
        assert [n for n, _ in _ereignisse(text)] == ["text", "bilder", "fertig"]
    finally:
        web.shutdown()
        st.shutdown()
    assert urllib.request is not None
