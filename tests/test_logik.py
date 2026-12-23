"""Tests ohne Hardware: python -m pytest tests/"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import numpy as np
import pytest

from assistent.config import STANDARD, _mischen
from assistent.hoeren import Aufnahme, bereinigen
from assistent.sprechen import SatzSplitter, fuer_sprache


# ---------------------------------------------------------------- Hilfen

@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {})
    c["daten_ordner"] = tmp_path
    c["stimmen_ordner"] = tmp_path
    return c


def saetze(text_stuecke):
    raus = []
    s = SatzSplitter(raus.append)
    for t in text_stuecke:
        s.feed(t)
    s.flush()
    return raus


# ---------------------------------------------------------------- Text

def test_splitter_teilt_saetze_auch_gestreamt():
    stuecke = list("Heute wird es sonnig. Am 5. Dezember sind es z. B. 3 Grad! Willst du mehr wissen?")
    assert saetze(stuecke) == [
        "Heute wird es sonnig.",
        "Am 5. Dezember sind es z. B. 3 Grad!",
        "Willst du mehr wissen?",
    ]


def test_splitter_kurze_saetze_werden_zusammengefasst():
    # Der erste Satz geht früh raus (ab 6 Zeichen, damit "51 Euro." nicht wartet), "Ja." allein aber nicht
    assert saetze(["Ja. Klar. Das mache ich gern für dich."]) == ["Ja. Klar.", "Das mache ich gern für dich."]
    # Danach werden kurze Sätze weiter zusammengefasst
    assert saetze(["Das mache ich gern für dich. Ja. Klar. Bis gleich dann."]) == \
        ["Das mache ich gern für dich.", "Ja. Klar. Bis gleich dann."]


def test_splitter_zeilenumbruch_flusht_sofort():
    raus = []
    s = SatzSplitter(raus.append)
    s.feed("Moment, ich schau nach.")
    assert raus == []
    s.feed("\n")
    assert raus == ["Moment, ich schau nach."]


def test_fuer_sprache():
    assert fuer_sprache("**Heute** 23°C und 40% Regen, siehe https://x.de [1]") == \
        "Heute 23 Grad und 40 Prozent Regen, siehe"
    assert fuer_sprache("Das kostet ca. 12 € bzw. mehr") == "Das kostet circa 12 Euro beziehungsweise mehr"


def test_halluzinationen_werden_gefiltert():
    assert bereinigen("Untertitel im Auftrag des ZDF, 2021") == ""
    assert bereinigen("  .  ") == ""
    assert bereinigen("Wie wird das Wetter morgen?") == "Wie wird das Wetter morgen?"


# ---------------------------------------------------------------- Aufnahme

def _vokal(dauer, rate=16000):
    t = np.arange(int(rate * dauer)) / rate
    f0 = 140 + 20 * np.sin(2 * np.pi * 3 * t)
    phase = 2 * np.pi * np.cumsum(f0) / rate
    sig = sum(np.sin(k * phase) / k for k in range(1, 12))
    return (sig / np.max(np.abs(sig)) * 9000).astype(np.int16)


def _frames(signal):
    n = len(signal) // 1280
    return [signal[i * 1280:(i + 1) * 1280] for i in range(n)]


def test_aufnahme_start_und_ende():
    a = Aufnahme(vad_modus=1, stille_ende_ms=800, max_sekunden=10)
    a.starten(5.0)
    stille = np.zeros(1280 * 5, dtype=np.int16)
    signal = np.concatenate([stille, _vokal(1.5), np.zeros(1280 * 15, dtype=np.int16)])
    status = [a.feed(f) for f in _frames(signal)]
    assert "aufnahme" in status
    assert "fertig" in status
    assert status.index("aufnahme") <= 6
    dauer = len(a.audio) / 16000
    assert 1.5 <= dauer <= 3.2


def test_aufnahme_protokolliert_dauer_und_ende(caplog, monkeypatch):
    a = Aufnahme(vad_modus=1, stille_ende_ms=800, max_sekunden=4)
    monkeypatch.setattr(a, "_ist_sprache", lambda f: bool(f.any()))
    sprache, stille = np.ones(1280, dtype=np.int16), np.zeros(1280, dtype=np.int16)
    caplog.set_level("INFO", logger="assistent.hoeren")
    a.starten(5.0, vorlauf=[sprache] * 15)
    status = [a.feed(f) for f in [sprache] * 10 + [stille] * 10]
    assert status[-1] == "fertig"
    assert "2.8s Ton (davon 1.2s vor der Erkennung), 2.0s als Sprache erkannt, Ende durch 0.8s Pause" in caplog.text
    caplog.clear()
    a.starten(5.0)
    for _ in range(50):
        if a.feed(sprache) == "fertig":
            break
    assert "4.0s Ton (davon 0.0s vor der Erkennung)" in caplog.text and "Ende durch die Höchstdauer" in caplog.text


def test_aufnahme_timeout_ohne_sprache():
    a = Aufnahme()
    a.starten(0.05)
    time.sleep(0.06)
    assert a.feed(np.zeros(1280, dtype=np.int16)) == "timeout"


# ---------------------------------------------------------------- Werkzeuge

def test_timer_laeuft_ab_und_sagt_an(cfg):
    from assistent.werkzeuge import Werkzeuge

    ansagen = []
    w = Werkzeuge(cfg, ansage=ansagen.append)
    assert "gestellt" in w.ausfuehren("timer_stellen", {"sekunden": 1, "name": "Tee"})
    assert "Tee" in w.ausfuehren("timer_auflisten", {})
    time.sleep(1.3)
    assert ansagen == ["Dein Timer Tee ist abgelaufen."]
    assert w.ausfuehren("timer_auflisten", {}) == "Keine Timer aktiv."


def test_timer_loeschen(cfg):
    from assistent.werkzeuge import Werkzeuge

    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.ausfuehren("timer_stellen", {"sekunden": 100, "name": "Pizza"})
    assert "gelöscht" in w.ausfuehren("timer_loeschen", {"name": "pizza"})
    assert not w.timer


def test_notizen_erscheinen_im_kontext(cfg):
    from assistent.gehirn import Gehirn
    from assistent.werkzeuge import Werkzeuge

    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.ausfuehren("notiz_merken", {"text": "Ben trinkt Kaffee schwarz."})
    g = Gehirn(cfg, w, client=object())
    assert "Ben trinkt Kaffee schwarz." in g._system()[0]["text"]
    assert "Uhr" in g._system()[1]["text"]
    w.ausfuehren("notiz_loeschen", {"stichwort": "kaffee"})
    assert w.notizen() == []


def test_wetter_mit_attrappe(cfg):
    from assistent.werkzeuge import Werkzeuge

    def antwort(req):
        assert req.url.host == "api.open-meteo.com"
        return httpx.Response(200, json={
            "current": {"temperature_2m": 3.1, "apparent_temperature": 0.2, "weather_code": 61,
                        "wind_speed_10m": 12, "relative_humidity_2m": 88},
            "daily": {"time": ["2026-12-05"], "weather_code": [63], "temperature_2m_max": [4.0],
                      "temperature_2m_min": [-1.0], "precipitation_probability_max": [80],
                      "precipitation_sum": [3.2], "sunrise": ["2026-12-05T07:58"],
                      "sunset": ["2026-12-05T15:55"]},
        })

    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.http = httpx.Client(transport=httpx.MockTransport(antwort))
    d = json.loads(w.ausfuehren("wetter", {"tage": 1}))
    assert d["jetzt"]["wetter"] == "leichter Regen"
    assert d["vorhersage"][0]["tag"] == "heute, Samstag 5.12."


def _ha_attrappe(cfg, template_ok=True):
    from assistent.werkzeuge import Werkzeuge

    cfg["homeassistant"].update(url="http://ha:8123", token="x")
    aufrufe = []
    zustaende = [
        {"entity_id": "light.decke", "state": "off", "attributes": {"friendly_name": "Deckenlicht"}},
        {"entity_id": "sensor.temp_bad", "state": "21.5",
         "attributes": {"friendly_name": "Temperatur Bad", "unit_of_measurement": "°C"}},
        {"entity_id": "lock.haustuer", "state": "locked", "attributes": {"friendly_name": "Haustür"}},
    ]

    def antwort(req):
        aufrufe.append((req.method, req.url.path, req.content))
        assert req.headers["authorization"] == "Bearer x"
        if req.url.path == "/api/template":
            if not template_ok:
                return httpx.Response(400, text="Fehler")
            vorlage = json.loads(req.content)["template"]
            assert "area_name" in vorlage and '"light"' in vorlage and "lock" not in vorlage
            return httpx.Response(200, text=json.dumps([
                {"entity_id": "light.decke", "name": "Deckenlicht", "zustand": "off", "bereich": "Wohnzimmer", "einheit": ""},
                {"entity_id": "sensor.temp_bad", "name": "Temperatur Bad", "zustand": "21.5", "bereich": "Bad", "einheit": "°C"},
            ]), headers={"content-type": "text/plain"})
        if req.url.path == "/api/states":
            return httpx.Response(200, json=zustaende)
        if req.url.path == "/api/conversation/process":
            body = json.loads(req.content)
            assert body["language"] == "de" and body["agent_id"] == "conversation.home_assistant"
            return httpx.Response(200, json={"response": {
                "response_type": "action_done", "language": "de",
                "data": {"targets": [], "success": [{"name": "Deckenlicht", "type": "entity", "id": "light.decke"}],
                         "failed": []},
                "speech": {"plain": {"speech": "Licht ausgeschaltet", "extra_data": None}}},
                "conversation_id": "abc"})
        return httpx.Response(200, json=[])

    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.ha_http = httpx.Client(transport=httpx.MockTransport(antwort))
    return w, aufrufe


def test_homeassistant_befehl_ueber_assist(cfg):
    w, aufrufe = _ha_attrappe(cfg)
    namen = [d["name"] for d in w.definitionen()]
    assert {"smarthome_befehl", "smarthome_geraete", "smarthome_steuern"} <= set(namen)
    erg = json.loads(w.ausfuehren("smarthome_befehl", {"befehl": "Schalte das Licht im Wohnzimmer aus"}))
    assert erg == {"typ": "action_done", "antwort_von_home_assistant": "Licht ausgeschaltet",
                   "erfolgreich": ["Deckenlicht"]}
    assert json.loads(aufrufe[-1][2])["text"] == "Schalte das Licht im Wohnzimmer aus"


def test_homeassistant_geraete_mit_raeumen(cfg):
    w, _ = _ha_attrappe(cfg)
    bad = json.loads(w.ausfuehren("smarthome_geraete", {"bereich": "bad"}))
    assert bad == [{"entity_id": "sensor.temp_bad", "name": "Temperatur Bad", "zustand": "21.5",
                    "bereich": "Bad", "einheit": "°C"}]


def test_homeassistant_fallback_ohne_template_und_sperren(cfg):
    w, aufrufe = _ha_attrappe(cfg, template_ok=False)
    geraete = json.loads(w.ausfuehren("smarthome_geraete", {}))
    assert [g["entity_id"] for g in geraete] == ["light.decke", "sensor.temp_bad"]
    assert "nicht freigegeben" in w.ausfuehren(
        "smarthome_steuern", {"domain": "lock", "dienst": "unlock", "entity_id": "lock.haustuer"})
    w.ausfuehren("smarthome_steuern", {"domain": "light", "dienst": "turn_on",
                                       "entity_id": "light.decke", "daten": {"brightness_pct": 40}})
    assert aufrufe[-1][1] == "/api/services/light/turn_on"
    assert json.loads(aufrufe[-1][2]) == {"entity_id": "light.decke", "brightness_pct": 40}


def test_smarthome_hinweis_nur_mit_ha(cfg):
    from assistent.gehirn import Gehirn
    from assistent.werkzeuge import Werkzeuge

    assert "Home Assistant" not in Gehirn(cfg, Werkzeuge(cfg, ansage=print), client=object())._system()[0]["text"]
    w, _ = _ha_attrappe(cfg)
    assert "smarthome_befehl" in Gehirn(cfg, w, client=object())._system()[0]["text"]


# ---------------------------------------------------------------- Gehirn gegen Attrappen-API

def _sse(ereignisse):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in ereignisse).encode()


def _nachricht(bloecke, stop):
    ev = [{"type": "message_start", "message": {
        "id": "msg_x", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [], "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 1}}}]
    for i, (start, deltas) in enumerate(bloecke):
        ev.append({"type": "content_block_start", "index": i, "content_block": start})
        for d in deltas:
            ev.append({"type": "content_block_delta", "index": i, "delta": d})
        ev.append({"type": "content_block_stop", "index": i})
    ev.append({"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
               "usage": {"output_tokens": 20}})
    ev.append({"type": "message_stop"})
    return _sse(ev)


def _text(t):
    return ({"type": "text", "text": ""}, [{"type": "text_delta", "text": t}])


class AttrappenAPI:
    def __init__(self, antworten):
        self.antworten = list(antworten)
        self.anfragen = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                laenge = int(self.headers["Content-Length"])
                api.anfragen.append(json.loads(self.rfile.read(laenge)))
                body = api.antworten.pop(0)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


def test_gehirn_werkzeug_runde_und_verlauf(cfg):
    import anthropic
    from assistent.gehirn import Gehirn
    from assistent.werkzeuge import Werkzeuge

    api = AttrappenAPI([
        _nachricht([
            _text("Klar, ich stelle den Timer."),
            ({"type": "tool_use", "id": "toolu_1", "name": "timer_stellen", "input": {}},
             [{"type": "input_json_delta", "partial_json": '{"sekunden": 600, "name": "Nudeln"}'}]),
        ], "tool_use"),
        _nachricht([_text("Der Timer für die Nudeln läuft, zehn Minuten.")], "end_turn"),
        _nachricht([_text("Noch knapp zehn Minuten.")], "end_turn"),
    ])
    w = Werkzeuge(cfg, ansage=lambda t: None)
    g = Gehirn(cfg, w, client=anthropic.Anthropic(api_key="test", base_url=api.url, max_retries=0))

    gesprochen = []
    s = SatzSplitter(gesprochen.append)
    antwort = g.fragen("Stell einen Timer für die Nudeln, zehn Minuten", s.feed)
    s.flush()
    assert gesprochen == ["Klar, ich stelle den Timer.", "Der Timer für die Nudeln läuft, zehn Minuten."]
    assert "Nudeln" in w.timer
    assert "timer_stellen" in antwort or "Timer" in antwort

    zweite = api.anfragen[1]
    assert zweite["messages"][-1]["content"][0]["type"] == "tool_result"
    assert "gestellt" in zweite["messages"][-1]["content"][0]["content"]
    assert any(t.get("type") == "web_search_20250305" for t in zweite["tools"])

    g.fragen("Wie lange noch?", lambda t: None)
    dritte = api.anfragen[2]
    assert [m["role"] for m in dritte["messages"]] == ["user", "assistant", "user", "assistant", "user"]
    assert "Laufende Timer" in dritte["system"][1]["text"]
    w.ausfuehren("timer_loeschen", {"name": "alle"})


def test_gehirn_websuche_bloecke_bleiben_im_verlauf(cfg):
    import anthropic
    from assistent.gehirn import Gehirn
    from assistent.werkzeuge import Werkzeuge

    ergebnis = {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
        {"type": "web_search_result", "url": "https://example.org", "title": "Beispiel",
         "encrypted_content": "GEHEIM123", "page_age": None}]}
    api = AttrappenAPI([
        _nachricht([
            _text("Moment, ich schau nach."),
            ({"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {}},
             [{"type": "input_json_delta", "partial_json": '{"query": "Bundesliga heute"}'}]),
            (ergebnis, []),
            _text("Leipzig hat zwei zu eins gewonnen."),
        ], "end_turn"),
        _nachricht([_text("Gern.")], "end_turn"),
    ])
    g = Gehirn(cfg, Werkzeuge(cfg, ansage=lambda t: None),
               client=anthropic.Anthropic(api_key="test", base_url=api.url, max_retries=0))
    gesprochen = []
    s = SatzSplitter(gesprochen.append)
    g.fragen("Wie hat Leipzig gespielt?", s.feed)
    s.flush()
    assert gesprochen == ["Moment, ich schau nach.", "Leipzig hat zwei zu eins gewonnen."]

    g.fragen("Danke dir vielmals", lambda t: None)
    assistent_inhalt = api.anfragen[1]["messages"][1]["content"]
    typen = [b["type"] for b in assistent_inhalt]
    assert typen == ["text", "server_tool_use", "web_search_tool_result", "text"]
    assert assistent_inhalt[2]["content"][0]["encrypted_content"] == "GEHEIM123"


def test_gehirn_abbruch(cfg):
    import anthropic
    from assistent.gehirn import Gehirn
    from assistent.werkzeuge import Werkzeuge

    api = AttrappenAPI([_nachricht([_text("Eins. "), _text("Zwei.")], "end_turn")])
    g = Gehirn(cfg, Werkzeuge(cfg, ansage=lambda t: None),
               client=anthropic.Anthropic(api_key="test", base_url=api.url, max_retries=0))
    stopp = threading.Event()
    stopp.set()
    assert g.fragen("Zähl", lambda t: None, stopp) == ""
    assert g.runden == []


def test_gedaechtnis_meldet_runden_und_restzeit(cfg):
    """Die App zeichnet daraus den Balken „das weiß der Assistent noch“."""
    import anthropic
    from assistent.gehirn import Gehirn
    from assistent.werkzeuge import Werkzeuge

    cfg["claude"]["verlauf_minuten"], cfg["claude"]["max_runden"] = 5, 3
    g = Gehirn(cfg, Werkzeuge(cfg, ansage=lambda t: None), client=anthropic.Anthropic(api_key="test", max_retries=0))
    assert g.gedaechtnis() == {"runden": 0, "rest_s": 0}
    g.runden = [[{"role": "user", "content": str(i)}, {"role": "assistant", "content": "a"}] for i in range(4)]
    g.letzte_aktivitaet = time.monotonic() - 60
    j = g.gedaechtnis()
    assert j["runden"] == 3 and 235 <= j["rest_s"] <= 240          # nie mehr als max_runden, Rest ab der letzten Antwort
    g.letzte_aktivitaet = time.monotonic() - 301                   # abgelaufen: vergessen
    assert g.gedaechtnis() == {"runden": 0, "rest_s": 0}


# ---------------------------------------------------------------- geplante Aktionen

def _ha_werkzeuge(cfg, ansagen, antwort_typ="action_done"):
    from assistent.werkzeuge import Werkzeuge

    cfg["homeassistant"].update(url="http://ha:8123", token="x")
    w = Werkzeuge(cfg, ansage=ansagen.append)
    w.ha_aufrufe = []

    def fake_ha(methode, pfad, **kw):
        w.ha_aufrufe.append((methode, pfad, kw.get("json")))
        if pfad == "/api/conversation/process":
            return {"response": {"response_type": antwort_typ,
                                 "speech": {"plain": {"speech": "Erledigt"}}}}
        return []
    w._ha = fake_ha
    return w


def test_aktion_planen_fuehrt_spaeter_aus(cfg):
    ansagen = []
    w = _ha_werkzeuge(cfg, ansagen)
    assert "aktion_planen" in [d["name"] for d in w.definitionen()]
    ergebnis = w.ausfuehren("aktion_planen", {
        "name": "Bürolicht an", "sekunden": 1,
        "aktionen": [{"werkzeug": "smarthome_befehl", "eingabe": {"befehl": "Schalte das Licht im Büro an"}}],
    })
    assert "Geplant" in ergebnis and w.aktion_ausgefuehrt
    assert w.ha_aufrufe == []                      # noch nicht ausgeführt
    assert "geplante Aktion" in w.ausfuehren("timer_auflisten", {})
    w.aktion_ausgefuehrt = False
    time.sleep(1.4)
    assert w.ha_aufrufe[0][2]["text"] == "Schalte das Licht im Büro an"
    assert ansagen == []                           # Erfolg: still, kein Alarm
    assert not w.aktion_ausgefuehrt                # beeinflusst laufende Gespräche nicht
    assert not w.timer


def test_aktion_planen_mehrere_aktionen_mit_nachricht(cfg):
    ansagen = []
    w = _ha_werkzeuge(cfg, ansagen)
    w.ausfuehren("aktion_planen", {
        "name": "Gute Nacht", "sekunden": 1, "nachricht": "Gute Nacht!",
        "aktionen": [
            {"werkzeug": "smarthome_steuern", "eingabe": {"domain": "light", "dienst": "turn_off",
                                                           "entity_id": "light.wohnzimmer"}},
            {"werkzeug": "lautstaerke_setzen", "eingabe": {"prozent": 30}},
        ]})
    time.sleep(1.4)
    assert w.ha_aufrufe == [("GET", "/api/states/light.wohnzimmer", None),     # gibt es das Gerät?
                            ("POST", "/api/services/light/turn_off", {"entity_id": "light.wohnzimmer"})]
    assert ansagen == ["Gute Nacht!"]


def test_aktion_planen_fehler_wird_angesagt(cfg):
    ansagen = []
    w = _ha_werkzeuge(cfg, ansagen, antwort_typ="error")
    w.ausfuehren("aktion_planen", {"name": "Garage", "sekunden": 1,
                                   "aktionen": [{"werkzeug": "smarthome_befehl", "eingabe": {"befehl": "Öffne Garage"}}]})
    time.sleep(1.4)
    assert ansagen == ["Die geplante Aktion Garage hat nicht geklappt."]


def test_aktion_planen_prueft_eingaben_und_laesst_sich_loeschen(cfg):
    ansagen = []
    w = _ha_werkzeuge(cfg, ansagen)
    assert "kann nicht geplant" in w.ausfuehren("aktion_planen", {
        "name": "x", "sekunden": 5, "aktionen": [{"werkzeug": "notiz_loeschen", "eingabe": {"stichwort": "a"}}]})
    assert "Ungültige Zeit" in w.ausfuehren("aktion_planen", {
        "name": "x", "aktionen": [{"werkzeug": "lautstaerke_setzen", "eingabe": {"prozent": 5}}]})
    assert "nicht verstanden" in w.ausfuehren("aktion_planen", {
        "name": "x", "uhrzeit": "abends", "aktionen": [{"werkzeug": "lautstaerke_setzen", "eingabe": {"prozent": 5}}]})
    assert "Geplant" in w.ausfuehren("aktion_planen", {
        "name": "Rollos", "uhrzeit": "22:00",
        "aktionen": [{"werkzeug": "smarthome_befehl", "eingabe": {"befehl": "Schließe die Rollos"}}]})
    rest = w.timer["Rollos"][0] - time.time()
    assert 0 < rest <= 24 * 3600
    assert "gelöscht" in w.ausfuehren("timer_loeschen", {"name": "rollos"})
    assert not w.timer


def test_aktion_planen_ohne_home_assistant_nur_lautstaerke(cfg):
    from assistent.werkzeuge import Werkzeuge

    w = Werkzeuge(cfg, ansage=lambda t: None)
    d = {x["name"]: x for x in w.definitionen()}
    enum = d["aktion_planen"]["input_schema"]["properties"]["aktionen"]["items"]["properties"]["werkzeug"]["enum"]
    assert enum == ["lautstaerke_setzen"]
    assert "kann nicht geplant" in w.ausfuehren("aktion_planen", {
        "name": "x", "sekunden": 5, "aktionen": [{"werkzeug": "smarthome_befehl", "eingabe": {"befehl": "a"}}]})



def test_aussprache_woerterbuch():
    from assistent.sprechen import fuer_sprache, woerterbuch_setzen

    woerterbuch_setzen({"Showbiz": "Showgeschäft", "Toyota": "Tojota", "Show": "Schau"})
    try:
        assert fuer_sprache("Er ist aus der Showbiz-Welt bekannt.") == "Er ist aus der Showgeschäft-Welt bekannt."
        assert fuer_sprache("Bei TOYOTA und in der Show.") == "Bei Tojota und in der Schau."
        assert fuer_sprache("Showroom bleibt") == "Showroom bleibt"   # nur ganze Wörter
    finally:
        woerterbuch_setzen({})
    assert fuer_sprache("Showbiz") == "Showbiz"



def test_jahreszahlen_gesprochen():
    from assistent.sprechen import fuer_sprache, jahreszahl

    assert jahreszahl(1995) == "neunzehnhundertfünfundneunzig"
    assert jahreszahl(1901) == "neunzehnhunderteins"
    assert jahreszahl(1800) == "achtzehnhundert"
    assert jahreszahl(1111) == "elfhundertelf"
    assert jahreszahl(1969) == "neunzehnhundertneunundsechzig"
    assert fuer_sprache("Er wurde 1969 geboren, 1975 nicht.") == \
        "Er wurde neunzehnhundertneunundsechzig geboren, neunzehnhundertfünfundsiebzig nicht."
    # nicht anfassen: 2000er, Tausenderpunkte, Kommazahlen, lange Zahlen
    assert fuer_sprache("Im Jahr 2007 waren es 1.500 Leute, 1,5 Liter, Nummer 12345.") == \
        "Im Jahr 2007 waren es 1.500 Leute, 1,5 Liter, Nummer 12345."



def test_doppelter_block_in_config_faellt_auf():
    import pytest

    from assistent.config import yaml_laden

    assert yaml_laden("assistent:\n  name: Jarvis\n")["assistent"]["name"] == "Jarvis"
    with pytest.raises(ValueError, match="'assistent' steht doppelt \\(Zeile 1 und 3\\)"):
        yaml_laden("assistent:\n  name: Jarvis\nassistent:\n  zusatz_regeln: Kurz.\n")


def test_splitter_erster_teil_frueh_am_komma():
    lang = ("Weil meine Suche nach aktuellen Daten gerade nicht funktioniert hat – das kann verschiedene "
            "Gründe haben, vielleicht auch ein technisches Problem. Aber ich kenne mich aus.")
    assert saetze([lang]) == ["Weil meine Suche nach aktuellen Daten gerade nicht funktioniert hat",
                              "das kann verschiedene Gründe haben, vielleicht auch ein technisches Problem.",
                              "Aber ich kenne mich aus."]
    assert saetze(list(lang))[0] == "Weil meine Suche nach aktuellen Daten gerade nicht funktioniert hat"
    assert saetze(["Erledigt, Licht ist aus."]) == ["Erledigt, Licht ist aus."]
    assert saetze(["Es sind heute 1,5 Grad mehr als gestern."]) == ["Es sind heute 1,5 Grad mehr als gestern."]


def test_splitter_teilt_lange_saetze_spaeter_am_komma():
    lang = ("Okay. Analysten wie Citigroup, Bernstein oder Galaxy Digital sehen für das kommende Jahr Ziele "
            "zwischen 113.000 und 250.000 Dollar, während Skeptiker auch 23.000 Euro oder weniger für möglich halten.")
    teile = saetze([lang])
    assert len(teile) == 3 and all(len(t) < 130 for t in teile)
    assert teile[2].startswith("während Skeptiker")


@pytest.mark.parametrize("text, gesprochen", [
    ("Morgen wird es klar ☀️. Viel Spaß! 🍎👨‍🍳", "Morgen wird es klar. Viel Spaß!"),
    ("❤️ 👍🏽 Hallo 🇩🇪 Ben", "Hallo Ben"), ("Nummer 1️⃣ gewinnt ✅", "Nummer 1 gewinnt"),
    ("😅", ""), (" 😅 !", ""), ("Äpfel – „Boskop“, Käse & Öl", "Äpfel – „Boskop“, Käse und Öl")])
def test_emojis_werden_nicht_vorgelesen(text, gesprochen):
    """Ben, 22.12.2026: Emojis dürfen nicht vorgelesen werden."""
    from assistent.sprechen import fuer_sprache

    assert fuer_sprache(text) == gesprochen
