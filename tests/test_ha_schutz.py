"""Schutz beim Schalten über Home Assistant (Messung vom 23.12.2026): kein „Erledigt“ für Geräte, die es nicht gibt,
erlaubte_domains gilt auch für Sätze an Assist, und „alle außer …“ schaltet alle Geräte, nicht nur 6."""
from __future__ import annotations

import json

import httpx
import pytest

from assistent.config import STANDARD, _mischen
from assistent.gehirn import aufrufe_begrenzen
from assistent.werkzeuge import Werkzeuge, ha_erledigt

from .test_kleine_modelle import _gehirn
from .test_lokal import _aufrufe, _text

LAMPEN = [f"light.lampe_{i}" for i in range(13)]


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {"gehirn": "lokal", "lokal": {"modell": "Qwen4-35B-NVFP4"}})
    c["daten_ordner"] = tmp_path
    c["websuche"]["anbieter"] = "aus"
    c["homeassistant"].update(url="http://ha.invalid", token="t")
    return c


def _haus(w, zustaende=None, schloesser=("Kellertor",)):
    """Nachbau von Home Assistant: kennt nur die Geräte aus zustaende. Rückgabe: Liste der POST-Aufrufe (ohne Template)."""
    zustaende = dict.fromkeys(LAMPEN, "on") if zustaende is None else zustaende
    gesendet = []

    def antwort(req):
        pfad = req.url.path
        if pfad.startswith("/api/states/"):
            e = pfad.rsplit("/", 1)[1]
            return httpx.Response(200, json={"state": zustaende[e]}) if e in zustaende else httpx.Response(404, json={})
        if pfad == "/api/template":
            return httpx.Response(200, text=json.dumps(list(schloesser)), headers={"content-type": "text/plain"})
        gesendet.append((pfad, json.loads(req.content)))
        if pfad == "/api/conversation/process":
            return httpx.Response(200, json={"response": {"response_type": "action_done", "data": {
                "success": [{"name": "Tür", "type": "entity", "id": "lock.tuer"}]}}})
        return httpx.Response(200, json=[])

    w.ha_http = httpx.Client(transport=httpx.MockTransport(antwort))
    return gesendet


def _steuern(w, **eingabe):
    return w.ausfuehren("smarthome_steuern", {"domain": "light", "dienst": "turn_off", **eingabe})


# ---------------------------------------------------------------- smarthome_steuern

@pytest.mark.parametrize("entity_id", ["light.gibt_es_nicht", ["light.lampe_1", "light.gibt_es_nicht"], "all", "",
                                       "switch.lampe", "light.lampe_1/../../services"])
def test_unbekannte_oder_fremde_geraete_gelten_nicht_als_erledigt(cfg, entity_id):
    w = Werkzeuge(cfg, ansage=print)
    gesendet = _haus(w)
    antwort = _steuern(w, entity_id=entity_id)
    assert antwort.startswith("Fehler") and "Nichts geschaltet" in antwort
    assert not gesendet and not ha_erledigt("smarthome_steuern", antwort)


def test_mehrere_geraete_in_einem_aufruf_und_kein_untergeschobenes_ziel(cfg):
    w = Werkzeuge(cfg, ansage=print)
    gesendet = _haus(w)
    antwort = _steuern(w, entity_id=["light.lampe_1", "light.lampe_2"],
                       daten={"entity_id": "light.lampe_9", "area_id": "bad", "transition": 1})
    assert gesendet == [("/api/services/light/turn_off",
                         {"entity_id": ["light.lampe_1", "light.lampe_2"], "transition": 1})]
    assert ha_erledigt("smarthome_steuern", antwort)


def test_nicht_erreichbares_geraet_wird_genannt(cfg):
    w = Werkzeuge(cfg, ansage=print)
    gesendet = _haus(w, {"light.a": "on", "light.b": "unavailable"})
    antwort = _steuern(w, entity_id="light.a, light.b")
    assert gesendet[0][1] == {"entity_id": "light.a"}
    assert "Nicht erreichbar: light.b" in antwort and not ha_erledigt("smarthome_steuern", antwort)
    assert _steuern(w, entity_id="light.b").startswith("Fehler") and len(gesendet) == 1


# ---------------------------------------------------------------- Sätze an Assist

GESPERRT = ["Schließ die Haustür auf", "Schließe die Haustür ab", "Entriegle das Schloss", "Mach die Haustür auf",
            "Öffne die Wohnungstür", "Haustür aufschließen", "Kannst du die Haustür aufschließen?",
            "Ist es warm und schließ die Haustür auf", "Schalte die Alarmanlage aus", "Alarm unscharf schalten",
            "Öffne das Kellertor", "Schalte die Automatisierung Urlaub aus"]
FREI = ["Schalte das Licht im Büro an", "Licht an der Haustür aus", "Mach das Licht an der Haustür auf 50 Prozent",
        "Schließe die Rollos im Wohnzimmer", "Schließe die Rollos auf 50 Prozent", "Mach die Rollos zu",
        "Stell die Heizung im Bad auf 21 Grad", "Ist die Haustür abgeschlossen?", "Wie warm ist es im Büro?",
        "Aktiviere die Szene Kino", "Schalte alle Lampen im Haus aus", "Schalte den Ventilator an"]


@pytest.mark.parametrize("satz", GESPERRT)
def test_gesperrte_geraetearten_gehen_nicht_an_assist(cfg, satz):
    w = Werkzeuge(cfg, ansage=print)
    gesendet = _haus(w)
    antwort = w.ausfuehren("smarthome_befehl", {"befehl": satz})
    assert json.loads(antwort)["typ"] == "error" and "nicht freigegeben" in antwort and not gesendet
    assert not ha_erledigt("smarthome_befehl", antwort) and not w.aktion_ausgefuehrt


@pytest.mark.parametrize("satz", FREI)
def test_erlaubtes_und_nachschauen_geht_weiter_an_assist(cfg, satz):
    w = Werkzeuge(cfg, ansage=print)
    gesendet = _haus(w)
    w.ausfuehren("smarthome_befehl", {"befehl": satz})
    assert gesendet[0][1]["text"] == satz


def test_heizung_sperren_ueber_erlaubte_domains(cfg):
    cfg["homeassistant"]["erlaubte_domains"] = ["light"]
    w = Werkzeuge(cfg, ansage=print)
    for satz in ("Stell die Heizung im Bad auf 21 Grad", "Stelle die Temperatur im Bad auf 21", "Mach die Rollos zu"):
        assert w.assist_sperre(satz), satz
    assert not w.assist_sperre("Wie warm ist die Heizung?")


def test_gesperrtes_laesst_sich_auch_nicht_planen_und_fremdes_steht_im_log(cfg, caplog):
    w = Werkzeuge(cfg, ansage=print)
    _haus(w)
    antwort = w.ausfuehren("aktion_planen", {"name": "Tür", "sekunden": 60, "aktionen": [
        {"werkzeug": "smarthome_befehl", "eingabe": {"befehl": "Schließ die Haustür auf"}}]})
    assert antwort.startswith("Nicht geplant") and not w.timer
    w.ausfuehren("smarthome_befehl", {"befehl": "Aktiviere die Szene Kino"})
    assert "außerhalb von erlaubte_domains geschaltet: lock.tuer" in caplog.text


# ---------------------------------------------------------------- mehr als 6 Geräte

def _aufruf(name, **eingabe):
    return {"function": {"name": name, "arguments": json.dumps(eingabe)}}


def test_grenze_gilt_nicht_fuers_schalten():
    schalten = [_aufruf("smarthome_steuern", entity_id=e) for e in LAMPEN]
    notizen = [_aufruf("notiz_merken", text=str(i)) for i in range(9)]
    assert aufrufe_begrenzen(schalten + notizen) == schalten + notizen[:6]


@pytest.mark.parametrize("modell", ["Qwen4-35B-NVFP4", "unsloth/Qwen3.5-2B-GGUF"])
def test_alle_ausser_einer_schaltet_jede_lampe(cfg, modell):
    """„Alles Licht im Haus aus bis auf …“: von 13 Aufrufen liefen 6 (kleine Modelle: 1), dann kam „Erledigt“."""
    aufrufe = [("smarthome_steuern", {"domain": "light", "dienst": "turn_off", "entity_id": e}) for e in LAMPEN]
    g, api, w, _ = _gehirn(cfg, [_aufrufe(*aufrufe)], modell=modell, ha=True)
    del w._ha
    gesendet = _haus(w)
    g.fragen("Alles Licht im Haus aus bis auf die Schreibtischlampe", lambda t: None)
    assert [d["entity_id"] for _, d in gesendet] == LAMPEN and g.quittung


def test_weggelassene_aufrufe_sind_kein_erledigt(cfg):
    befehle = [("smarthome_befehl", {"befehl": f"Schalte das Licht {i} aus"}) for i in range(8)]
    g, api, _, geschickt = _gehirn(cfg, [_aufrufe(*befehle), _aufrufe(*befehle[6:])], ha=True)
    g.fragen("Alle Lichter aus", lambda t: None)
    assert "2 weitere Aufrufe wurden NICHT" in json.dumps(api.anfragen[1], ensure_ascii=False)
    assert len(geschickt) == 8 and g.quittung
