"""Tests für das lokale Gehirn (OpenAI-kompatibler Server wie Basalt) gegen eine Attrappe."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from assistent.config import STANDARD, _mischen
from assistent.gehirn import DenkFilter, GehirnLokal, GehirnOpenAI, gehirn_erstellen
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
    assert a["messages"][-1]["content"].startswith("Wie spät ist es?\n\n[Stand jetzt")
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
    assert "Laufende Timer" in dritte[-1]["content"] and "Laufende Timer" not in dritte[0]["content"]
    w.ausfuehren("timer_loeschen", {"name": "alle"})


def test_systemnachricht_bleibt_gleich_trotz_neuer_uhrzeit(cfg, monkeypatch):
    # Mit der Uhrzeit in der Systemnachricht rechnete der Server bei jeder neuen Frage von vorn (3 bis 5 s Wartezeit)
    api = Attrappe([_text("Gut."), _text("Auch gut.")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "aus"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    stand = iter(["Jetzt ist 21:19 Uhr.", "Jetzt ist 21:23 Uhr."])
    monkeypatch.setattr(w, "kontext", lambda **_: next(stand))
    g = GehirnLokal(cfg, w)
    g.fragen("Wie geht's dir?", lambda t: None)
    g.fragen("Und jetzt?", lambda t: None)
    erste, zweite = (a["messages"] for a in api.anfragen)
    assert erste[0] == zweite[0] and "21:19" not in erste[0]["content"]
    assert "21:19" in erste[-1]["content"] and "21:23" in zweite[-1]["content"]
    assert zweite[1] == {"role": "user", "content": "Wie geht's dir?"}   # im Verlauf nur die Frage


def test_lautstaerke_nur_bei_fragen_danach_und_stand_jetzt_als_hintergrund(cfg):
    # Regression: Unter einem Rezept schrieb das Modell „Bitte beachte, dass die Uhrzeit und die Lautstärke keinen
    # Einfluss auf die Zubereitung des Kuchens haben.“ – die Lautstärke stand bei jeder Frage dabei (19.12.2026)
    from types import SimpleNamespace

    api = Attrappe([_text("Hier das Rezept."), _text("Lauter.")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "aus"
    w = Werkzeuge(cfg, ansage=lambda t: None, lautsprecher=SimpleNamespace(lautstaerke=40))
    g = GehirnLokal(cfg, w)
    g.fragen("Gib mir das Rezept von einfach backen mit Link", lambda t: None)
    g.fragen("Mach etwas lauter", lambda t: None)
    rezept, lauter = (a["messages"][-1]["content"] for a in api.anfragen)
    assert "Lautstärke" not in rezept and "Jetzt ist" in rezept          # Uhrzeit bleibt (morgen, Timer, Termine)
    assert "Lautstärke: 40 Prozent." in lauter
    assert "nur Hintergrund" in rezept and "nie erwähnen" in rezept
    assert "Lautstärke: 40 Prozent." in w.kontext()                     # ohne Frage (Systemprompt-Anzeige): alles


def test_falscher_schluessel_gibt_verstaendlichen_fehler(cfg):
    from assistent.__main__ import Assistent

    api = Attrappe([], status=401)
    cfg["lokal"]["url"] = api.url
    g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    with pytest.raises(httpx.HTTPStatusError) as fehler:
        g.fragen("Hallo", lambda t: None)
    assert "LOKAL_API_KEY" in Assistent._fehlertext(fehler.value)


@pytest.fixture
def cfg_openai(cfg, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.setenv("LOKAL_API_KEY", "nur-fuer-den-eigenen-server")
    cfg["gehirn"] = "openai"
    cfg["websuche"]["anbieter"] = "aus"
    return cfg


def test_openai_anfrageformat_und_schluessel(cfg_openai):
    """OpenAI (Cloud): eigener Schlüssel, max_completion_tokens statt max_tokens (Denkmodelle lehnen max_tokens ab),
    und der Schlüssel des eigenen Servers geht nie dorthin."""
    api = Attrappe([_text("Es ist halb drei.")])
    cfg_openai["openai"]["url"] = api.url
    cfg_openai["openai"]["modell"] = "gpt-4.1-mini"
    cfg_openai["openai"]["extra"] = {"reasoning_effort": "minimal"}
    g = gehirn_erstellen(cfg_openai, Werkzeuge(cfg_openai, ansage=lambda t: None))
    assert isinstance(g, GehirnOpenAI) and "OpenAI (Cloud)" in g.beschreibung
    assert g.fragen("Wie spät ist es?", lambda t: None) == "Es ist halb drei."
    a = api.anfragen[0]
    assert a["model"] == "gpt-4.1-mini" and a["stream"] is True and a["max_completion_tokens"] == 800
    assert "max_tokens" not in a and a["reasoning_effort"] == "minimal"
    assert {t["function"]["name"] for t in a["tools"]} >= {"timer_stellen", "wetter"}
    assert api.koepfe[0]["Authorization"] == "Bearer sk-openai"


def test_openai_wird_nicht_aufgewaermt(cfg_openai):
    """Aufwärmen kostet bei einer Cloud Geld und scheitert bei Denkmodellen (max 1 Token)."""
    api = Attrappe([_text("Hallo.")])
    cfg_openai["openai"]["url"] = api.url
    g = gehirn_erstellen(cfg_openai, Werkzeuge(cfg_openai, ansage=lambda t: None))
    assert getattr(g, "aufwaermen", None) is None
    assert not api.anfragen


def test_openai_ohne_schluessel_warnt_beim_start(cfg_openai, monkeypatch, caplog):
    monkeypatch.delenv("OPENAI_API_KEY")
    GehirnOpenAI(cfg_openai, Werkzeuge(cfg_openai, ansage=lambda t: None))
    assert "OPENAI_API_KEY fehlt" in caplog.text


def test_openai_nutzt_die_eigene_websuche(cfg_openai):
    """Wie beim eigenen Server: Claude-Websuche gibt es hier nicht, gesucht wird mit DuckDuckGo bzw. SearXNG."""
    cfg_openai["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg_openai, ansage=lambda t: None)
    assert w.web_aktiv


def test_openai_fehlertexte():
    from assistent.__main__ import Assistent

    def fehler(code, host="api.openai.com"):
        req = httpx.Request("POST", f"https://{host}/v1/chat/completions")
        return httpx.HTTPStatusError("x", request=req, response=httpx.Response(code, request=req))

    assert "OPENAI_API_KEY" in Assistent._fehlertext(fehler(401))
    assert "Guthaben" in Assistent._fehlertext(fehler(429))
    assert "Modell" in Assistent._fehlertext(fehler(404))
    assert "LOKAL_API_KEY" in Assistent._fehlertext(fehler(401, "basalt"))     # eigener Server wie bisher
    assert "Modell" not in Assistent._fehlertext(fehler(404, "basalt"))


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


def test_nach_abbruch_kein_werkzeug_mehr(cfg, monkeypatch):
    cfg["lokal"]["url"] = "http://basalt:8080/v1"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    g = gehirn_erstellen(cfg, w)
    abbruch = threading.Event()
    ausgefuehrt = []

    def aufruf(*_, **__):
        abbruch.set()                                  # "Stopp" kam, während das Modell überlegt hat
        return "", [{"id": "1", "type": "function", "function": {"name": "timer_stellen", "arguments": "{}"}}], ""

    monkeypatch.setattr(g, "_ein_aufruf", aufruf)
    monkeypatch.setattr(w, "ausfuehren", lambda *a: ausgefuehrt.append(a) or "ok")
    g.fragen("Stell einen Timer", lambda t: None, abbruch)
    assert ausgefuehrt == []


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


def test_websuche_log_nennt_suchmaschine(cfg, caplog):
    cfg["gehirn"] = "lokal"
    cfg["websuche"].update(anbieter="searxng", searxng_url="http://searx:8888")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    treffer = [{"title": "A", "url": "https://a.de", "content": "aa", "engines": ["google cse", "duckduckgo"]},
               {"title": "B", "url": "https://b.de", "content": "bb", "engine": "wikipedia"}]
    w.http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"results": treffer})))
    caplog.set_level("INFO", logger="assistent.werkzeuge")
    ergebnis = json.loads(w.ausfuehren("websuche", {"anfrage": "x"}))
    assert "Websuche: 2 Treffer von searxng (duckduckgo; google cse; wikipedia)" in caplog.text
    assert set(ergebnis["treffer"][0]) == {"titel", "url", "auszug"}   # Maschinen gehen nicht ans Modell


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
    inhalt = api.anfragen[0]["messages"][-1]["content"]
    assert anfragen == [] and inhalt.startswith("Wie spät ist es?") and "Suchtreffer" not in inhalt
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


def test_websuche_ddgs_ohne_vollstaendige_adressen_fragt_die_reserve(cfg, monkeypatch):
    # Regression (ddgs 9.16, 20.12.2026): "auto" lieferte Treffer mit "/go/v1/…" statt echter Adressen –
    # daraus wurden kaputte Rezeptlinks
    import sys
    import types

    versuche = []

    class FakeDDGS:
        def __init__(self, timeout=None):
            pass

        def text(self, anfrage, backend="auto", **kw):
            versuche.append(backend)
            if backend == "auto":
                return [{"title": "Erdbeerboden", "href": "/go/v1/AQpzLhsm", "body": "kaputt"}]
            return [{"title": "Erdbeerboden", "href": "https://zimtliebe.de/erdbeerboden/", "body": "Biskuit"},
                    {"title": "ohne Host", "href": "/go/v1/xyz", "body": "weg"}]

    modul = types.ModuleType("ddgs")
    modul.DDGS = FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", modul)
    w = Werkzeuge(cfg, ansage=lambda t: None)
    e = json.loads(w.ausfuehren("websuche", {"anfrage": "Erdbeerboden Rezept"}))
    assert [t["url"] for t in e["treffer"]] == ["https://zimtliebe.de/erdbeerboden/"]
    assert versuche == ["auto", "brave, mojeek, yahoo, startpage, duckduckgo"]


def test_websuche_searxng_verwirft_adressen_ohne_host(cfg):
    cfg["websuche"].update(anbieter="searxng", searxng_url="http://searx:8888")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"results": [
        {"title": "kaputt", "url": "/go/v1/abc", "content": "x"},
        {"title": "Chefkoch", "url": "https://www.chefkoch.de/rezepte/1", "content": "y"}]})))
    e = json.loads(w.ausfuehren("websuche", {"anfrage": "Rezept"}))
    assert [t["url"] for t in e["treffer"]] == ["https://www.chefkoch.de/rezepte/1"]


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


# ---------------------------------------------------------------- Ton statt Antwort nach Smart-Home-Aktionen

def _aufrufe(*aufrufe):
    teile = [{"index": i, "id": f"c{i}", "type": "function",
              "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(aufrufe)]
    return _sse([{"choices": [{"index": 0, "delta": {"tool_calls": teile}}]},
                 {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}])


def _befehl(text="Licht an"):
    return ("smarthome_befehl", {"befehl": text})


def _haus(cfg, antworten, typ="action_done", erfolg=True):
    api = Attrappe(antworten)
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "aus"
    cfg["homeassistant"] = dict(cfg["homeassistant"], url="http://ha.invalid", token="t")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    daten = {"success": [{"name": "Licht"}]} if erfolg else {"success": [], "failed": [{"name": "Licht"}]}
    w._ha = lambda *a, **k: {"response": {"response_type": typ, "data": daten,
                                          "speech": {"plain": {"speech": "ok"}}}}
    return GehirnLokal(cfg, w), api


def test_ha_aktion_nur_ton_ohne_zweiten_modellaufruf(cfg):
    g, api = _haus(cfg, [_aufrufe(_befehl()), _text("Es sind 21 Grad.")])
    gesagt = []
    assert g.fragen("Mach das Licht an", gesagt.append) == ""
    assert g.quittung and len(api.anfragen) == 1 and "".join(gesagt).strip() == ""
    assert "Bestätigungston" in api.anfragen[0]["messages"][0]["content"]
    # Die nächste Frage hat einen vollständigen Verlauf und startet ohne Quittung
    g.fragen("Wie warm ist es?", lambda t: None)
    assert not g.quittung
    assert [m["role"] for m in api.anfragen[1]["messages"]] == ["system", "user", "assistant", "tool",
                                                                "assistant", "user"]


@pytest.mark.parametrize("frage, typ, erfolg", [
    ("Mach das Licht an", "error", False),                  # hat nicht geklappt
    ("Mach das Licht an", "action_done", False),            # teilweise fehlgeschlagen
    ("Ist das Licht an?", "query_answer", True),            # Auskunft
    ("Mach das Licht an und sag mir, wie spät es ist", "action_done", True),
])
def test_ha_antwort_wird_gesprochen(cfg, frage, typ, erfolg):
    g, api = _haus(cfg, [_aufrufe(_befehl()), _text("Antwort.")], typ, erfolg)
    assert g.fragen(frage, lambda t: None) == "Antwort."
    assert not g.quittung and len(api.anfragen) == 2


def test_ha_zwei_wuensche_nacheinander_beide_ausgefuehrt(cfg):
    g, api = _haus(cfg, [_aufrufe(_befehl("Licht aus")), _aufrufe(_befehl("Rollo runter"))])
    g.fragen("Licht aus und Rollo runter", lambda t: None)
    assert g.quittung and len(api.anfragen) == 2


def test_ha_zusammen_mit_timer_wird_gesprochen(cfg):
    timer = ("timer_stellen", {"sekunden": 60, "name": "Tee"})
    g, _ = _haus(cfg, [_aufrufe(_befehl(), timer), _text("Beides erledigt.")])
    assert g.fragen("Licht an und Timer für Tee", lambda t: None) == "Beides erledigt."
    assert not g.quittung
    g.werkzeuge.ausfuehren("timer_loeschen", {"name": "alle"})


def test_ha_bestaetigung_sprache_wie_bisher(cfg):
    cfg["homeassistant"] = dict(cfg["homeassistant"], bestaetigung="sprache")
    g, api = _haus(cfg, [_aufrufe(_befehl()), _text("Erledigt.")])
    assert g.fragen("Mach das Licht an", lambda t: None) == "Erledigt."
    assert not g.quittung and "Bestätigungston" not in api.anfragen[0]["messages"][0]["content"]


def test_fehler_mitten_im_strom_wird_gemeldet(cfg, caplog):
    """Regression: Basalt schickt bei Speichermangel erst 200 und eine leere Zeile, dann `data: {"error": …}`.
    Das wurde übergangen – der Assistent blieb einfach still."""
    import logging

    from assistent.__main__ import Assistent
    from assistent.gehirn import ServerFehler

    caplog.set_level(logging.INFO)
    fehler = _sse([{"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]},
                   {"error": {"type": "server_error", "message": "RAM low (1763 MiB free < 2048 MiB guard): "
                                                                 "request stopped"}}])
    leer = _sse([{"choices": [{"index": 0, "delta": {}, "finish_reason": None}]}])
    api = Attrappe([fehler, leer, leer])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "aus"
    g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    with pytest.raises(ServerFehler, match="RAM low") as e:
        g.fragen("Erzähl mir was über Michael Schumacher", lambda t: None)
    assert Assistent._fehlertext(e.value) == "Mein KI-Server hat gerade zu wenig Arbeitsspeicher. Versuch es gleich nochmal."
    assert "zu wenig" not in Assistent._fehlertext(ServerFehler("model not loaded"))
    # Ganz leere Antwort ohne Fehler: einmal ohne Denkphase nachgefragt, dann wenigstens eine Warnung im Log
    assert g.fragen("Und jetzt?", lambda t: None) == ""
    assert "hat nichts geantwortet" in caplog.text
    assert api.anfragen[-1]["chat_template_kwargs"] == {"enable_thinking": False}


def test_aufwaermen_schickt_denselben_anfang_wie_die_erste_frage(cfg, caplog):
    """Erste Frage nach dem Neustart: 4,3 s bis zum ersten Wort statt 1,5 s, weil der Server Systemprompt und
    Werkzeuge erst einlesen musste. Das Aufwärmen muss genau diesen Anfang schicken, sonst nützt der Speicher nichts."""
    import logging

    caplog.set_level(logging.INFO)
    api = Attrappe([b'{"choices": []}', _text("Es ist 18:25 Uhr.")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "aus"
    g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    g.aufwaermen()
    g.fragen("Wie spät ist es?", lambda t: None)
    warm, echt = api.anfragen
    assert warm["max_tokens"] == 1 and warm["stream"] is False and warm["reasoning_effort"] == "none"
    assert warm["messages"][0] == echt["messages"][0] and warm["tools"] == echt["tools"]
    assert "aufgewärmt" in caplog.text


def test_aufwaermen_ohne_server_ist_kein_fehler(cfg, caplog):
    cfg["lokal"]["url"] = "http://127.0.0.1:9/v1"
    g = GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    g.aufwaermen()
    assert "nicht aufwärmen" in caplog.text


@pytest.mark.parametrize("text_zuerst", [True, False])
def test_moment_satz_kommt_vor_der_suche(cfg, text_zuerst):
    """Regression (Rezept-Frage): Die KI schrieb "Moment, ich schaue nach." und rief dann die Websuche auf. Kam der Text
    beim Server erst nach dem Werkzeugaufruf, blieb er im Satzteiler liegen – zu hören erst nach der Suche, direkt
    zusammen mit dem Rest ("nach.Ich vermute …")."""
    text = {"choices": [{"index": 0, "delta": {"content": "Moment, ich schaue nach."}}]}
    aufruf = {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
              "function": {"name": "websuche", "arguments": '{"anfrage": "Suaasat Rezept"}'}}]}}]}
    erster = _sse([text, aufruf] if text_zuerst else [aufruf, text]
                  + [{"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}])
    api = Attrappe([erster, _text("Ich vermute, du meinst Suaasat. Das ist eine Suppe.")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "aus"
    ablauf = []
    w = Werkzeuge(cfg, ansage=lambda t: None, fuellen=lambda: ablauf.append("suche"))
    w.web_aktiv = True
    w.rezept_beilegen = lambda d: d                                     # keine echten Rezeptseiten laden
    g = GehirnLokal(cfg, w)
    s = SatzSplitter(lambda satz: ablauf.append(satz))
    antwort = g.fragen("Such mir ein Rezept für Suaasat raus", s.feed)
    s.flush()
    assert ablauf[:2] == ["Moment, ich schaue nach.", "suche"]          # erst sprechen, dann suchen
    assert "Ich vermute, du meinst Suaasat." in ablauf
    assert "nach. Ich vermute" in antwort


# ---------------------------------------------------------------- denken: websuche (Punkt 31, 21.12.2026)

def _denk_gehirn(cfg, monkeypatch, antworten, modell="Qwen4-35B-A3B"):
    api = Attrappe(antworten)
    cfg["lokal"].update(url=api.url, modell=modell, denken="websuche", extra={})
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    monkeypatch.setattr(w, "_w_websuche", lambda **_: {"treffer": [
        {"titel": "ESA", "url": "https://www.esa.int/news", "auszug": "Beschluss zu eigenen Astronautenflügen"}]})
    return GehirnLokal(cfg, w), api


def _denkt(anfrage: dict) -> bool:
    system = anfrage["messages"][0]["content"]
    kw = anfrage.get("chat_template_kwargs") or {}
    return "reasoning_effort" not in anfrage and kw.get("enable_thinking") is True and system.endswith("\n/think")


def test_denken_websuche_bei_suchfrage_und_beim_zusammenfassen(cfg, monkeypatch):
    g, api = _denk_gehirn(cfg, monkeypatch, [_aufrufe(("websuche", {"anfrage": "ESA Neuigkeiten"})),
                                            _text("Die ESA plant eigene Astronautenflüge.")])
    assert g.denken_aus() and g.denken_websuche()
    g.fragen("Was gibt es Neues von der ESA?", lambda t: None)
    assert [_denkt(a) for a in api.anfragen] == [True, True]


def test_denken_websuche_bleibt_aus_ohne_suche(cfg, monkeypatch):
    # Wetter: mit Denken fragten Nemotron und Gemma nach dem Standort, statt das Werkzeug aufzurufen
    g, api = _denk_gehirn(cfg, monkeypatch, [_text("Morgen regnet es leicht.")])
    g.fragen("Wie wird das Wetter morgen?", lambda t: None)
    a = api.anfragen[0]
    assert not _denkt(a) and a["reasoning_effort"] == "none" and a["chat_template_kwargs"]["enable_thinking"] is False


def test_denken_websuche_nach_selbst_gewaehlter_suche(cfg, monkeypatch):
    # Die Frage klingt nicht nach Suche, das Modell sucht trotzdem: ab dem Lesen der Treffer mit Denkphase
    g, api = _denk_gehirn(cfg, monkeypatch, [_aufrufe(("websuche", {"anfrage": "Okapi"})),
                                            _text("Okapis leben im Kongo.")])
    g.fragen("Wo leben Okapis", lambda t: None)
    assert [_denkt(a) for a in api.anfragen] == [False, True]
    g2, api2 = _denk_gehirn(cfg, monkeypatch, [_text("Hallo!")])   # nächste Frage wieder ohne
    g2.fragen("Hallo", lambda t: None)
    assert not _denkt(api2.anfragen[0])


def test_denken_websuche_leere_antwort_schaltet_nicht_dauerhaft_ab(cfg, monkeypatch):
    g, api = _denk_gehirn(cfg, monkeypatch, [_text(""), _text("Die ESA plant eigene Flüge."),
                                            _text("Neues von der NASA gibt es auch.")])
    g.fragen("Was gibt es Neues von der ESA?", lambda t: None)
    assert [_denkt(a) for a in api.anfragen[:2]] == [True, False]   # zweiter Versuch ohne Denken
    g.fragen("Und Neues von der NASA?", lambda t: None)
    assert _denkt(api.anfragen[2]) and not g._denken_aus


# ---------------------------------------------------------------- eine Einstellung für die Denkphase (Punkt 33)

@pytest.mark.parametrize("yaml_text, denken, extra", [
    ("lokal:\n  extra:\n    reasoning_effort: none\n", "aus", {}),             # alte Beispiel-Einstellung
    ("lokal:\n  extra:\n    reasoning_effort: low\n    top_k: 20\n", "an", {"top_k": 20}),
    ("lokal:\n  denken: websuche\n  extra:\n    reasoning_effort: none\n", "websuche", {}),   # denken gilt
    ("lokal:\n  modell: x\n", "auto", {}),
])
def test_reasoning_effort_wird_in_denken_uebernommen(tmp_path, monkeypatch, yaml_text, denken, extra):
    from assistent import config

    monkeypatch.setattr(config, "BASIS", tmp_path)
    (tmp_path / "config.yaml").write_text(yaml_text, encoding="utf-8")
    cfg = config.laden()
    assert cfg["lokal"]["denken"] == denken and cfg["lokal"]["extra"] == extra


@pytest.mark.parametrize("denken, erwartet", [
    ("aus", {"reasoning_effort": "none", "enable_thinking": False, "no_think": True, "think": False}),
    ("an", {"reasoning_effort": None, "enable_thinking": True, "no_think": False, "think": True}),
    ("auto", {"reasoning_effort": None, "enable_thinking": None, "no_think": False, "think": False}),   # Server
])
def test_denken_schickt_die_passenden_felder(cfg, denken, erwartet):
    api = Attrappe([_text("Gut.")])
    cfg["lokal"].update(url=api.url, modell="Qwen4-35B-A3B", denken=denken, extra={})
    cfg["websuche"]["anbieter"] = "aus"
    GehirnLokal(cfg, Werkzeuge(cfg, ansage=lambda t: None)).fragen("Wie geht's?", lambda t: None)
    a = api.anfragen[0]
    assert a.get("reasoning_effort") == erwartet["reasoning_effort"]
    assert (a.get("chat_template_kwargs") or {}).get("enable_thinking") == erwartet["enable_thinking"]
    assert ("/no_think" in a["messages"][0]["content"]) is erwartet["no_think"]
    assert a["messages"][0]["content"].endswith("\n/think") is erwartet["think"]
