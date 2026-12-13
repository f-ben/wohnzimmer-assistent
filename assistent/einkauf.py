"""Einkaufsliste: in Home Assistant (To-do-Liste, im Handy über die Companion-App) oder lokal als JSON."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Callable


def _norm(text: str) -> str:
    t = text.lower().strip()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9 ]", "", t)


def _schoen(artikel: str) -> str:
    artikel = " ".join(artikel.split()).strip(" .,;")
    return artikel[:1].upper() + artikel[1:] if artikel else artikel


def finden(gesucht: str, eintraege: list[str]) -> str | None:
    """Passenden Eintrag finden: exakt, dann Wortanfang, dann enthalten ("Milch" ↔ "2 Liter Milch")."""
    g = _norm(gesucht)
    if not g:
        return None
    normiert = [(_norm(e), e) for e in eintraege]
    for n, e in normiert:
        if n == g:
            return e
    for n, e in normiert:
        if g in n.split() or n in g.split():
            return e
    for n, e in normiert:
        if g in n or n in g:
            return e
    return None


class LokaleListe:
    """Liste in daten/einkaufsliste.json – für den Betrieb ohne Home Assistant."""

    def __init__(self, datei: Path):
        self.datei = datei
        self._lock = threading.Lock()

    def _laden(self) -> list[dict]:
        try:
            return json.loads(self.datei.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _speichern(self, liste: list[dict]):
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.datei.with_suffix(".tmp")
        tmp.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.datei)

    def offen(self) -> list[str]:
        return [e["artikel"] for e in self._laden() if not e.get("erledigt")]

    def hinzufuegen(self, artikel: str):
        with self._lock:
            liste = self._laden()
            liste.append({"artikel": artikel, "erledigt": False})
            self._speichern(liste)

    def entfernen(self, artikel: str):
        with self._lock:
            liste = self._laden()
            for i, e in enumerate(liste):
                if e["artikel"] == artikel and not e.get("erledigt"):
                    del liste[i]
                    break
            self._speichern(liste)

    def leeren(self):
        with self._lock:
            self._speichern([])


class HaListe:
    """To-do-Liste in Home Assistant (z. B. todo.shopping_list) über deren Dienste."""

    def __init__(self, ha: Callable, entity: str):
        self.ha = ha
        self.entity = entity

    def offen(self) -> list[str]:
        antwort = self.ha("POST", "/api/services/todo/get_items?return_response",
                          json={"entity_id": self.entity, "status": "needs_action"})
        eintraege = antwort.get("service_response", {}).get(self.entity, {}).get("items", [])
        return [e["summary"] for e in eintraege if e.get("summary")]

    def hinzufuegen(self, artikel: str):
        self.ha("POST", "/api/services/todo/add_item", json={"entity_id": self.entity, "item": artikel})

    def entfernen(self, artikel: str):
        self.ha("POST", "/api/services/todo/remove_item", json={"entity_id": self.entity, "item": artikel})

    def leeren(self):
        for artikel in self.offen():
            self.entfernen(artikel)
        self.ha("POST", "/api/services/todo/remove_completed_items", json={"entity_id": self.entity})


class Einkaufsliste:
    def __init__(self, speicher):
        self.s = speicher

    def hinzufuegen(self, artikel: list[str]) -> dict:
        offen = self.s.offen()
        neu, schon = [], []
        for a in (_schoen(x) for x in artikel):
            if not a:
                continue
            if finden(a, offen) and _norm(finden(a, offen)) == _norm(a):
                schon.append(a)
                continue
            self.s.hinzufuegen(a)
            offen.append(a)
            neu.append(a)
        return {"hinzugefuegt": neu, "stand_schon_drauf": schon, "anzahl_jetzt": len(offen)}

    def entfernen(self, artikel: list[str]) -> dict:
        offen = self.s.offen()
        weg, nicht = [], []
        for a in artikel:
            treffer = finden(a, offen)
            if treffer is None:
                nicht.append(a)
                continue
            self.s.entfernen(treffer)
            offen.remove(treffer)
            weg.append(treffer)
        ergebnis = {"entfernt": weg, "anzahl_jetzt": len(offen)}
        if nicht:
            ergebnis["nicht_gefunden"] = nicht
            ergebnis["auf_der_liste"] = offen
        return ergebnis

    def anzeigen(self) -> dict:
        offen = self.s.offen()
        return {"artikel": offen, "anzahl": len(offen)} if offen else {"artikel": [], "hinweis": "Die Liste ist leer."}

    def leeren(self) -> dict:
        anzahl = len(self.s.offen())
        self.s.leeren()
        return {"geleert": True, "entfernt_anzahl": anzahl}
