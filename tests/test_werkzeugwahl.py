"""Allgemeine Werkzeugwahl: Antwortet ein kleines Modell ohne Werkzeugaufruf, obwohl passende Werkzeuge zur Frage
gehören, fragt das Gehirn einmal nur nach JSON und prüft das Ergebnis gegen die echten Werkzeuge – für jedes Werkzeug
gleich, ohne Satzmuster für einzelne Modelle (Log vom 19.12.2026, SmolLM3-3B)."""
from __future__ import annotations

import json
import re

import pytest

from assistent.config import STANDARD, _mischen
from assistent.gehirn import KEINS, UNGUELTIG, argumente_pruefen, werkzeugwahl_auswerten, werkzeugwahl_frage

from .test_kleine_modelle import _gehirn
from .test_lokal import _aufrufe, _text

KLEIN = "unsloth/SmolLM3-3B-128K-GGUF"

LICHT = {"name": "smarthome_befehl", "description": "Gibt Home Assistant einen Befehl.",
         "input_schema": {"type": "object", "properties": {"befehl": {"type": "string"}}, "required": ["befehl"]}}
MUSIK = {"name": "musik_steuern", "description": "Steuert die Musik.",
         "input_schema": {"type": "object", "properties": {
             "aktion": {"type": "string", "enum": ["pause", "weiter", "lautstaerke"]},
             "wert": {"type": "integer"}}, "required": ["aktion"]}}


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"modell": KLEIN}})
    c["daten_ordner"] = tmp_path
    c["websuche"]["anbieter"] = "aus"
    c["einkaufsliste"]["quelle"] = "lokal"
    return c


def _json_antwort(obj) -> bytes:
    inhalt = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return json.dumps({"choices": [{"message": {"role": "assistant", "content": inhalt}}]}).encode()


# ---------------------------------------------------------------- Prüfen gegen das Schema

def test_argumente_werden_angeglichen_und_geprueft():
    assert argumente_pruefen(MUSIK, {"aktion": "lautstaerke", "wert": "50%", "quatsch": 1}) == \
        {"aktion": "lautstaerke", "wert": 50}
    assert argumente_pruefen(MUSIK, {"aktion": "lauter"}) is None            # nicht in der Auswahl
    assert argumente_pruefen(MUSIK, {"wert": 3}) is None                     # Pflichtfeld fehlt
    assert argumente_pruefen(LICHT, {"befehl": "  "}) is None                # Pflichtfeld leer
    assert argumente_pruefen(LICHT, {"büro": "50"}) is None                  # SmolLM3: erfundenes Argument
    assert argumente_pruefen(MUSIK, {"aktion": "pause", "wert": "viel"}) is None


@pytest.mark.parametrize("antwort, erwartet", [
    ('{"werkzeug": "smarthome_befehl", "argumente": {"befehl": "Licht im Büro auf 50 Prozent"}}',
     ("smarthome_befehl", {"befehl": "Licht im Büro auf 50 Prozent"})),
    # so kam es von SmolLM3 mit xml_tools: erfundener Name und erfundene Argumente
    ('<tool_call>{"name": "licht_befehl", "arguments": {"büro": "50"}}</tool_call>', UNGUELTIG),
    ('{"werkzeug": "smarthome_befehl", "argumente": {"büro": "50"}}', UNGUELTIG),
    ('{"werkzeug": null}', KEINS),
    ("<think>hm</think>```json\n{\"werkzeug\": \"musik_steuern\", \"argumente\": {\"aktion\": \"pause\"}}\n```",
     ("musik_steuern", {"aktion": "pause"})),
    ("{'werkzeug': 'musik_steuern', 'argumente': {'aktion': 'weiter'}}", ("musik_steuern", {"aktion": "weiter"})),
    ("Das Licht ist an.", None),
])
def test_antwort_auswerten(antwort, erwartet):
    assert werkzeugwahl_auswerten(antwort, [LICHT, MUSIK]) == erwartet


def test_frage_nennt_werkzeuge_argumente_und_auswahl():
    f = werkzeugwahl_frage("licht büro 50", [LICHT, MUSIK])
    assert '"licht büro 50"' in f and "smarthome_befehl" in f and "befehl (Text, Pflicht)" in f
    assert "aktion (eins von: pause, weiter, lautstaerke, Pflicht)" in f and '{"werkzeug": null}' in f


# ---------------------------------------------------------------- Ablauf (Log 16:55)

def test_licht_prozent_behauptet_werkzeugwahl_schaltet(cfg):
    """„licht büro 50“ → SmolLM3: „Licht im Büro auf 50 Prozent gesetzt.“ ohne Aufruf, das Licht blieb, wie es war."""
    g, api, w, befehle = _gehirn(cfg, [
        _text("Licht im Büro auf 50 Prozent gesetzt."),
        _json_antwort({"werkzeug": "smarthome_befehl", "argumente": {"befehl": "Stelle das Licht im Büro auf 50 Prozent"}}),
        _text("Erledigt."),
    ], ha=True)
    gesagt = []
    g.fragen("licht büro 50", gesagt.append)
    assert befehle == ["Stelle das Licht im Büro auf 50 Prozent"]
    assert "gesetzt" not in "".join(gesagt)                          # die Behauptung wurde nie vorgelesen
    assert api.anfragen[1]["stream"] is False and "tools" not in api.anfragen[1]


def test_erfundenes_werkzeug_ehrlich_statt_behauptet(cfg):
    g, api, w, befehle = _gehirn(cfg, [
        _text("Licht im Büro auf 50 Prozent gesetzt."),
        _json_antwort('{"werkzeug": "licht_befehl", "argumente": {"büro": "50"}}'),
    ], ha=True)
    gesagt = []
    g.fragen("licht büro 50", gesagt.append)
    assert befehle == [] and "".join(gesagt) == "Das hat leider nicht geklappt, ich konnte es nicht ausführen."


def test_kein_werkzeug_noetig_antwort_geht_durch(cfg):
    g, api, w, befehle = _gehirn(cfg, [_text("Ein Lumen ist ein Maß für Licht."), _json_antwort({"werkzeug": None})],
                                 ha=True)
    gesagt = []
    g.fragen("Was ist ein Lumen beim Licht", gesagt.append)
    assert "".join(gesagt) == "Ein Lumen ist ein Maß für Licht." and befehle == []


def test_unlesbare_werkzeugwahl_antwort_geht_durch(cfg):
    g, api, w, befehle = _gehirn(cfg, [_text("Hell ist es."), _json_antwort("weiß nicht")], ha=True)
    gesagt = []
    g.fragen("Lampe im Flur", gesagt.append)
    assert "".join(gesagt) == "Hell ist es." and len(api.anfragen) == 2


def test_rueckfrage_ohne_werkzeugwahl(cfg):
    g, api, w, befehle = _gehirn(cfg, [_text("Welche Lampe meinst du?")], ha=True)
    gesagt = []
    g.fragen("Lampe auf 50", gesagt.append)
    assert "".join(gesagt) == "Welche Lampe meinst du?" and len(api.anfragen) == 1


def test_modell_ruft_selbst_auf_keine_werkzeugwahl(cfg):
    g, api, w, befehle = _gehirn(cfg, [_aufrufe(("smarthome_befehl", {"befehl": "Licht im Büro auf 50 Prozent"})),
                                       _text("Erledigt.")], ha=True)
    g.fragen("licht büro 50", lambda t: None)
    assert befehle == ["Licht im Büro auf 50 Prozent"] and g.quittung      # geschaltet, Bestätigungston
    assert not any("Antworte NUR mit JSON" in json.dumps(a, ensure_ascii=False) for a in api.anfragen)


def test_grosses_modell_ohne_werkzeugwahl(cfg):
    """Qwen4-35B (kein Kompaktmodus) bleibt, wie es war: keine Zusatzanfrage."""
    g, api, w, befehle = _gehirn(cfg, [_text("Ein Lumen ist ein Maß für Licht.")], modell="Qwen4-35B-NVFP4", ha=True)
    gesagt = []
    g.fragen("Was ist ein Lumen beim Licht", gesagt.append)
    assert len(api.anfragen) == 1 and "".join(gesagt) == "Ein Lumen ist ein Maß für Licht."


def test_plauderei_ohne_passende_werkzeuge_keine_werkzeugwahl(cfg):
    g, api, w, befehle = _gehirn(cfg, [_text("Mir geht's gut.")], ha=True)
    g.fragen("wie gehts", lambda t: None)
    assert len(api.anfragen) == 1


# ---------------------------------------------------------------- Log 19:30–19:33 (SmolLM3)

BEFEHL = {"name": "smarthome_befehl",
          "description": "Gibt Home Assistant einen einfachen Sprachbefehl. Beispiele: 'Schalte das Licht im "
                         "Wohnzimmer aus', 'Dimme das Licht in der Küche auf 30 Prozent'.",
          "input_schema": {"type": "object", "properties": {"befehl": {"type": "string"}}, "required": ["befehl"]}}


def test_kurzbeschreibung_ohne_beispiele():
    from assistent.gehirn import kurzbeschreibung

    assert kurzbeschreibung(BEFEHL["description"]) == "Gibt Home Assistant einen einfachen Sprachbefehl."
    assert kurzbeschreibung("Stellt einen Timer (z. B. 'Nudeln'). Mehr Text.") == "Stellt einen Timer."
    assert "Wohnzimmer" not in werkzeugwahl_frage("licht büro 50%", [BEFEHL])


def test_abgeschriebenes_beispiel_wird_verworfen():
    """„licht büro 50%“ → {"befehl": "Schalte das Licht im Wohnzimmer aus"} hätte das Wohnzimmer ausgeschaltet."""
    antwort = '{"werkzeug": "smarthome_befehl", "argumente": {"befehl": "Schalte das Licht im Wohnzimmer aus"}}'
    assert werkzeugwahl_auswerten(antwort, [BEFEHL], "licht büro 50%") == UNGUELTIG
    # wer genau das sagt, bekommt es auch
    assert werkzeugwahl_auswerten(antwort, [BEFEHL], "Schalte das Licht im Wohnzimmer aus") == \
        ("smarthome_befehl", {"befehl": "Schalte das Licht im Wohnzimmer aus"})
    ok = '{"werkzeug": "smarthome_befehl", "argumente": {"befehl": "Dimme das Licht im Büro auf 50 Prozent"}}'
    assert werkzeugwahl_auswerten(ok, [BEFEHL], "licht büro 50%") == \
        ("smarthome_befehl", {"befehl": "Dimme das Licht im Büro auf 50 Prozent"})


def test_falscher_feldname_wird_verworfen():
    antwort = '{"werkzeug": "smarthome_befehl", "argumente": {"text": "Licht im Büro auf 50 Prozent"}}'
    assert werkzeugwahl_auswerten(antwort, [BEFEHL], "licht büro 50%") == UNGUELTIG


def test_verirrtes_think_ende_wird_nicht_vorgelesen():
    """„</think>\\nDie Zutaten …“ landete so in der App."""
    from assistent.gehirn import DenkFilter

    f = DenkFilter()
    assert f.feed("</thi") + f.feed("nk>\nDie Zutaten stehen drauf.") + f.flush() == "Die Zutaten stehen drauf."
    f = DenkFilter()
    assert f.feed("<think>hm</think>Ja.") + f.flush() == "Ja."                  # normales Denken wie bisher
    f = DenkFilter()
    assert f.feed("a < b und c </ d") + f.flush() == "a < b und c </ d"         # Kleiner-Zeichen bleiben


def test_einkaufsliste_steht_schon_drauf_ist_kein_fehler(cfg):
    """SmolLM3 las „stand_schon_drauf“ als Fehler: „wurden nicht auf die Liste gesetzt“."""
    from assistent.werkzeuge import Werkzeuge

    w = Werkzeuge(cfg, ansage=lambda t: None)
    w._w_einkaufsliste_hinzufuegen(["Zucker", "Butter"])
    e = w._w_einkaufsliste_hinzufuegen(["Zucker", "Butter", "Zucker", "Zucker"])
    assert e["hinzugefuegt"] == [] and e["stand_schon_drauf"] == ["Zucker", "Butter"]
    assert "kein Fehler" in e["hinweis"]
    e = w._w_einkaufsliste_hinzufuegen(["Zucker", "Mehl"])
    assert e["hinzugefuegt"] == ["Mehl"] and "1 neu" in e["hinweis"]
    assert "hinweis" not in w._w_einkaufsliste_hinzufuegen(["Eier"])


# ---------------------------------------------------------------- Werkzeuge über die Modellvorlage (Messung 19.12.2026)

def test_vorlage_weg_schickt_xml_tools_und_liest_aufruf(cfg):
    """SmolLM3 auf Jan: über chat_template_kwargs.xml_tools 23 von 24 richtig (Denken aus) statt fast nie."""
    g, api, w, befehle = _gehirn(cfg, [
        _text("<tools> {'name': 'smarthome_befehl', 'arguments': {'befehl': 'Dimme das Licht im Büro auf 50 Prozent'}}"),
    ], werkzeuge="vorlage", ha=True)
    gesagt = []
    g.fragen("licht büro 50%", gesagt.append)
    assert befehle == ["Dimme das Licht im Büro auf 50 Prozent"] and "tools" not in "".join(gesagt)
    a = api.anfragen[0]
    assert "tools" not in a and "<tools>" not in a["messages"][0]["content"]
    vorlage = a["chat_template_kwargs"]["xml_tools"]
    assert "smarthome_befehl" in [x["name"] for x in vorlage] and "function" not in vorlage[0]
    assert set(vorlage[0]) == {"name", "description", "parameters"}


def test_kleines_modell_denkt_nicht_grosses_wie_bisher(cfg):
    g, api, _, _ = _gehirn(cfg, [_text("Acht.")], werkzeuge="vorlage")
    g.fragen("Wie viele Beine hat eine Spinne?", lambda t: None)
    a = api.anfragen[0]
    assert a["chat_template_kwargs"]["enable_thinking"] is False and "xml_tools" in a["chat_template_kwargs"]
    assert a["messages"][0]["content"].endswith("/no_think") and a["max_tokens"] == 800   # nicht vervierfacht

    g, api, _, _ = _gehirn(cfg, [_text("Acht.")], modell="Qwen4-35B-NVFP4", werkzeuge="nativ")
    g.fragen("Wie viele Beine hat eine Spinne?", lambda t: None)
    assert "chat_template_kwargs" not in api.anfragen[0]


@pytest.mark.parametrize("denken, modell, aus", [("an", KLEIN, False), ("aus", "Qwen4-35B-NVFP4", True),
                                                  ("auto", KLEIN, True), ("auto", "mein-modell", False)])
def test_denken_einstellbar(cfg, denken, modell, aus):
    cfg["lokal"]["denken"] = denken
    g, api, _, _ = _gehirn(cfg, [_text("Acht.")], modell=modell, werkzeuge="nativ")
    assert g.denken_aus() is aus
    g.fragen("Wie viele Beine hat eine Spinne?", lambda t: None)
    a = api.anfragen[0]
    assert ((a.get("chat_template_kwargs") or {}).get("enable_thinking") is False) is aus
    assert a["messages"][0]["content"].endswith("/no_think") is aus


def test_eigene_vorlage_felder_bleiben_erhalten(cfg):
    cfg["lokal"]["extra"] = {"chat_template_kwargs": {"eigen": 1}}
    g, api, _, _ = _gehirn(cfg, [_text("Acht.")], werkzeuge="vorlage")
    g.fragen("Wie viele Beine hat eine Spinne?", lambda t: None)
    kw = api.anfragen[0]["chat_template_kwargs"]
    assert kw["eigen"] == 1 and "xml_tools" in kw and kw["enable_thinking"] is False
    assert cfg["lokal"]["extra"] == {"chat_template_kwargs": {"eigen": 1}}          # Einstellung nicht verändert


def test_aufruf_passt_nicht_zum_schema_dann_werkzeugwahl(cfg):
    """Erfundene Argumente aus dem Text werden nicht ausgeführt; die Werkzeugwahl holt den richtigen Aufruf."""
    g, api, w, befehle = _gehirn(cfg, [
        _text('{"name": "smarthome_befehl", "arguments": {"büro": "50"}}'),
        _json_antwort({"werkzeug": "smarthome_befehl", "argumente": {"befehl": "Dimme das Licht im Büro auf 50 Prozent"}}),
    ], werkzeuge="vorlage", ha=True)
    g.fragen("licht büro 50%", lambda t: None)
    assert befehle == ["Dimme das Licht im Büro auf 50 Prozent"]


def test_timer_ohne_namen_aus_dem_text_wird_gestellt(cfg):
    g, api, w, _ = _gehirn(cfg, [_text('<tool_call>{"name": "timer_stellen", "arguments": {"sekunden": 300, '
                                       '"name": ""}}</tool_call>'), _text("Läuft.")], werkzeuge="vorlage")
    g.fragen("stell einen timer auf 5 minuten", lambda t: None)
    assert len(w.timer) == 1
    w.ausfuehren("timer_loeschen", {"name": "alle"})


@pytest.mark.parametrize("ausgabe, name", [
    # so kam es in der Messung vom 19.12.2026 vor – nichts davon darf vorgelesen werden
    ('{"name": "musik_abspielen", "arguments": {"suche": "Prodigy", "art": "kuenstler"}}', "musik_abspielen"),
    ("<tools> {'name': 'smarthome_befehl', 'arguments': {'befehl': 'Licht Büro 50%'}}", "smarthome_befehl"),
    ('<timer_stellen> {"sekunden": 300, "name": "Einkauf"}', "timer_stellen"),
    ('<audio> {"name": "timer_stellen", "arguments": {"sekunden": 300, "name": "Essen"}}', "timer_stellen"),
    ('<tool_call>\n{"name": "timer_stellen", "arguments": {"sekunden": 300, "name": "5 minuten"}}\n</tool_call>',
     "timer_stellen"),
])
def test_aufrufe_in_allen_huellen_erkannt_und_nicht_vorgelesen(ausgabe, name):
    from assistent.gehirn import AufrufFilter, aufrufe_aus_text

    f = AufrufFilter()
    gesagt = f.feed(ausgabe) + f.flush()
    stuecke = f.aufrufe_text + ([f.roh_text] if f.roh_text else [])
    assert gesagt.strip() == ""
    assert [n for s in stuecke for n, _ in aufrufe_aus_text(s, {"musik_abspielen", "smarthome_befehl", "timer_stellen"})] == [name]


def test_normaler_text_mit_spitzen_klammern_bleibt():
    from assistent.gehirn import AufrufFilter

    f = AufrufFilter()
    assert f.feed("<b>Wichtig</b>: Angelina Jolie ist Schauspielerin.") + f.flush() == \
        "<b>Wichtig</b>: Angelina Jolie ist Schauspielerin."


# ---------------------------------------------------------------- Minimalprompt für Aufträge (Messung 19.12.2026)

@pytest.mark.parametrize("satz", ["Licht im Büro aus", "Licht im Büro 50%", "spiel musik von prodigy",
                                  "such aktuelle Nachrichten über Brad Pitt"])
def test_kleines_modell_auftrag_bekommt_minimalprompt(cfg, satz):
    """Wie der Assistent: 2 von 12 Aufrufen, ohne „[Stand jetzt]“: 7, mit kurzem Systemprompt: 12 von 12."""
    cfg["websuche"]["anbieter"] = "duckduckgo"
    cfg["musik"]["freigabe"] = "//nas/Musik"            # sonst gibt es keine Musik-Werkzeuge
    g, api, w, befehle = _gehirn(cfg, [_text("Okay.")] * 4, werkzeuge="vorlage", ha=True)
    g.fragen(satz, lambda t: None)
    a = api.anfragen[0]
    assert a["messages"][0]["content"] == "Du bist ein Sprachassistent im Wohnzimmer. Antworte kurz auf Deutsch.\n/no_think"
    assert a["messages"][-1]["content"] == satz


def test_grosses_modell_auftrag_voller_prompt(cfg):
    g, api, w, befehle = _gehirn(cfg, [_aufrufe(("smarthome_befehl", {"befehl": "Licht im Büro aus"}))],
                                 modell="Qwen4-35B-NVFP4", werkzeuge="nativ", ha=True)
    g.fragen("Licht im Büro aus", lambda t: None)
    a = api.anfragen[0]
    assert "Sprachassistent, der im Wohnzimmer" in a["messages"][0]["content"] and "[Stand jetzt" in a["messages"][-1]["content"]


# ---------------------------------------------------------------- Ein Werkzeug pro Runde (Log 20:46)

def _tc(name, **argumente):
    return '<tool_call>' + json.dumps({"name": name, "arguments": argumente}, ensure_ascii=False) + '</tool_call>\n'


def test_kleines_modell_ein_werkzeug_pro_runde(cfg):
    """„Musik aus und such ein Rezept und setz alles auf die Einkaufsliste“: SmolLM3 schrieb 19 Aufrufe auf einmal,
    ohne ein Ergebnis abzuwarten. Jetzt läuft nur der erste, danach entscheidet das Modell mit dem Ergebnis neu."""
    cfg["websuche"]["anbieter"] = "duckduckgo"
    g, api, w, _ = _gehirn(cfg, [
        _text(_tc("notiz_merken", text="A") + _tc("einkaufsliste_hinzufuegen", artikel=["Schneidebrett"]) +
              _tc("notiz_merken", text="B")),
        _text(_tc("notiz_merken", text="A") + _tc("einkaufsliste_hinzufuegen", artikel=["Mehl"])),   # A wiederholt
        _text("Fertig."),
    ], werkzeuge="vorlage")
    antwort = g.fragen("Merk dir A und setz Mehl auf die Einkaufsliste", lambda t: None)
    assert w.notizen() == ["A"]                                   # A einmal, B nie (kam nur in der ersten Runde)
    assert w._w_einkaufsliste_anzeigen()["artikel"] == ["Mehl"]   # nicht „Schneidebrett“ aus der ersten Runde
    assert antwort.strip() == "Fertig." and len(api.anfragen) == 3


def test_kleines_modell_wiederholt_nur_dann_antwort_verlangt(cfg):
    g, api, w, _ = _gehirn(cfg, [
        _text(_tc("notiz_merken", text="Ben mag Tee")),
        _text(_tc("notiz_merken", text="Ben mag Tee")),            # nur Wiederholung
        _text("Gemerkt."),
    ], werkzeuge="vorlage")
    assert g.fragen("Merk dir, dass Ben Tee mag", lambda t: None).strip() == "Gemerkt."
    assert w.notizen() == ["Ben mag Tee"]
    assert "schon ausgeführt" in api.anfragen[2]["messages"][-1]["content"]


def test_grosses_modell_mehrere_aufrufe_in_einer_runde(cfg):
    g, api, w, _ = _gehirn(cfg, [_aufrufe(("notiz_merken", {"text": "A"}), ("notiz_merken", {"text": "B"})),
                                 _text("Gemerkt.")], modell="Qwen4-35B-NVFP4", werkzeuge="nativ")
    g.fragen("Merk dir A und B", lambda t: None)
    assert w.notizen() == ["A", "B"] and len(api.anfragen) == 2


# ---------------------------------------------------------------- Log 20.12.2026 00:02–00:03 (SmolLM3)

def test_einwand_loescht_nichts_von_der_einkaufsliste(cfg):
    """„im rezept … steht 100g zucker aber du hast nur 90g auf die liste gesetzt“ → die Werkzeugwahl nahm
    einkaufsliste_entfernen, der Zucker war weg. Jetzt: keine erzwungene Wahl, die Antwort des Modells geht durch."""
    g, api, w, _ = _gehirn(cfg, [_text("Das stimmt, im Rezept stehen 100 g Zucker. Das war mein Fehler."),
                                 _json_antwort({"werkzeug": "einkaufsliste_entfernen",
                                                "argumente": {"artikel": ["100g zucker"]}})])
    w.einkaufsliste().hinzufuegen(["Zucker", "Eier"])
    gesagt = []
    g.fragen("im rezept von familienkost.de steht 100g zucker aber du hast nur 90g auf die liste gesetzt",
             gesagt.append)
    assert "".join(gesagt) == "Das stimmt, im Rezept stehen 100 g Zucker. Das war mein Fehler."
    assert len(api.anfragen) == 1 and "Zucker" in w.einkaufsliste().anzeigen()["artikel"]


def test_wieso_frage_ohne_erzwungene_werkzeugwahl(cfg):
    g, api, w, _ = _gehirn(cfg, [_text("Die Mengen habe ich aus dem Auszug geschätzt.")])
    gesagt = []
    g.fragen("wieso unterscheiden sich diese zutaten von dem verlinkten rezept", gesagt.append)
    assert "".join(gesagt) == "Die Mengen habe ich aus dem Auszug geschätzt." and len(api.anfragen) == 1


def test_loeschen_wird_nie_erzwungen(cfg):
    """Auch ohne Einwand: die Werkzeugwahl darf nichts löschen, sie rät aus einem einzelnen Satz."""
    from assistent.gehirn import NICHT_ERZWINGEN

    g, *_ = _gehirn(cfg, [])
    kandidaten = {d["name"] for d in g._kandidaten("zucker einkaufsliste")}
    assert "einkaufsliste_hinzufuegen" in kandidaten and not kandidaten & NICHT_ERZWINGEN


def test_frage_darf_nachschauen_lassen_aber_nichts_veraendern(cfg):
    from assistent.werkzeuge import AKTIONEN

    g, *_ = _gehirn(cfg, [])
    kandidaten = {d["name"] for d in g._kandidaten("Was steht auf der Einkaufsliste?")}
    assert "einkaufsliste_anzeigen" in kandidaten and not kandidaten & AKTIONEN
    # ein höflicher Auftrag ist keine Frage
    assert "einkaufsliste_hinzufuegen" in {d["name"] for d in g._kandidaten("Kannst du Milch auf die Liste setzen?")}


@pytest.mark.parametrize("text, erwartet", [
    ("wieso", True), ("aber du hast nur 90g auf die liste gesetzt", True), ("Das ist falsch", True),
    ("warum ist das Licht noch an", True),
    ("licht büro 80%", False), ("Kannst du das Licht ausmachen?", False), ("setz milch auf die einkaufsliste", False),
    ("Wie wird das Wetter morgen?", False),
])
def test_einwand_erkennen(text, erwartet):
    from assistent.gehirn import einwand

    assert einwand(text) is erwartet



# ---------------------------------------------------------------- Systemprompt-Karte: Warnung im Kompaktmodus
# Ben hatte am 21.12.2026 den Systemprompt geändert – für das kleine Modell im Kompaktmodus gilt er aber nicht.

E4B = "unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF"


def test_vorlage_meldet_kompaktmodus(tmp_path, capsys):
    from assistent.__main__ import systemprompt_vorlage_json

    cfg = _mischen(STANDARD, {})
    cfg["basis_ordner"] = str(tmp_path)
    cfg["gehirn"] = "lokal"
    cfg["lokal"]["modell"] = E4B
    systemprompt_vorlage_json(cfg)
    d = json.loads(capsys.readouterr().out)
    assert d["kompakt"] is True and d["modell"] == E4B
    cfg["lokal"]["kompakt"] = False
    systemprompt_vorlage_json(cfg)
    assert json.loads(capsys.readouterr().out)["kompakt"] is False
    cfg["lokal"].update(kompakt="auto", modell="Qwen4-35B-NVFP4")
    systemprompt_vorlage_json(cfg)
    assert json.loads(capsys.readouterr().out)["kompakt"] is False
    cfg["gehirn"], cfg["lokal"]["modell"] = "claude", E4B        # Claude: nie Kompaktmodus
    systemprompt_vorlage_json(cfg)
    assert json.loads(capsys.readouterr().out)["kompakt"] is False


def test_systemprompt_karte_warnt_im_kompaktmodus():
    from pathlib import Path

    seite = (Path(__file__).parent.parent / "assistent" / "web" / "seite.html").read_text(encoding="utf-8")
    assert 'id="promptkompakt"' in seite and "j.kompakt" in seite and "dieser Text gilt dafür nicht" in seite


# ---------------------------------------------------------------- Wetterfragen ohne das Wort „Wetter“ (Log 21.12.2026, 20:25)
# „wird es heute regnen“ bot Nemotron E4B nur die Websuche an; es las veraltete Auszüge von wetter.com vor.

@pytest.mark.parametrize("frage", [
    "wird es morgen schneien", "schneit es morgen?", "hat es heute Nacht geschneit?", "kommt morgen Schneeregen?",
    "wird es heute regnen", "regnet's morgen?", "wird es regnerisch?", "wird es morgen sonnig?",
    "scheint die Sonne morgen?", "wird es morgen warm?", "gibt es heute ein Gewitter?", "nieselt es gerade?",
    "kommt Nebel?", "gibt es heute Nacht Frost?", "ist es draußen glatt?", "hagelt es?", "wird es heiß?",
    "wird es abends kühl?", "kommt ein Sturm?", "ist es morgen bewölkt?", "brauche ich einen Schirm?",
    "brauche ich heute eine Jacke?"])
def test_wetterfragen_bekommen_das_wetter_werkzeug(frage):
    from assistent.gehirn import _FAKT_NEIN, faktenfrage, werkzeuge_fuer

    alle = [{"name": "wetter"}, {"name": "websuche"}]
    assert "wetter" in [d["name"] for d in werkzeuge_fuer(frage, alle, set())]
    assert _FAKT_NEIN.search(frage) and not faktenfrage(frage)


# ---------------------------------------------------------------- Alle Werkzeuge für kleine Modelle, Wetter (21.12.2026)

def test_kleines_modell_bekommt_immer_dieselben_werkzeuge(cfg):
    """Ohne passendes Schlagwort gab es nur die Websuche. Eine gleiche Liste kann der Server auch zwischenspeichern."""
    g, api, w, _ = _gehirn(cfg, [_text("Ja."), _text("Vier.")], werkzeuge="nativ", ha=True)
    g.fragen("kann ich morgen draußen grillen", lambda t: None)
    g.fragen("was ist zwei plus zwei", lambda t: None)
    eins, zwei = api.anfragen[0]["tools"], api.anfragen[-1]["tools"]
    assert eins == zwei and {"wetter", "timer_stellen", "smarthome_befehl"} <= {t["function"]["name"] for t in eins}


@pytest.mark.parametrize("frage, ort", [
    ("wie wird das Wetter morgen", False), ("wird es heute regnen", False), ("Wetter für morgen", False),
    ("wie kalt wird es in der Nacht", False), ("kann ich am Samstag im Garten grillen", False),
    ("regnet es in den nächsten Tagen", False), ("wie wird das Wetter in zwei Stunden", False),
    ("Wetter in Berlin", True), ("wetter hamburg", True), ("regnet es morgen auf Sylt?", True),
    ("wie warm ist es in der Schweiz", True), ("und in Köln?", True), ("und Köln?", True)])
def test_ort_genannt(frage, ort):
    from assistent.gehirn import ort_genannt

    assert ort_genannt(frage) is ort


def test_wetter_koordinaten_nur_bei_genanntem_ort(cfg):
    """Log 20:23: Ornith 9B schickte bei „wie wird das Wetter morgen“ selbst 50.25/8.97 mit."""
    g, api, w, _ = _gehirn(cfg, [
        _aufrufe(("wetter", {"tage": 1, "breitengrad": 50.25, "laengengrad": 8.97})), _text("Sechs Grad."),
        _aufrufe(("wetter", {"breitengrad": 52.5, "laengengrad": 13.4})), _text("Zwei Grad."),
        _aufrufe(("wetter", {"breitengrad": 52.5, "laengengrad": 13.4})), _text("Drei Grad.")], werkzeuge="nativ")
    bekommen = []
    w._w_wetter = lambda **k: (bekommen.append(k), {"jetzt": {"temperatur_grad": 6}})[1]
    g.fragen("wie wird das Wetter morgen", lambda t: None)
    g.fragen("wie wird das Wetter in Berlin", lambda t: None)
    g.fragen("und wie wird es dort morgen", lambda t: None)        # Ort aus dem Gespräch
    assert bekommen == [{"tage": 1}] + [{"breitengrad": 52.5, "laengengrad": 13.4}] * 2


@pytest.mark.parametrize("eingabe", [{}, {"tage": 1}, {"tage": 3}, {"tage": "viele"}])
def test_wetter_holt_immer_die_ganze_woche(cfg, eingabe):
    """„regnet es am Samstag“ (Dienstag): Nemotron E4B holte nur 3 Tage, der Samstag fehlte."""
    import httpx

    from assistent.werkzeuge import Werkzeuge

    w, params = Werkzeuge(cfg, ansage=lambda t: None), []

    def antwort(req):
        params.append(dict(req.url.params))
        return httpx.Response(500)
    w.http = httpx.Client(transport=httpx.MockTransport(antwort))
    with pytest.raises(httpx.HTTPStatusError):
        w._w_wetter(**eingabe)
    assert params[0]["forecast_days"] == "7"
    wetter = next(d for d in w.definitionen() if d["name"] == "wetter")
    assert set(wetter["input_schema"]["properties"]) == {"breitengrad", "laengengrad"}


def test_zwiebeln_schneiden_ist_kein_wetter():
    from assistent.gehirn import _FAKT_NEIN, WERKZEUG_GRUPPEN

    for satz in ("wie soll man Zwiebeln schneiden", "wo ist das Schneidebrett", "welcher Schneider hat offen"):
        assert not _FAKT_NEIN.search(satz)
        assert not any(m and m.search(satz) for m, namen in WERKZEUG_GRUPPEN if "wetter" in namen)


def test_wetter_nennt_heute_und_morgen(cfg, caplog):
    """Im Minimalprompt steht kein Datum: Nemotron E4B hielt „Dienstag 22.12.“ am 22.12. für morgen."""
    import httpx

    from assistent.werkzeuge import Werkzeuge

    caplog.set_level("INFO")
    tage = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25"]
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
        "current": {"temperature_2m": 5.4, "apparent_temperature": 3.1, "weather_code": 3, "wind_speed_10m": 7.6,
                    "relative_humidity_2m": 97},
        "daily": {"time": tage, "weather_code": [3] * 4, "temperature_2m_max": [6.1] * 4,
                  "temperature_2m_min": [3.2] * 4, "precipitation_probability_max": [15] * 4,
                  "precipitation_sum": [0] * 4, "sunrise": [t + "T08:21" for t in tage],
                  "sunset": [t + "T16:26" for t in tage]}})))
    assert [t["tag"] for t in w._w_wetter()["vorhersage"]] == [
        "heute, Dienstag 22.12.", "morgen, Mittwoch 23.12.", "übermorgen, Donnerstag 24.12.", "Freitag 25.12."]
    # Log 22.12.2026, 0:37: „maximal 5.1°C“ ließ sich nicht nachprüfen, die Daten waren abgeschnitten
    assert "jetzt 5.4 Grad; Dienstag 22.12. bedeckt 3.2 bis 6.1 Grad, Regen 15 %; Mittwoch 23.12." in caplog.text
    assert "Freitag 25.12. bedeckt" in caplog.text


@pytest.mark.werkzeuge_pruefen
@pytest.mark.parametrize("lehnt_ab", [False, True])
def test_probeanfragen_ohne_denkphase(cfg, lehnt_ab):
    """Basalt meldete bei jeder 1-Token-Anfrage „max tokens reached while thinking, no answer“."""
    import httpx

    g, _, _, _ = _gehirn(cfg, [], modell="Qwen4-35B-NVFP4")
    anfragen = []

    def antwort(req):
        a = json.loads(req.content)
        anfragen.append(a)
        if lehnt_ab and "reasoning_effort" in a:
            return httpx.Response(400, json={"error": "unknown field"})
        return httpx.Response(200, json={"usage": {"prompt_tokens": 900 if a.get("tools") else 10}})
    g.http = httpx.Client(transport=httpx.MockTransport(antwort))
    g.aufwaermen()
    assert g._modus == "nativ"
    mit = [a for a in anfragen if a.get("reasoning_effort") == "none"]
    assert len(mit) == 3 and all(a["chat_template_kwargs"] == {"enable_thinking": False} for a in mit)
    assert len(anfragen) == (6 if lehnt_ab else 3)       # abgelehnt: dieselbe Anfrage noch einmal ohne die Felder


@pytest.mark.parametrize("wert", ["unbekannt", "nicht angegeben", "", "null", "aktueller Standort"])
def test_wetter_folgefrage_mit_unbekannten_koordinaten(cfg, wert):
    """Log 22.12.2026, 0:46: „wie warm wird es morgen“ nach einer Wetterfrage – das Modell antwortete aus dem Verlauf,
    die Werkzeugwahl lieferte „breitengrad: unbekannt“, und Ben hörte zweimal „Das hat leider nicht geklappt“."""
    wahl = {"werkzeug": "wetter", "argumente": {"breitengrad": wert, "laengengrad": wert}}
    g, api, w, _ = _gehirn(cfg, [_text("Morgen wird es maximal 5.1 Grad."), _json_antwort(wahl),
                                 _text("Morgen sind es 2.5 bis 5.1 Grad.")], werkzeuge="nativ")
    bekommen = []
    w._w_wetter = lambda **k: (bekommen.append(k), {"jetzt": {"temperatur_grad": 4.1}})[1]
    assert g.fragen("wie warm wird es morgen", lambda t: None) == "Morgen sind es 2.5 bis 5.1 Grad."
    assert bekommen == [{}]


def test_fehlende_pflichtzahl_bleibt_unbrauchbar():
    from assistent.gehirn import argumente_pruefen

    schema = {"input_schema": {"properties": {"prozent": {"type": "integer"}}, "required": ["prozent"]}}
    assert argumente_pruefen(schema, {"prozent": "unbekannt"}) is None


def test_wetter_nur_ganze_zahlen_fuer_das_modell(cfg, caplog):
    """Ben, 22.12.2026: „zwischen 2.5 und 5.1 Grad“ → ganze Zahlen. Kaufmännisch gerundet, Frost nicht wärmer gemacht."""
    import httpx

    from assistent.werkzeuge import Werkzeuge

    caplog.set_level("INFO")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
        "current": {"temperature_2m": 4.1, "apparent_temperature": -1.6, "weather_code": 61, "wind_speed_10m": 7.6,
                    "relative_humidity_2m": 99},
        "daily": {"time": ["2026-12-22", "2026-12-23"], "weather_code": [61, 80], "temperature_2m_max": [5.1, None],
                  "temperature_2m_min": [2.5, -0.4], "precipitation_probability_max": [35, 78],
                  "precipitation_sum": [2.3, 0.1], "sunrise": ["2026-12-22T08:22"] * 2,
                  "sunset": ["2026-12-22T16:25"] * 2}})))
    d = w._w_wetter()
    j, (heute, morgen) = d["jetzt"], d["vorhersage"]
    assert (j["temperatur_grad"], j["gefuehlt_grad"], j["wind_kmh"]) == (4, -2, 8)
    assert (heute["max_grad"], heute["min_grad"], heute["niederschlag_mm"]) == (5, 3, 2)
    assert (morgen["max_grad"], morgen["min_grad"], morgen["niederschlag_mm"]) == (None, 0, 0)
    assert not re.search(r"\d\.\d(?!\d*\.)", json.dumps(d).replace("22.12.", "").replace("23.12.", ""))
    assert "jetzt 4.1 Grad" in caplog.text and "2.5 bis 5.1 Grad" in caplog.text      # im Log bleibt es genau
