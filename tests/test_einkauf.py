"""Einkaufsliste: lokal und über die To-do-Dienste von Home Assistant."""
from __future__ import annotations

import json

import pytest

from assistent.config import STANDARD, _mischen
from assistent.einkauf import finden
from assistent.werkzeuge import Werkzeuge


@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {})
    c["daten_ordner"] = tmp_path
    return c


def _j(w, name, eingabe=None):
    return json.loads(w.ausfuehren(name, eingabe or {}))


def test_finden_unscharf():
    liste = ["2 Liter Milch", "Hafermilch", "Butter", "Äpfel"]
    assert finden("milch", liste) == "2 Liter Milch"
    assert finden("Hafermilch", liste) == "Hafermilch"
    assert finden("aepfel", liste) == "Äpfel"
    assert finden("Käse", liste) is None


def test_lokal_hinzufuegen_anzeigen_entfernen(cfg):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    assert "einkaufsliste_anzeigen" in [d["name"] for d in w.definitionen()]
    assert _j(w, "einkaufsliste_anzeigen")["hinweis"] == "Die Liste ist leer."

    e = _j(w, "einkaufsliste_hinzufuegen", {"artikel": ["milch", "  butter ", "Milch"]})
    assert e["hinzugefuegt"] == ["Milch", "Butter"] and e["stand_schon_drauf"] == ["Milch"]
    assert w.aktion_ausgefuehrt

    w.aktion_ausgefuehrt = False
    assert _j(w, "einkaufsliste_anzeigen") == {"artikel": ["Milch", "Butter"], "anzahl": 2}
    assert not w.aktion_ausgefuehrt                         # Vorlesen ist keine Aktion

    e = _j(w, "einkaufsliste_entfernen", {"artikel": ["butter", "Käse"]})
    assert e["entfernt"] == ["Butter"] and e["nicht_gefunden"] == ["Käse"] and e["auf_der_liste"] == ["Milch"]

    # Bleibt nach Neustart erhalten
    w2 = Werkzeuge(cfg, ansage=lambda t: None)
    assert _j(w2, "einkaufsliste_anzeigen")["artikel"] == ["Milch"]
    assert _j(w2, "einkaufsliste_leeren")["entfernt_anzahl"] == 1
    assert _j(w2, "einkaufsliste_anzeigen")["artikel"] == []


def test_einzelner_artikel_als_text(cfg):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    assert _j(w, "einkaufsliste_hinzufuegen", {"artikel": "Brot"})["hinzugefuegt"] == ["Brot"]


def test_home_assistant_todo(cfg):
    cfg["homeassistant"].update(url="http://ha:8123", token="x")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    liste = [{"summary": "Milch", "status": "needs_action"}, {"summary": "Eier", "status": "completed"}]
    aufrufe = []

    def fake_ha(methode, pfad, **kw):
        daten = kw.get("json") or {}
        aufrufe.append((pfad, daten))
        assert daten.get("entity_id") == "todo.shopping_list"
        if pfad.startswith("/api/services/todo/get_items"):
            assert pfad.endswith("?return_response") and daten["status"] == "needs_action"
            offen = [e for e in liste if e["status"] == "needs_action"]
            return {"changed_states": [], "service_response": {"todo.shopping_list": {"items": offen}}}
        if pfad == "/api/services/todo/add_item":
            liste.append({"summary": daten["item"], "status": "needs_action"})
        elif pfad == "/api/services/todo/remove_item":
            liste[:] = [e for e in liste if e["summary"] != daten["item"]]
        elif pfad == "/api/services/todo/remove_completed_items":
            liste[:] = [e for e in liste if e["status"] != "completed"]
        else:
            raise AssertionError(pfad)
        return []

    w._ha = fake_ha
    assert _j(w, "einkaufsliste_anzeigen")["artikel"] == ["Milch"]
    assert _j(w, "einkaufsliste_hinzufuegen", {"artikel": ["Tomaten", "milch"]})["hinzugefuegt"] == ["Tomaten"]
    assert ("/api/services/todo/add_item", {"entity_id": "todo.shopping_list", "item": "Tomaten"}) in aufrufe
    assert _j(w, "einkaufsliste_entfernen", {"artikel": ["tomate"]})["entfernt"] == ["Tomaten"]
    _j(w, "einkaufsliste_leeren")
    assert liste == []


def test_quelle_lokal_trotz_home_assistant(cfg):
    cfg["homeassistant"].update(url="http://ha:8123", token="x")
    cfg["einkaufsliste"]["quelle"] = "lokal"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w._ha = lambda *a, **k: (_ for _ in ()).throw(AssertionError("HA darf nicht gefragt werden"))
    assert _j(w, "einkaufsliste_hinzufuegen", {"artikel": ["Salz"]})["hinzugefuegt"] == ["Salz"]


def test_ha_fehler_mit_grund(cfg):
    import httpx

    cfg["homeassistant"].update(url="http://ha:8123", token="x")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    w.ha_http = httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(500, text="500 Internal Server Error\n\nServer got itself in trouble")))
    ergebnis = w.ausfuehren("einkaufsliste_anzeigen", {})
    assert "Home Assistant 500" in ergebnis and "get_items" in ergebnis and "trouble" in ergebnis
