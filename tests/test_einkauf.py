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
    assert w2.einkaufsliste().erledigt() == ["Milch", "Butter"]      # leeren hakt nur ab – zurückholbar


def test_einzelner_artikel_als_text(cfg):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    assert _j(w, "einkaufsliste_hinzufuegen", {"artikel": "Brot"})["hinzugefuegt"] == ["Brot"]


def test_home_assistant_todo(cfg):
    cfg["homeassistant"].update(url="http://ha:8123", token="x")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    liste = [{"summary": "Milch", "status": "needs_action"}, {"summary": "Eier", "status": "completed"}]
    ha, aufrufe = _ha_liste(liste, "todo.shopping_list")
    w._ha = ha
    assert _j(w, "einkaufsliste_anzeigen")["artikel"] == ["Milch"]
    assert _j(w, "einkaufsliste_hinzufuegen", {"artikel": ["Tomaten", "milch"]})["hinzugefuegt"] == ["Tomaten"]
    assert ("/api/services/todo/add_item", {"entity_id": "todo.shopping_list", "item": "Tomaten"}) in aufrufe
    # Abhaken setzt in Home Assistant auf erledigt, statt zu löschen
    assert _j(w, "einkaufsliste_entfernen", {"artikel": ["tomate"]})["entfernt"] == ["Tomaten"]
    assert ("/api/services/todo/update_item", {"entity_id": "todo.shopping_list", "item": "u12", "status": "completed"}) \
        in aufrufe
    assert not any(p == "/api/services/todo/remove_item" for p, _ in aufrufe)
    # Wieder hinzufügen holt den erledigten Eintrag zurück
    assert _j(w, "einkaufsliste_hinzufuegen", {"artikel": ["eier"]})["hinzugefuegt"] == ["Eier"]
    assert [e["summary"] for e in liste if e["status"] == "needs_action"] == ["Milch", "Eier"]
    assert sum(1 for p, _ in aufrufe if p == "/api/services/todo/add_item") == 1
    _j(w, "einkaufsliste_leeren")
    assert all(e["status"] == "completed" for e in liste) and len(liste) == 3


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


LINK = ("Rezept Sago-Suppe: https://guidetogreenland.com/da/om-groenland/greenland-today/"
        "suaasat-suppe-sadan-laver-du-den-traditionelle-gronlandske-suppe/")


def _ha_liste(eintraege, entity="todo.einkaufsliste", aendert=True):
    """Attrappe der To-do-Liste in Home Assistant, mit IDs und Status wie echt.
    aendert=False: meldet Erfolg, ändert aber nichts (kommt bei Home Assistant vor)."""
    aufrufe = []
    for i, e in enumerate(eintraege):
        e.setdefault("uid", f"u{i}")

    def treffer(daten, status):
        return next((e for e in eintraege if daten["item"] in (e["uid"], e["summary"]) and e["status"] == status), None)

    def ha(methode, pfad, **kw):
        daten = kw.get("json") or {}
        aufrufe.append((pfad, daten))
        assert daten.get("entity_id") == entity
        if pfad.startswith("/api/services/todo/get_items"):
            assert pfad.endswith("?return_response") and daten["status"] in ("needs_action", "completed")
            items = [dict(e) for e in eintraege if e["status"] == daten["status"]]
            return {"changed_states": [], "service_response": {entity: {"items": items}}}
        if not aendert:
            return []
        if pfad == "/api/services/todo/add_item":
            eintraege.append({"uid": f"u{len(eintraege) + 10}", "summary": daten["item"], "status": "needs_action"})
        elif pfad == "/api/services/todo/update_item":
            e = treffer(daten, "needs_action" if daten["status"] == "completed" else "completed")
            if e:
                e["status"] = daten["status"]
        elif pfad == "/api/services/todo/remove_item":
            e = next((e for e in eintraege if daten["item"] in (e["uid"], e["summary"])), None)
            if e:
                eintraege.remove(e)
        else:
            raise AssertionError(pfad)
        return []

    return ha, aufrufe


def test_ha_hakt_ueber_die_id_ab_auch_doppelte():
    """Regression: Ein Link-Eintrag kam nach dem Abhaken wieder. Über den Text trifft man bei doppelten Einträgen
    nur den ersten, und bei Sonderzeichen ist es unsicher – über die ID ist es eindeutig."""
    from assistent.einkauf import Einkaufsliste, HaListe

    eintraege = [{"uid": "a1", "summary": LINK, "status": "needs_action"},
                 {"uid": "b2", "summary": "Milch", "status": "needs_action"},
                 {"uid": "c3", "summary": LINK, "status": "needs_action"}]
    ha, aufrufe = _ha_liste(eintraege)
    liste = Einkaufsliste(HaListe(ha, "todo.einkaufsliste"))
    e = liste.entfernen([LINK], genau=True)
    assert e["entfernt"] == [LINK] and "nicht_entfernt" not in e
    assert ("/api/services/todo/update_item", {"entity_id": "todo.einkaufsliste", "item": "a1", "status": "completed"}) \
        in aufrufe
    assert [x["uid"] for x in eintraege if x["status"] == "needs_action"] == ["b2", "c3"]   # der zweite bleibt offen
    # ✕ in der App: der erledigte wird über seine ID gelöscht, nicht der offene gleichen Namens
    assert liste.loeschen([LINK])["geloescht"] == [LINK]
    assert ("/api/services/todo/remove_item", {"entity_id": "todo.einkaufsliste", "item": "a1"}) in aufrufe
    assert [x["uid"] for x in eintraege] == ["b2", "c3"]


def test_ha_meldet_erfolg_loescht_aber_nicht(caplog):
    from assistent.einkauf import Einkaufsliste, HaListe

    eintraege = [{"uid": "a1", "summary": LINK, "status": "needs_action"}]
    ha, _ = _ha_liste(eintraege, aendert=False)
    e = Einkaufsliste(HaListe(ha, "todo.einkaufsliste")).entfernen([LINK], genau=True)
    assert e["entfernt"] == [] and e["nicht_entfernt"] == [LINK]     # nicht „erledigt“ behaupten
    assert "steht nach dem Abhaken noch da" in caplog.text


def test_gleicher_artikel_mit_menge_steht_schon_drauf(cfg):
    # Nemotron setzte nach dem Rezept noch einmal "Äpfel", "Mehl" … drauf – neben "Äpfel (säuerlich) (700 g)"
    w = Werkzeuge(cfg, ansage=lambda t: None)
    _j(w, "einkaufsliste_hinzufuegen", {"artikel": ["Äpfel (säuerlich) (700 g)", "Mehl (150 g)", "Eier (2)",
                                                     "2 Packungen Butter", "Milch"]})
    e = _j(w, "einkaufsliste_hinzufuegen", {"artikel": ["Äpfel", "Mehl", "eier", "Butter", "Milch (1 l)",
                                                         "Kokosmilch", "Zucker"]})
    assert e["stand_schon_drauf"] == ["Äpfel", "Mehl", "Eier", "Butter", "Milch (1 l)"]
    assert e["hinzugefuegt"] == ["Kokosmilch", "Zucker"]          # anderes Wort bleibt ein eigener Artikel
    assert e["anzahl_jetzt"] == 7


def test_links_auf_der_einkaufsliste(cfg):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    rezept = "https://www.mamaskiste.de/rezept-der-saftigste-apfelkuchen/"
    e = _j(w, "einkaufsliste_hinzufuegen", {"artikel": [rezept, "Äpfel"]})
    assert e["hinzugefuegt"] == [rezept, "Äpfel"]                  # Link unverändert (nicht „Https://…“)
    e = _j(w, "einkaufsliste_hinzufuegen", {"artikel": [rezept, "https://www.chefkoch.de/rezepte/1/apfel.html"]})
    assert e["stand_schon_drauf"] == [rezept] and len(e["hinzugefuegt"]) == 1


def test_beschreibung_erlaubt_links(cfg):
    # Nemotron lehnte ab: „Die Einkaufsliste ist nur für physische Artikel gedacht.“
    w = Werkzeuge(cfg, ansage=lambda t: None)
    d = next(x for x in w.definitionen() if x["name"] == "einkaufsliste_hinzufuegen")
    assert "Link" in d["description"] and "URL" in d["description"]
    assert "Links" in d["input_schema"]["properties"]["artikel"]["description"]

