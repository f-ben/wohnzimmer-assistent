"""Kleine und andere Modelle am lokalen Gehirn: SmolLM3, Nemotron, Qwen 2.5, LFM – Werkzeuge als Text,
Denkmodelle, Aufträge ohne Werkzeugaufruf, Kompaktmodus. Qwen4 (groß, Werkzeuge nativ) muss dabei unverändert laufen."""
from __future__ import annotations

import json

import pytest

from assistent.config import STANDARD, _mischen
from assistent.gehirn import (AufrufFilter, GehirnLokal, GehirnOpenAI, als_text_verlauf, aufrufe_aus_text,
                              bild_suchbegriff, modell_groesse, such_begriff)
from assistent.werkzeuge import Werkzeuge, _zeitraum

from .test_lokal import Attrappe, _aufrufe, _sse, _text

NAMEN = {"smarthome_befehl", "websuche", "einkaufsliste_hinzufuegen", "timer_stellen"}


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"modell": "Qwen4-35B-A3B"}})
    c["daten_ordner"] = tmp_path
    c["websuche"]["anbieter"] = "aus"
    c["einkaufsliste"]["quelle"] = "lokal"
    return c


def _gehirn(cfg, antworten, modell=None, werkzeuge=None, ha=False):
    api = Attrappe(antworten)
    cfg["lokal"]["url"] = api.url
    if modell:
        cfg["lokal"]["modell"] = modell
    if werkzeuge:
        cfg["lokal"]["werkzeuge"] = werkzeuge
    befehle = []
    if ha:
        cfg["homeassistant"] = dict(cfg["homeassistant"], url="http://ha.invalid", token="t")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    if ha:
        def ha_antwort(methode, pfad, json=None, **_):
            befehle.append(json["text"])
            return {"response": {"response_type": "action_done", "data": {"success": [{"name": "Büro"}]},
                                 "speech": {"plain": {"speech": "Licht eingeschaltet"}}}}
        w._ha = ha_antwort
    return GehirnLokal(cfg, w), api, w, befehle


def _json(obj) -> bytes:
    return json.dumps(obj).encode()


def _antwort(inhalt: str) -> bytes:
    return _json({"choices": [{"message": {"role": "assistant", "content": inhalt}}]})


# ---------------------------------------------------------------- Aufrufe im Text

def _filtern(*stuecke):
    f = AufrufFilter()
    raus = "".join(f.feed(s) for s in stuecke) + f.flush()
    return raus, f


def test_filter_versteckt_tool_call_auch_mit_leerzeichen_und_ueber_stueckgrenzen():
    # SmolLM3 (quantisiert) schrieb "< tool_call >" und "< /tool_call>"
    raus, f = _filtern("Moment, ich schau nach.\n< too", "l_call >\n{\"name\": \"websuche\", ",
                       "\"arguments\": {\"anfrage\": \"Raumfahrt\"}}\n< /tool", "_call>")
    assert raus.strip() == "Moment, ich schau nach."
    assert aufrufe_aus_text(f.aufrufe_text[0], NAMEN) == [("websuche", {"anfrage": "Raumfahrt"})]


def test_filter_laesst_normalen_text_und_kleiner_zeichen_durch():
    raus, f = _filtern("Spinnen haben ", "8 Beine, ", "und 3 < 5 stimmt auch.")
    assert raus == "Spinnen haben 8 Beine, und 3 < 5 stimmt auch."
    assert f.aufrufe_text == [] and f.roh_text == ""


def test_filter_verschluckt_nachgeahmte_ergebnisse_und_hinweise():
    raus, _ = _filtern("<tool_response>\n{\"treffer\": []}\n</tool_response>\n",
                       "[Stand jetzt, nicht Teil der Frage: 11:33 Uhr.]\n",
                       "Ergebnis von smarthome_befehl: erledigt\n", "Das Licht ist aus.")
    assert raus.strip() == "Das Licht ist aus."


def test_filter_verschluckt_fette_tool_call_marke():
    # SmolLM3 (19.12.2026): „**tool_call**“ stand als erste Zeile in der Antwort der App
    raus, _ = _filtern("**tool", "_call**\n", "Hier ist der Kuchen.")
    assert raus.strip() == "Hier ist der Kuchen."
    raus, _ = _filtern("Tool call\nOkay.")
    assert raus.strip() == "Okay."
    assert _filtern("Toolbox ist ein Wort.")[0] == "Toolbox ist ein Wort."


def test_filter_wartet_wenn_ein_stueck_nur_klammer_oder_sterne_ist():
    # Regression (Pi, 19.12.2026): „[“ kam als eigenes Stück – „[Antworte jetzt auf die Frage …“ stand in der App
    assert _filtern("Die Adresse: x.html\n", "[", "Ant", "worte jetzt auf die Frage.")[0] == "Die Adresse: x.html\n"
    assert _filtern("Ok\n", "**", "Ergebnis", "\n", "Hallo")[0] == "Ok\nHallo"
    assert _filtern("Ok\n", "*", "*tool", "_call**\n", "Hallo")[0] == "Ok\nHallo"
    # normale Zeilen mit Stern oder Klammer am Anfang bleiben
    assert _filtern("Zutaten:\n", "**", "Mehl**", " und Zucker")[0] == "Zutaten:\n**Mehl** und Zucker"
    assert _filtern("[", "Name] fehlt")[0] == "[Name] fehlt"


def test_filter_verschluckt_ueberschrift_ergebnis():
    # SmolLM3 nach einer Websuche (19.12.2026): „### Ergebnis“ als erste Zeile der Antwort
    raus, _ = _filtern("### Ergeb", "nis\n", "Heute gibt es Neues über Otto Waalkes.")
    assert raus.strip() == "Heute gibt es Neues über Otto Waalkes."
    assert _filtern("**Ergebnisse:**\nZwei Treffer.")[0].strip() == "Zwei Treffer."
    # ein echter Satz mit „Ergebnis“ bleibt
    assert _filtern("Ergebnis: Bayern gewinnt 2 zu 1.")[0] == "Ergebnis: Bayern gewinnt 2 zu 1."
    assert _filtern("Ergebnisse gibt es morgen.")[0] == "Ergebnisse gibt es morgen."


def test_filter_haelt_zeile_zurueck_die_wie_ein_aufruf_beginnt():
    # Nemotron ohne Denkphase: "websuche{anfrage:<|"|>…<|"|>}"
    raus, f = _filtern("Moment.\n", 'websuche{anfrage:<|"|>raumfahrt<|"|>,zeitraum:<|"|>woche<|"|>}')
    assert raus.strip() == "Moment."
    assert aufrufe_aus_text(f.roh_text, NAMEN) == [("websuche", {"anfrage": "raumfahrt", "zeitraum": "woche"})]


def test_filter_verschluckt_schliessende_marke_ohne_oeffnende():
    # SmolLM3 begann eine Antwort mit „</tool_call>“ – sie stand so in der App (19.12.2026)
    raus, f = _filtern("</tool", "_call>\nIch habe die Zutaten auf die Einkaufsliste gesetzt.")
    assert raus == "Ich habe die Zutaten auf die Einkaufsliste gesetzt." and f.aufrufe_text == []
    raus, _ = _filtern("Erledigt.</tool_call> Sonst noch was?")
    assert raus == "Erledigt. Sonst noch was?"


def test_aufrufe_aus_text_formate():
    assert aufrufe_aus_text('```json\n{"name": "timer_stellen", "arguments": {"sekunden": 60, "name": "Ei"}}\n```',
                            NAMEN) == [("timer_stellen", {"sekunden": 60, "name": "Ei"})]
    zwei = '{"name": "websuche", "arguments": {"anfrage": "a"}}\n{"name": "websuche", "parameters": {"anfrage": "b"}}'
    assert [a[1]["anfrage"] for a in aufrufe_aus_text(zwei, NAMEN)] == ["a", "b"]
    assert aufrufe_aus_text('{"function": {"name": "websuche", "arguments": "{\\"anfrage\\": \\"x\\"}"}}',
                            NAMEN) == [("websuche", {"anfrage": "x"})]
    # Unbekannte Werkzeuge oder bloßes JSON werden nie ausgeführt
    assert aufrufe_aus_text('{"name": "rm_rf", "arguments": {}}', NAMEN) == []
    assert aufrufe_aus_text('{"temperatur": 21}', NAMEN) == []


def test_text_verlauf_ohne_tool_rolle():
    verlauf = als_text_verlauf([
        {"role": "system", "content": "S"}, {"role": "user", "content": "Frage"},
        {"role": "assistant", "content": "Moment.", "tool_calls": [
            {"id": "a", "type": "function", "function": {"name": "websuche", "arguments": '{"anfrage": "x"}'}},
            {"id": "b", "type": "function", "function": {"name": "wetter", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "a", "content": "T1"}, {"role": "tool", "tool_call_id": "b", "content": "T2"},
    ])
    assert [m["role"] for m in verlauf] == ["system", "user", "assistant", "user"]
    assert '<tool_call>\n{"name": "websuche", "arguments": {"anfrage": "x"}}\n</tool_call>' in verlauf[2]["content"]
    assert "Ergebnis von websuche:\nT1" in verlauf[3]["content"] and "Ergebnis von wetter:\nT2" in verlauf[3]["content"]
    assert verlauf[3]["content"].count("Antworte jetzt") == 1 and "<tool_response>" not in verlauf[3]["content"]


# ---------------------------------------------------------------- Werkzeuge nativ oder als Text

@pytest.mark.werkzeuge_pruefen
@pytest.mark.parametrize("tokens, modus", [((249, 249, 249), "text"), ((17, 208), "nativ"),
                                           ((69, 69, 214), "vorlage")])
def test_pruefung_ob_der_server_werkzeuge_nutzt(cfg, tokens, modus):
    # Unsloth Studio mit SmolLM3 rechnete mit und ohne Werkzeugliste 249 Tokens: es gab sie nicht ans Modell.
    # Jan mit SmolLM3 (19.12.2026): "tools" 69/69, über die Vorlage (chat_template_kwargs.xml_tools) 214 Tokens
    g, api, _, _ = _gehirn(cfg, [_json({"usage": {"prompt_tokens": t}}) for t in tokens] + [_text("Hallo.")])
    g.fragen("Hallo", lambda t: None)
    assert "tools" not in api.anfragen[0] and "tools" in api.anfragen[1]
    assert g._werkzeuge_modus() == modus
    frage = api.anfragen[len(tokens)]
    assert ("tools" in frage) == (modus == "nativ")
    assert ("<tools>" in frage["messages"][0]["content"]) == (modus == "text")
    if len(tokens) == 3:   # Vorlage wurde geprüft
        assert [w["name"] for w in api.anfragen[2]["chat_template_kwargs"]["xml_tools"]] == \
            [x["function"]["name"] for x in api.anfragen[1]["tools"]]
    assert ("xml_tools" in (frage.get("chat_template_kwargs") or {})) == (modus == "vorlage")


@pytest.mark.werkzeuge_pruefen
def test_pruefung_im_zweifel_nativ(cfg):
    g, api, _, _ = _gehirn(cfg, [b"kein json", b"kein json", _text("Hallo.")])
    g.fragen("Hallo", lambda t: None)
    assert g._werkzeuge_modus() == "nativ"


@pytest.mark.werkzeuge_pruefen
def test_openai_wird_nie_geprueft(cfg):
    cfg["openai"]["url"] = "http://127.0.0.1:9/v1"
    g = GehirnOpenAI(cfg, Werkzeuge(cfg, ansage=lambda t: None))
    assert g._werkzeuge_modus() == "nativ" and g.OHNE_DENKEN == {}


def test_textmodus_ganzer_ablauf(cfg):
    g, api, w, _ = _gehirn(cfg, [
        _text("Mach ich.\n<tool_call>\n", '{"name": "timer_stellen", "arguments": {"sekunden": 60, "name": "Ei"}}',
              "\n</tool_call>"),
        _text("Der Timer läuft."),
    ], werkzeuge="text")
    gesagt = []
    antwort = g.fragen("Stell einen Timer für das Ei auf eine Minute", gesagt.append)
    assert "Ei" in w.timer
    assert "tool_call" not in "".join(gesagt) and "Der Timer läuft." in antwort
    erste, zweite = api.anfragen
    assert "tools" not in erste and '"name": "timer_stellen"' in erste["messages"][0]["content"]
    assert [m["role"] for m in zweite["messages"]] == ["system", "user", "assistant", "user"]
    assert zweite["messages"][-1]["content"].startswith("Ergebnis von timer_stellen:")
    w.ausfuehren("timer_loeschen", {"name": "alle"})


def test_gleiche_aufrufe_nur_einmal(cfg):
    # SmolLM3 schrieb denselben Aufruf 24-mal in eine Antwort
    aufruf = '<tool_call>{"name": "notiz_merken", "arguments": {"text": "Ben mag Tee"}}</tool_call>\n'
    g, api, w, _ = _gehirn(cfg, [_text(aufruf * 24), _text("Gemerkt.")], werkzeuge="text")
    g.fragen("Merk dir, dass Ben Tee mag", lambda t: None)
    assert w.notizen() == ["Ben mag Tee"]


# ---------------------------------------------------------------- Denkmodelle

def test_leere_antwort_zweiter_versuch_ohne_denken_mit_mehr_platz(cfg):
    # Nemotron/LFM: alle Tokens gingen ins Denken (reasoning_content), Antwort leer, Ende "length"
    denken = _sse([{"choices": [{"index": 0, "delta": {"reasoning_content": "hmm " * 50}}]},
                   {"choices": [{"index": 0, "delta": {}, "finish_reason": "length"}]}])
    g, api, _, _ = _gehirn(cfg, [denken, _text("Acht Beine."), _text("Sechs.")])
    assert g.fragen("Wie viele Beine hat eine Spinne?", lambda t: None) == "Acht Beine."
    zweite = api.anfragen[1]
    assert zweite["chat_template_kwargs"] == {"enable_thinking": False}
    assert zweite["max_tokens"] == 4 * api.anfragen[0]["max_tokens"]
    assert zweite["messages"][0]["content"].endswith("/no_think")
    # hat geholfen → bleibt so, kein leerer erster Versuch mehr
    g.fragen("Und ein Käfer?", lambda t: None)
    assert len(api.anfragen) == 3 and api.anfragen[2]["chat_template_kwargs"] == {"enable_thinking": False}


def test_normale_antwort_ohne_denk_zusatz(cfg):
    # Qwen4 auf Basalt: nichts davon darf in normale Anfragen geraten
    g, api, _, _ = _gehirn(cfg, [_text("Acht.")])
    g.fragen("Wie viele Beine hat eine Spinne?", lambda t: None)
    a = api.anfragen[0]
    assert "chat_template_kwargs" not in a and a["max_tokens"] == 800
    assert not a["messages"][0]["content"].endswith("/no_think") and "tools" in a


# ---------------------------------------------------------------- Aufträge ohne Werkzeugaufruf

def test_einkaufsliste_behauptet_aber_nicht_aufgerufen_wird_erinnert(cfg):
    # Nemotron: "Ja, Zutaten sind hinzugefügt." – ohne einkaufsliste_hinzufuegen aufzurufen
    g, api, w, _ = _gehirn(cfg, [
        _text("Ja, Zutaten sind hinzugefügt."),
        _aufrufe(("einkaufsliste_hinzufuegen", {"artikel": ["Mehl", "Zucker"]})),
        _text("Mehl und Zucker stehen drauf."),
    ])
    gesagt = []
    g.fragen("Setz Mehl und Zucker auf die Einkaufsliste", gesagt.append)
    assert "hinzugefügt" not in "".join(gesagt)          # die falsche Behauptung wurde nie vorgelesen
    assert "Mehl und Zucker stehen drauf." in "".join(gesagt)
    assert "NICHT erledigt" in api.anfragen[1]["messages"][-1]["content"]
    assert set(w._w_einkaufsliste_anzeigen()["artikel"]) >= {"Mehl", "Zucker"}


def test_rueckfrage_geht_ohne_erinnerung_durch(cfg):
    g, api, _, _ = _gehirn(cfg, [_text("Welches Licht meinst du?")], ha=True)
    gesagt = []
    g.fragen("Mach das Licht an", gesagt.append)
    assert "".join(gesagt) == "Welches Licht meinst du?" and len(api.anfragen) == 1


def test_licht_notweg_ueber_home_assistant(cfg):
    # SmolLM3: "Das Licht im Büro ist an." und nach der Erinnerung "Schalte das Licht im Büro an." – ohne Aufruf
    g, api, _, befehle = _gehirn(cfg, [_text("Das Licht im Büro ist an."), _text("Schalte das Licht im Büro an.")],
                                 ha=True)
    gesagt = []
    g.fragen("Licht im Büro an", gesagt.append)
    assert befehle == ["Licht im Büro an"]
    assert g.quittung and "".join(gesagt).strip() == ""   # Ton wie sonst auch, nichts Falsches vorgelesen


def test_suchauftrag_notweg_sucht_selbst_und_laesst_zusammenfassen(cfg, monkeypatch):
    # Qwen 2.5 1,5B erfand Raumfahrt-Nachrichten, statt zu suchen
    g, api, w, _ = _gehirn(cfg, [_text("Die NASA hat Perseverance gestartet."), _text("Ich suche gleich."),
                                 _text("Laut tagesschau.de hat BepiColombo den Merkur erreicht.")])
    w.web_aktiv = True
    gesucht = []
    monkeypatch.setattr(w, "_w_websuche", lambda anfrage, zeitraum=None: gesucht.append(anfrage) or {
        "treffer": [{"titel": "Raumfahrt", "url": "https://tagesschau.de", "auszug": "BepiColombo am Merkur"}]})
    gesagt = []
    g.fragen("Was gibt es Neues bei der Raumfahrt? Such im Internet und fass es zusammen.", gesagt.append)
    assert gesucht == ["Neuigkeiten bei der Raumfahrt"]
    assert "".join(gesagt).strip() == "Laut tagesschau.de hat BepiColombo den Merkur erreicht."


def test_einkaufsliste_notweg_fragt_nur_nach_json_liste(cfg):
    # Qwen 2.5 1,5B kam mit dem Werkzeug nicht klar, eine JSON-Liste schafft es (und trennt Mengen ab)
    g, api, w, _ = _gehirn(cfg, [
        _text("Ich füge die Zutaten hinzu."), _text("Ich werde sie hinzufügen."),
        _antwort('Hier: ["Äpfel", "2 kg", "120g Butter", "100g", "oder Zucker", "Butter"]'),
        _text("Äpfel, Butter und Zucker stehen auf der Liste."),
    ])
    g.fragen("Setz die Zutaten für Apfelkuchen auf die Einkaufsliste", lambda t: None)
    assert api.anfragen[2]["stream"] is False and "tools" not in api.anfragen[2]
    assert w._w_einkaufsliste_anzeigen()["artikel"] == ["Äpfel", "Butter", "Zucker"]


@pytest.mark.parametrize("satz", ["Setz den Link bitte auch auf die Einkaufsliste",
                                  "Setz die URL zum Rezept auf die Einkaufsliste",
                                  "Schreib die Adresse vom Rezept auf die Einkaufsliste"])
def test_einkaufsliste_notweg_nimmt_link_aus_der_vorigen_runde(cfg, satz):
    # Nemotron (19.12.2026): „Ich kann keine URLs als Artikel auf die Einkaufsliste setzen.“ – der Notweg setzte
    # danach nur die Zutaten noch einmal drauf, ohne den Link aus der Antwort davor
    rezept = "https://www.mamaskiste.de/rezept-der-saftigste-apfelkuchen/"
    g, api, w, _ = _gehirn(cfg, [
        _text("Ich kann leider keinen Link auf die Einkaufsliste setzen."),
        _text("Die Einkaufsliste ist nur für physische Artikel gedacht."),
        _antwort('["Äpfel", "Zucker"]'),                       # Link vergessen
        _text("Der Link steht jetzt auf der Liste."),
    ])
    w._w_einkaufsliste_hinzufuegen(["Äpfel (säuerlich) (700 g)", "Zucker (120 g)"])
    g.runden = [[{"role": "user", "content": "Such ein Rezept für Apfelkuchen"},
                 {"role": "tool", "tool_call_id": "1", "content": json.dumps(
                     {"treffer": [{"titel": "Chefkoch", "url": "https://www.chefkoch.de/x"}]})},
                 {"role": "tool", "tool_call_id": "2", "content": json.dumps({"url": rezept, "titel": "Apfelkuchen"})},
                 {"role": "assistant", "content": f"Das Rezept: {rezept}. Die Zutaten sind auf der Liste."}]]
    g.letzte_aktivitaet = __import__("time").monotonic()
    g.fragen(satz, lambda t: None)
    assert rezept in api.anfragen[2]["messages"][-1]["content"]
    assert w._w_einkaufsliste_anzeigen()["artikel"] == ["Äpfel (säuerlich) (700 g)", "Zucker (120 g)", rezept]


def test_letzter_link_bevorzugt_gelesene_seite_vor_suchtreffern():
    from assistent.gehirn import letzter_link
    assert letzter_link([{"role": "tool", "content": json.dumps({"url": "https://a.de/rezept"})},
                         {"role": "tool", "content": json.dumps({"treffer": [{"url": "https://b.de"}]})}]) \
        == "https://a.de/rezept"
    assert letzter_link([{"role": "assistant", "content": "Siehe https://c.de/x."}]) == "https://c.de/x"
    assert letzter_link([{"role": "assistant", "content": "kein Link"}, {"role": "tool", "content": "kaputt"}]) is None


def test_einkaufsliste_notweg_ohne_link_wunsch_haengt_keinen_an(cfg):
    g, api, w, _ = _gehirn(cfg, [_text("Erledigt."), _text("Erledigt."), _antwort('["Mehl"]'), _text("Mehl steht drauf.")])
    g.runden = [[{"role": "user", "content": "Rezept?"}, {"role": "assistant", "content": "https://a.de/rezept"}]]
    g.letzte_aktivitaet = __import__("time").monotonic()
    g.fragen("Setz Mehl auf die Einkaufsliste", lambda t: None)
    assert w._w_einkaufsliste_anzeigen()["artikel"] == ["Mehl"]
    assert "https://a.de" not in api.anfragen[2]["messages"][-1]["content"]


def test_abgeschriebenes_beispiel_wird_nicht_ausgefuehrt(cfg):
    # SmolLM3 schickte bei „Licht im Büro auf 50 %“ das Beispiel aus der Beschreibung – die Küche ging auf 30 %.
    # Gilt für alle Modelle, auch bei echten (nativen) Werkzeugaufrufen.
    g, api, _, befehle = _gehirn(cfg, [
        _aufrufe(("smarthome_befehl", {"befehl": "Dimme das Licht in der Küche auf 30 Prozent"})),
        _aufrufe(("smarthome_befehl", {"befehl": "Stell das Licht im Büro auf 50 Prozent"})),
        _text("Erledigt."),
    ], ha=True)
    g.fragen("stell das Licht im Büro auf 50 %", lambda t: None)
    assert befehle == ["Stell das Licht im Büro auf 50 Prozent"]
    rueckmeldung = next(m["content"] for m in api.anfragen[1]["messages"] if m["role"] == "tool")
    assert "Beispiel" in rueckmeldung and "Büro auf 50 %" in rueckmeldung


def test_beispiel_selbst_gesagt_wird_ausgefuehrt(cfg):
    g, _, _, befehle = _gehirn(cfg, [
        _aufrufe(("smarthome_befehl", {"befehl": "Dimme das Licht in der Küche auf 30 Prozent"})), _text("Ok.")],
        ha=True)
    g.fragen("Dimme das Licht in der Küche auf 30 Prozent", lambda t: None)
    assert befehle == ["Dimme das Licht in der Küche auf 30 Prozent"]


def test_link_platzhalter_wird_durch_suchtreffer_ersetzt(cfg):
    # SmolLM3 las keine Seite und setzte wörtlich „Link zum Rezept“ auf die Liste
    g, _, w, _ = _gehirn(cfg, [
        _aufrufe(("einkaufsliste_hinzufuegen", {"artikel": ["Link zum Rezept: [Link zum Rezept]"]})), _text("Ok.")])
    g.runden = [[{"role": "user", "content": "Such ein Rezept für Apfelkuchen"},
                 {"role": "tool", "tool_call_id": "1", "content": json.dumps({"treffer": [
                     {"titel": "Gedeckter Apfelkuchen", "url": "https://www.backenmachtgluecklich.de/apfelkuchen.html"},
                     {"titel": "TikTok", "url": "https://www.tiktok.com/x"}]})},
                 {"role": "assistant", "content": "1. Gedeckter Apfelkuchen: [Link zum Rezept]"}]]
    g.letzte_aktivitaet = __import__("time").monotonic()
    g.fragen("ja den Link bitte auch auf die Einkaufsliste", lambda t: None)
    assert w._w_einkaufsliste_anzeigen()["artikel"] == ["https://www.backenmachtgluecklich.de/apfelkuchen.html"]


def test_link_platzhalter_ohne_bekannten_link(cfg):
    g, api, w, _ = _gehirn(cfg, [_aufrufe(("einkaufsliste_hinzufuegen", {"artikel": ["Rezeptlink"]})),
                                 _text("Ich kenne keinen Link.")])
    g.fragen("Setz den Link zum Rezept auf die Einkaufsliste", lambda t: None)
    assert w._w_einkaufsliste_anzeigen()["artikel"] == []
    assert "kein echter Link" in next(m["content"] for m in api.anfragen[1]["messages"] if m["role"] == "tool")


def test_links_einsetzen_laesst_echte_links_und_artikel_in_ruhe():
    from assistent.gehirn import links_einsetzen
    arg = {"artikel": ["Milch", "Rezept: https://a.de/x", "Adresse"]}
    neu, fehler = links_einsetzen(arg, [{"role": "assistant", "content": "Siehe https://b.de/rezept"}])
    assert fehler is None and neu["artikel"] == ["Milch", "Rezept: https://a.de/x", "https://b.de/rezept"]
    assert links_einsetzen({"artikel": ["Milch", "Linsen"]}, []) == ({"artikel": ["Milch", "Linsen"]}, None)
    neu, fehler = links_einsetzen({"artikel": ["Mehl", "URL"]}, [])
    assert fehler is None and neu["artikel"] == ["Mehl"]          # kein Link bekannt: Platzhalter fällt weg


def test_kompaktregel_erlaubt_link():
    from assistent.gehirn import KOMPAKT_REGELN
    assert "Link" in KOMPAKT_REGELN["einkaufsliste_hinzufuegen"]


def test_ohne_notweg_ehrlich_statt_erfunden(cfg):
    g, api, w, _ = _gehirn(cfg, [_text("Erledigt."), _text("Erledigt."), _antwort("weiß nicht")])
    gesagt = []
    g.fragen("Setz was Leckeres auf die Einkaufsliste", gesagt.append)
    assert "".join(gesagt) == "Das hat leider nicht geklappt, ich konnte es nicht ausführen."


@pytest.mark.parametrize("satz, auftrag", [
    ("Suche mir ein Rezept für Apfelkuchen", "websuche"),
    ("Was gibt es Neues? Such im Internet.", "websuche"),
    ("Kannst du nach dem Ergebnis suchen?", "websuche"),
    ("Ich suche mein Handy", None),
    ("Setz Milch auf die Einkaufsliste", "einkaufsliste_hinzufuegen"),
    ("Was steht auf der Einkaufsliste?", None),
    ("Lies mir die Einkaufsliste vor", None),
    ("Licht im Büro aus", "smarthome_befehl"),
    ("Ist das Licht im Büro an?", None),
])
def test_welche_saetze_auftraege_sind(satz, auftrag):
    from assistent.gehirn import _FRAGE, AUFTRAEGE

    frage = bool(_FRAGE.search(satz))
    gefunden = [w[0] for muster, w, bei_frage in AUFTRAEGE if muster.search(satz) and (bei_frage or not frage)]
    assert gefunden == ([auftrag] if auftrag else [])


def test_fragen_loesen_keinen_auftrag_aus(cfg):
    g, api, _, _ = _gehirn(cfg, [_text("Ja, es ist an.")], ha=True)
    g.fragen("Ist das Licht im Büro an?", lambda t: None)
    assert len(api.anfragen) == 1


# ---------------------------------------------------------------- Kompaktmodus

def test_modellgroesse_aus_dem_namen():
    assert modell_groesse("unsloth/SmolLM3-3B-128K-GGUF") == 3
    assert modell_groesse("Qwen4-35B-NVFP4") == 35
    assert modell_groesse("Qwen4-35B-A3B") == 35
    assert modell_groesse("unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF") == 4
    assert modell_groesse("Qwen/Qwen2.5-1.5B-Instruct-GGUF") == 1.5
    assert modell_groesse("gpt-4.1-mini") is None


@pytest.mark.parametrize("filter_an", [False, True])
def test_kompakt_fuer_kleine_modelle_kurz_und_werkzeuge(cfg, filter_an):
    """Kurzer Prompt, aber alle Werkzeuge; nur mit lokal.werkzeug_filter die, deren Schlagwort passt."""
    assert cfg["lokal"]["werkzeug_filter"] is False      # Standard
    cfg["lokal"]["werkzeug_filter"] = filter_an
    g, api, _, _ = _gehirn(cfg, [_aufrufe(("smarthome_befehl", {"befehl": "Licht im Büro an"}))], modell="unsloth/SmolLM3-3B-128K-GGUF", ha=True)
    assert g.kompakt()
    g.fragen("Licht im Büro an", lambda t: None)
    a = api.anfragen[0]
    namen = {t["function"]["name"] for t in a["tools"]}
    assert "smarthome_befehl" in namen
    assert ("timer_stellen" in namen) is (not filter_an) and "bluetooth_koppeln" not in namen   # kein Bluetooth hier
    # Auftrag: nur der Minimalprompt, ohne „[Stand jetzt …]“ (SmolLM3: 12 von 12 statt 2 von 12, 19.12.2026)
    assert a["messages"][0]["content"].startswith("Du bist ein Sprachassistent im Wohnzimmer. Antworte kurz auf Deutsch.")
    assert a["messages"][-1]["content"] == "Licht im Büro an"


def test_kompakt_plauderei_behaelt_kurzen_prompt_mit_stand(cfg):
    g, api, _, _ = _gehirn(cfg, [_text("Gut, danke.")], modell="unsloth/SmolLM3-3B-128K-GGUF", ha=True)
    g.fragen("Wie geht es dir?", lambda t: None)
    a = api.anfragen[0]
    system = a["messages"][0]["content"]
    assert "smarthome_befehl" in system and "Etwa 55 Euro" not in system and len(system) < 1500
    assert "[Stand jetzt" in a["messages"][-1]["content"]


def test_grosses_modell_bleibt_wie_bisher(cfg):
    # Qwen4: voller Systemprompt, alle Werkzeuge – der Kompaktmodus darf hier nichts ändern
    g, api, _, _ = _gehirn(cfg, [_aufrufe(("smarthome_befehl", {"befehl": "Licht im Büro an"}))], modell="Qwen4-35B-NVFP4", ha=True)
    assert not g.kompakt()
    g.fragen("Licht im Büro an", lambda t: None)
    a = api.anfragen[0]
    assert len(a["tools"]) == len(g.werkzeuge.definitionen())
    assert "Etwa 55 Euro" in a["messages"][0]["content"]


@pytest.mark.parametrize("wert, erwartet", [(True, True), ("nein", False), (False, False)])
def test_kompakt_einstellbar(cfg, wert, erwartet):
    cfg["lokal"]["kompakt"] = wert
    g, _, _, _ = _gehirn(cfg, [], modell="unsloth/SmolLM3-3B-128K-GGUF")
    assert g.kompakt() is erwartet


def test_kompakt_folgefrage_behaelt_benutzte_werkzeuge(cfg):
    g, api, _, _ = _gehirn(cfg, [_aufrufe(("smarthome_befehl", {"befehl": "Licht im Büro an"})), _text("Gut."),
                                 _text("Okay.")], modell="SmolLM3-3B", ha=True)
    g.cfg["homeassistant"]["bestaetigung"] = "sprache"
    g.fragen("Licht im Büro an", lambda t: None)
    g.fragen("Und wieder zurück", lambda t: None)
    assert "smarthome_befehl" in {t["function"]["name"] for t in api.anfragen[-1]["tools"]}


# ---------------------------------------------------------------- kleine Helfer

def test_zeitraum_wird_verstanden():
    assert [_zeitraum(x) for x in ("woche", "wöchentlich", "week", "Tag", "heute", "monat", "y", "", None, "egal")] \
        == ["woche", "woche", "woche", "tag", "tag", "monat", "jahr", None, None, None]


def test_suchbegriffe_aus_dem_satz():
    assert such_begriff("Suche mir im Internet ein Rezept für Apfelkuchen und setze alle Zutaten auf die "
                        "Einkaufsliste") == "ein Rezept für Apfelkuchen"
    assert bild_suchbegriff("Zeig mir Fotos vom Eiffelturm bei Nacht") == "Eiffelturm bei Nacht"
    assert bild_suchbegriff("Wie sieht ein Pangolin aus?") == "Pangolin"
    assert bild_suchbegriff("Kannst du mir Bilder von Katzen zeigen?") == "Katzen"


def test_pruefstand_schreibt_aufrufe_und_antwort_mit(cfg):
    from assistent.pruefstand import pruefen

    g, api, w, befehle = _gehirn(cfg, [_aufrufe(("smarthome_befehl", {"befehl": "Licht im Büro an"})),
                                       _text("Acht Beine.")], ha=True)
    zeilen = []
    an, einfach = pruefen(g, ["an", "einfach"], zeilen.append)
    assert an["quittung"] and an["aufrufe"][0][0] == "smarthome_befehl" and befehle == ["Licht im Büro an"]
    assert einfach["antwort"] == "Acht Beine." and not einfach["aufrufe"]
    assert any("(nur Bestätigungston)" in z for z in zeilen)
    assert g._ausfuehren.__func__ is GehirnLokal._ausfuehren   # wieder wie vorher


@pytest.mark.parametrize("frage, befehl, erwartet", [
    ("Licht im Büro aus", "Schalte das Licht im Büro an", "Licht im Büro aus"),   # LFM 2.5, Dezember 2026
    ("Licht im Büro an", "Schalte das Licht im Büro an", "Schalte das Licht im Büro an"),
    ("Mach das Büro an und die Küche aus", "Schalte die Küche an", "Schalte die Küche an"),  # mehrteilig: nicht raten
    ("Dimm das Büro auf 30 Prozent", "Dimme das Licht im Büro auf 30 Prozent", "Dimme das Licht im Büro auf 30 Prozent"),
])
def test_befehl_mit_falscher_richtung_wird_korrigiert(frage, befehl, erwartet):
    from assistent.gehirn import befehl_pruefen

    assert befehl_pruefen(frage, befehl) == erwartet


def test_falsche_richtung_im_ablauf(cfg):
    g, api, _, befehle = _gehirn(cfg, [_aufrufe(("smarthome_befehl", {"befehl": "Schalte das Licht im Büro an"}))],
                                 ha=True)
    g.fragen("Licht im Büro aus", lambda t: None)
    assert befehle == ["Licht im Büro aus"]


def test_artikel_aus_verschiedenen_antworten():
    from assistent.gehirn import artikel_aus_text

    assert artikel_aus_text('Siehe [1]: ["Mehl", "Zucker"]') == ["Mehl", "Zucker"]
    assert artikel_aus_text("['Mehl', 'Eier']") == ["Mehl", "Eier"]
    assert artikel_aus_text("Zutaten:\n- **Butter**\n1. Mehl") == ["Butter", "Mehl"]


def test_platzhalter_in_der_antwort_werden_zu_echten_treffern(cfg, monkeypatch):
    # Regression aus dem Log (SmolLM3, 19.12.2026): „findest du hier: [verlinke die URL]“, „Hier ist der Auszug:
    # [auszug vom Rezept]“ – obwohl die Websuche die Adressen geliefert hatte
    from assistent.gehirn import platzhalter_fuellen

    treffer = [{"titel": "Schnell & einfach: Erbeerboden und Tortenboden für Obstkuchen",
                "url": "https://www.chefkoch.de/rezepte/1/Tortenboden.html", "auszug": "Ein einfacher Boden."},
               {"titel": "Klassischer Erdbeerboden mit Biskuit", "url": "https://www.einfachbacken.de/biskuit",
                "auszug": "Biskuit aus 4 Eiern und 100 g Zucker."},
               {"titel": "Erdbeerkuchen mit Tortenguss", "url": "https://www.lecker.de/tortenguss", "auszug": ""}]
    verlauf = [{"role": "tool", "content": json.dumps({"treffer": treffer})}]
    text = ("Ein einfaches Rezept für einen Tortenboden findest du hier: [verlinke die URL]. Auch der klassische "
            "Erdbeerboden mit Biskuit ist gut. Hier ist der Auszug: [auszug vom Rezept]. Die Version mit Tortenguss "
            "findest du in diesem Beitrag: [verlinke die URL].")
    assert platzhalter_fuellen(text, verlauf) == (
        "Ein einfaches Rezept für einen Tortenboden findest du hier: https://www.chefkoch.de/rezepte/1/Tortenboden.html."
        " Auch der klassische Erdbeerboden mit Biskuit ist gut. Hier ist der Auszug: Biskuit aus 4 Eiern und 100 g "
        "Zucker. Die Version mit Tortenguss findest du in diesem Beitrag: https://www.lecker.de/tortenguss.")
    # Markdown-Links und andere Klammern bleiben, ohne Treffer fällt der Platzhalter samt Doppelpunkt weg
    assert platzhalter_fuellen("Siehe [Rezept](https://x.de) und [Name].", verlauf) == \
        "Siehe [Rezept](https://x.de) und [Name]."
    assert platzhalter_fuellen("Das Rezept findest du hier: [Link].", []) == "Das Rezept findest du hier."


def test_platzhalter_im_ganzen_ablauf(cfg, monkeypatch):
    api = Attrappe([_aufrufe(("websuche", {"anfrage": "Erdbeerboden Rezept"})),
                    _text("Ein Rezept für Erdbeerboden findest du hier: [Link zum Rezept].")])
    cfg["lokal"]["url"] = api.url
    cfg["websuche"]["anbieter"] = "duckduckgo"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    monkeypatch.setattr(w, "_w_websuche", lambda **_: {"treffer": [
        {"titel": "Erdbeerboden", "url": "https://www.chefkoch.de/erdbeerboden", "auszug": "Boden"}]})
    w.rezept_beilegen = lambda d: d                        # keine echten Seiten laden
    g = GehirnLokal(cfg, w)
    antwort = g.fragen("Such mir ein Rezept für Erdbeerboden raus", lambda t: None)
    assert antwort == "Ein Rezept für Erdbeerboden findest du hier: https://www.chefkoch.de/erdbeerboden."
    assert g.runden[-1][-1]["content"] == antwort          # auch im Verlauf


@pytest.mark.parametrize("eingabe, gesagt", [
    ({"name": "Tee", "sekunden": 600}, "Timer 'Tee' gestellt: 10 Minuten"),
    ({"name": "Tee", "uhrzeit": "bald"}, "Das mit dem Timer hat leider nicht geklappt.")])
def test_schweigen_nach_dem_timer_wird_bestaetigt(cfg, eingabe, gesagt):
    """Nemotron E4B stellte den Timer und sagte danach nichts, auch beim zweiten Versuch nicht (22.12.2026)."""
    aufruf = _sse([{"choices": [{"index": 0, "finish_reason": "tool_calls", "delta": {"tool_calls": [
        {"index": 0, "id": "t1", "type": "function",
         "function": {"name": "timer_stellen", "arguments": json.dumps(eingabe)}}]}}]}])
    stumm = _sse([{"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}])
    g, api, w, _ = _gehirn(cfg, [aufruf, stumm, stumm])
    stuecke = []
    antwort = g.fragen("Stell einen Timer für den Tee", stuecke.append)
    assert antwort.startswith(gesagt) and "".join(stuecke).strip() == antwort
    assert len(api.anfragen) == 2                        # kein zweiter, wieder leerer Versuch
    assert g.runden[-1][-1] == {"role": "assistant", "content": antwort}
    w.ausfuehren("timer_loeschen", {"name": "alle"})


def test_eigener_kleiner_prompt_geht_ans_modell(cfg, tmp_path):
    """Webinterface → System → Kleiner Prompt: gilt bei Aufträgen ab der nächsten Frage, ohne Neustart."""
    cfg["basis_ordner"] = tmp_path
    g, api, w, _ = _gehirn(cfg, [_text("Hallo?"), _text("Hallo?")], modell="Nemotron-3.5-Bolt-E4B", werkzeuge="nativ")
    (tmp_path / "systemprompt_klein.txt").write_text("# Kopf\n\nDu bist {name}. Sprich wie ein Pirat.\n", encoding="utf-8")
    g.fragen("stell einen Timer auf 3 Minuten", lambda t: None)
    assert api.anfragen[0]["messages"][0]["content"].startswith("Du bist Jarvis. Sprich wie ein Pirat.")


def test_grosses_modell_ignoriert_den_kleinen_prompt(cfg, tmp_path):
    cfg["basis_ordner"] = tmp_path
    (tmp_path / "systemprompt_klein.txt").write_text("Sprich wie ein Pirat.", encoding="utf-8")
    g, api, w, _ = _gehirn(cfg, [_text("Ja.")], werkzeuge="nativ")
    g.fragen("stell einen Timer auf 3 Minuten", lambda t: None)
    assert "Pirat" not in api.anfragen[0]["messages"][0]["content"]
