"""Tests für das lokale Gehirn (OpenAI-kompatibler Server wie Basalt) gegen eine Attrappe."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from assistent.config import STANDARD, _mischen
from assistent.gehirn import DenkFilter, GehirnLokal, gehirn_erstellen
from assistent.sprechen import SatzSplitter
from assistent.werkzeuge import Werkzeuge


def _sse(stuecke):
    zeilen = [f"data: {json.dumps(s)}\n\n" for s in stuecke] + ["data: [DONE]\n\n"]
    return "".join(zeilen).encode()


def _text(*teile, grund="stop"):
    st = [{"choices": [{"index": 0, "delta": {"role": "assistant"}}]}]
    st += [{"choices": [{"index": 0, "delta": {"content": t}}]} for t in teile]
    st.append({"choices": [{"index": 0, "delta": {}, "finish_reason": grund}]})
    return _sse(st)


class Attrappe:
    def __init__(self, antworten, status=200):
        self.antworten = list(antworten)
        self.anfragen, self.koepfe = [], []
        api = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                api.anfragen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                api.koepfe.append(dict(self.headers))
                body = api.antworten.pop(0) if status == 200 else b'{"error":"bad key"}'
                self.send_response(status)
                self.send_header("Content-Type", "text/event-stream" if status == 200 else "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"modell": "Qwen4-35B-A3B",
                                                          "extra": {"reasoning_effort": "none"}}})
    c["daten_ordner"] = tmp_path
    return c


def test_denkfilter_auch_ueber_stueckgrenzen():
    f = DenkFilter()
    teile = ["<thi", "nk>Ich überlege", " lange</th", "ink>Hallo", " Ben", "<", "3"]
    raus = "".join(f.feed(t) for t in teile) + f.flush()
    assert raus == "Hallo Ben<3"


def test_text_ohne_denken_und_anfrageformat(cfg, monkeypatch):
    monkeypatch.setenv("LOKAL_API_KEY", "geheim")
    api = Attrappe([_text("<think>hmm</think>", "Es ist halb drei", ". Sonst noch was?")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "aus"
    g = gehirn_erstellen(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    assert isinstance(g, GehirnLokal)
    gesprochen = []
    s = SatzSplitter(gesprochen.append)
    antwort = g.fragen("Wie spät ist es?", s.feed)
    s.flush()
    assert gesprochen == ["Es ist halb drei.", "Sonst noch was?"]
    assert antwort == "Es ist halb drei. Sonst noch was?"
    a = api.anfragen[0]
    assert a["model"] == "Qwen4-35B-A3B" and a["stream"] is True and a["reasoning_effort"] == "none"
    assert a["messages"][0]["role"] == "system" and "Internetzugang" in a["messages"][0]["content"]
    assert a["messages"][-1] == {"role": "user", "content": "Wie spät ist es?"}
    assert {t["function"]["name"] for t in a["tools"]} >= {"timer_stellen", "wetter"}
    assert api.koepfe[0]["Authorization"] == "Bearer geheim"


def test_werkzeugaufruf_in_stuecken_und_verlauf(cfg):
    werkzeug = _sse([
        {"choices": [{"index": 0, "delta": {"content": "Mach ich."}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [
            {"index": 0, "id": "call_1", "type": "function", "function": {"name": "timer_stellen", "arguments": ""}}]}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '{"sekunden": 5'}}]}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '40, "name": "Nudeln"}'}}]}}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ])
    api = Attrappe([werkzeug, _text("Der Timer läuft, neun Minuten."), _text("Noch neun Minuten.")])
    cfg["lokal"]["url"] = api.url
    w = Werkzeuge(cfg, ansage=lambda t: None)
    g = GehirnLokal(cfg, w)
    gesprochen = []
    s = SatzSplitter(gesprochen.append)
    g.fragen("Timer für Nudeln, neun Minuten", s.feed)
    s.flush()
    assert gesprochen == ["Mach ich.", "Der Timer läuft, neun Minuten."]
    assert "Nudeln" in w.timer

    zweite = api.anfragen[1]["messages"]
    assert zweite[-2]["role"] == "assistant"
    assert zweite[-2]["tool_calls"][0]["function"] == {"name": "timer_stellen",
                                                        "arguments": '{"sekunden": 540, "name": "Nudeln"}'}
    assert zweite[-1]["role"] == "tool" and zweite[-1]["tool_call_id"] == "call_1"
    assert "gestellt" in zweite[-1]["content"]

    g.fragen("Wie lange noch?", lambda t: None)
    dritte = api.anfragen[2]["messages"]
    assert [m["role"] for m in dritte] == ["system", "user", "assistant", "tool", "assistant", "user"]
    assert "Laufende Timer" in dritte[0]["content"]
    w.ausfuehren("timer_loeschen", {"name": "alle"})


def test_falscher_schluessel_gibt_verstaendlichen_fehler(cfg):
    from assistent.__main__ import Assistent

    api = Attrappe([], status=401)
    cfg["lokal"]["url"] = api.url
    g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    with pytest.raises(httpx.HTTPStatusError) as fehler:
        g.fragen("Hallo", lambda t: None)
    assert "LOKAL_API_KEY" in Assistent._fehlertext(fehler.value)


def test_server_nicht_erreichbar(cfg):
    from assistent.__main__ import Assistent

    cfg["lokal"]["url"] = "http://127.0.0.1:9/v1"
    g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    with pytest.raises(httpx.ConnectError) as fehler:
        g.fragen("Hallo", lambda t: None)
    assert "nicht" in Assistent._fehlertext(fehler.value)


def test_ohne_url_klare_meldung(cfg):
    with pytest.raises(RuntimeError, match="lokal.url"):
        GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))


# ---------------------------------------------------------------- eigene Websuche

def test_websuche_nur_ohne_claude_suche(cfg):
    cfg["gehirn"] = "claude"
    assert not Werkzeuge(cfg, ansage=lambda t: None).web_aktiv          # Claude sucht selbst
    cfg["gehirn"] = "lokal"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    assert w.web_aktiv and {"websuche", "webseite_lesen"} <= {d["name"] for d in w.definitionen()}
    cfg["websuche"]["anbieter"] = "searxng"                               # ohne URL → aus
    assert not Werkzeuge(cfg, ansage=lambda t: None).web_aktiv
    cfg["websuche"]["anbieter"] = "aus"
    assert not Werkzeuge(cfg, ansage=lambda t: None).web_aktiv


def test_websuche_duckduckgo(cfg, monkeypatch):
    import sys
    import types

    aufrufe = []

    class FakeDDGS:
        def __init__(self, timeout=None):
            pass

        def text(self, anfrage, **kw):
            aufrufe.append((anfrage, kw))
            return [{"title": "Tagesschau", "href": "https://www.tagesschau.de/x", "body": "Nachrichten"},
                    {"title": "ohne Adresse", "href": "", "body": ""}]

    modul = types.ModuleType("ddgs")
    modul.DDGS = FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", modul)
    cfg["gehirn"] = "lokal"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    ergebnis = json.loads(w.ausfuehren("websuche", {"anfrage": "Nachrichten heute", "zeitraum": "tag"}))
    assert ergebnis["treffer"] == [{"titel": "Tagesschau", "url": "https://www.tagesschau.de/x", "auszug": "Nachrichten"}]
    assert aufrufe[0][1]["region"] == "de-de" and aufrufe[0][1]["timelimit"] == "d"
    assert not w.aktion_ausgefuehrt


def test_websuche_searxng(cfg):
    cfg["gehirn"] = "lokal"
    cfg["websuche"].update(anbieter="searxng", searxng_url="http://searx:8888/")
    w = Werkzeuge(cfg, ansage=lambda t: None)

    def antwort(req):
        assert req.url.path == "/search" and req.url.params["format"] == "json"
        assert req.url.params["language"] == "de" and req.url.params["time_range"] == "week"
        return httpx.Response(200, json={"results": [{"title": "A", "url": "https://a.de", "content": "aa"}]})

    w.http = httpx.Client(transport=httpx.MockTransport(antwort))
    ergebnis = json.loads(w.ausfuehren("websuche", {"anfrage": "x", "zeitraum": "woche"}))
    assert ergebnis["treffer"][0]["url"] == "https://a.de"


def test_webseite_lesen_text_und_sperren(cfg, monkeypatch):
    cfg["gehirn"] = "lokal"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    oeffentlich = {"www.beispiel.de": True, "neu.beispiel.de": True, "ha.local": False}
    monkeypatch.setattr(w, "_oeffentlich", lambda host: oeffentlich.get(host, False))
    html = ("<html><head><title>Öffnungszeiten</title><script>var x=1</script></head><body>"
            "<nav>Menü Startseite</nav><h1>Bäckerei Müller</h1><p>Mo&ndash;Fr 6&nbsp;bis 18 Uhr</p>"
            "<footer>Impressum</footer></body></html>")

    def antwort(req):
        if req.url.host == "www.beispiel.de":
            return httpx.Response(301, headers={"location": "https://neu.beispiel.de/zeiten"})
        if req.url.host == "neu.beispiel.de":
            return httpx.Response(200, html=html)
        raise AssertionError("darf nicht geladen werden")

    w.http = httpx.Client(transport=httpx.MockTransport(antwort))
    s = json.loads(w.ausfuehren("webseite_lesen", {"url": "https://www.beispiel.de/"}))
    assert s["url"] == "https://neu.beispiel.de/zeiten" and s["titel"] == "Öffnungszeiten"
    assert "Bäckerei Müller" in s["text"] and "Mo–Fr 6 bis 18 Uhr" in s["text"]
    assert "var x" not in s["text"] and "Menü" not in s["text"] and "Impressum" not in s["text"]
    assert "Heimnetz" in json.loads(w.ausfuehren("webseite_lesen", {"url": "http://ha.local:8123/api"}))["fehler"]
    assert "http" in json.loads(w.ausfuehren("webseite_lesen", {"url": "file:///etc/passwd"}))["fehler"]


def test_oeffentlich_sperrt_lan():
    assert not Werkzeuge._oeffentlich("127.0.0.1")
    assert not Werkzeuge._oeffentlich("192.168.100.20")
    assert not Werkzeuge._oeffentlich("10.0.0.1")
    assert Werkzeuge._oeffentlich("8.8.8.8")


def test_lokales_gehirn_bekommt_suchhinweis(cfg):
    cfg["gehirn"] = "lokal"
    cfg["lokal"]["url"] = "http://basalt:8080/v1"
    g = gehirn_erstellen(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    fest, _ = g._system_texte()
    assert "websuche" in fest and "Internetzugang" not in fest



# ---------------------------------------------------------------- Vorab-Suche

def test_faktenfrage_erkennung():
    from assistent.gehirn import faktenfrage

    ja = ["Wann wurde Ralf Schumacher geboren?", "Mein Mann wurde Ralf Schumacher geboren.",
          "Wer ist der Bundeskanzler?", "Wie alt ist Helene Fischer?", "Wie viele Einwohner hat Limburg?",
          "Lebt Udo Lindenberg noch?", "Wie hoch ist die Zugspitze?",
          "Wie viele Einwohner hat die Türkei?", "Wer war Thomas Edison?", "Wer ist der Autor von Faust?",
          "Wann wurde der Motor erfunden?"]
    nein = ["Wie spät ist es?", "Wie warm ist es im Wohnzimmer?", "Wie viel ist drei mal vier?",
            "Wie viel ist 3 mal 4?", "Was steht auf der Einkaufsliste?", "Kann ich jetzt Wäsche waschen?",
            "Mach das Licht an", "Erzähl mir einen Witz", "Wie alt bin ich?", "Wie lange läuft der Timer noch?",
            "Wurde eben das Licht im Büro angeschaltet?", "Wann wurde die Haustür geöffnet?",
            "Wer hat das Licht im Büro angemacht?", "Wie viele Fenster sind offen?", "Wann wurde das Garagentor geöffnet?"]
    assert [t for t in ja if not faktenfrage(t)] == []
    assert [t for t in nein if faktenfrage(t)] == []


def _vorab_gehirn(cfg, monkeypatch, treffer=None, fehler=None):
    cfg["gehirn"] = "lokal"
    api = Attrappe([_text("Am dreißigsten Juni neunzehnhundertfünfundsiebzig.")])
    cfg["lokal"]["url"] = api.url
    w = Werkzeuge(cfg, ansage=lambda t: None)
    anfragen = []

    def suche(anfrage, zeitraum=None):
        anfragen.append(anfrage)
        if fehler:
            raise fehler
        return {"treffer": treffer or []}

    monkeypatch.setattr(w, "_w_websuche", suche)
    return gehirn_erstellen(cfg, w), api, anfragen


def test_vorab_suche_treffer_gehen_mit(cfg, monkeypatch):
    g, api, anfragen = _vorab_gehirn(cfg, monkeypatch, treffer=[
        {"titel": "Ralf Schumacher – Wikipedia", "url": "https://de.wikipedia.org/wiki/Ralf_Schumacher",
         "auszug": "Ralf Schumacher (* 30. Juni 1975 in Hürth) ist ein ehemaliger Automobilrennfahrer."}])
    g.fragen("Wann wurde Ralf Schumacher geboren?", lambda t: None)
    assert anfragen == ["Wann wurde Ralf Schumacher geboren"]
    inhalt = api.anfragen[0]["messages"][-1]["content"]
    assert inhalt.startswith("Wann wurde Ralf Schumacher geboren?") and "30. Juni 1975" in inhalt
    # Im Verlauf steht nur die Frage, ohne Treffer
    assert g.runden[-1][0] == {"role": "user", "content": "Wann wurde Ralf Schumacher geboren?"}


def test_vorab_suche_ohne_internet_mit_hinweis(cfg, monkeypatch):
    g, api, _ = _vorab_gehirn(cfg, monkeypatch, fehler=httpx.ConnectError("kein Netz"))
    g.fragen("Wer ist der Bundeskanzler?", lambda t: None)
    inhalt = api.anfragen[0]["messages"][-1]["content"]
    assert "nicht live nachschauen" in inhalt


def test_vorab_suche_nicht_bei_alltagsfragen_oder_abgeschaltet(cfg, monkeypatch):
    g, api, anfragen = _vorab_gehirn(cfg, monkeypatch, treffer=[])
    g.fragen("Wie spät ist es?", lambda t: None)
    assert anfragen == [] and api.anfragen[0]["messages"][-1]["content"] == "Wie spät ist es?"
    cfg["websuche"]["vorab"] = False
    g2, api2, anfragen2 = _vorab_gehirn(cfg, monkeypatch, treffer=[])
    g2.fragen("Wer ist der Bundeskanzler?", lambda t: None)
    assert anfragen2 == []



def test_websuche_faellt_zurueck_und_meldet_ausfall(cfg, monkeypatch):
    import sys
    import types

    versuche = []

    class FakeDDGS:
        def __init__(self, timeout=None):
            pass

        def text(self, anfrage, backend="auto", **kw):
            versuche.append(backend)
            if backend == "auto":
                raise RuntimeError("No results found.")
            return [{"title": "Rezept", "href": "https://chefkoch.de/p", "body": "Mehl, Milch, Eier"}]

    modul = types.ModuleType("ddgs")
    modul.DDGS = FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", modul)
    cfg["gehirn"] = "lokal"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    e = json.loads(w.ausfuehren("websuche", {"anfrage": "Pfannkuchen Rezept"}))
    assert e["treffer"][0]["auszug"] == "Mehl, Milch, Eier" and versuche == ["auto", "brave, mojeek, yahoo, startpage, duckduckgo"]

    class KaputtDDGS(FakeDDGS):
        def text(self, anfrage, backend="auto", **kw):
            raise RuntimeError("No results found.")

    modul.DDGS = KaputtDDGS
    cfg["websuche"].update(anbieter="searxng, duckduckgo", searxng_url="http://searx:8888")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    assert w.web_anbieter == ["searxng", "duckduckgo"]
    w.http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(502)))
    e = json.loads(w.ausfuehren("websuche", {"anfrage": "x"}))
    assert "searxng" in e["fehler"] and "duckduckgo" in e["fehler"] and "nicht live" in e["hinweis"]


def test_uhrzeiten_vorlesen_und_lotto_sucht():
    from assistent.gehirn import faktenfrage
    from assistent.sprechen import fuer_sprache

    assert fuer_sprache("Mittwoch um 18:25 Uhr, Samstag um 19.25 Uhr.") == \
        "Mittwoch um achtzehn Uhr fünfundzwanzig, Samstag um neunzehn Uhr fünfundzwanzig."
    assert fuer_sprache("Wecker um 7:05") == "Wecker um sieben Uhr fünf"
    assert fuer_sprache("Es steht 2:1, am Ende 10:12.") == "Es steht 2:1, am Ende 10:12."
    assert faktenfrage("Wann wird das nächste Mal die Lottozahlen gezogen?")
    assert faktenfrage("Um wie viel Uhr ist die Ziehung?") and faktenfrage("Wann öffnet der Baumarkt?")
    assert not faktenfrage("Wie viel Uhr ist es?") and not faktenfrage("Wann wird der Timer fertig?")
    assert not faktenfrage("Was hast du gerade gesagt?")


def test_daten_mit_ordnungszahl_vorlesen():
    from assistent.sprechen import fuer_sprache

    assert fuer_sprache("Er wurde am 3. Januar 1969 geboren.") == \
        "Er wurde am dritten Januar neunzehnhundertneunundsechzig geboren."
    assert fuer_sprache("Heute ist Sonntag, der 13. Dezember.") == "Heute ist Sonntag, der dreizehnte Dezember."
    assert fuer_sprache("Vom 1. März bis zum 31. Mai.") == "Vom ersten März bis zum einunddreißigsten Mai."
    assert fuer_sprache("Am 21. Juli, 7. August und 8. Mai.") == \
        "Am einundzwanzigsten Juli, siebten August und achten Mai."
    assert fuer_sprache("Geboren 03.01.1969.").startswith("Geboren dritter Januar neunzehnhundert")
    assert fuer_sprache("Version 1.2.3 und Platz 3.") == "Version 1.2.3 und Platz 3."
